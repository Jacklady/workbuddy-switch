# -*- coding: utf-8 -*-
"""
WorkBuddy Switch - 核心逻辑
============================
不依赖 GUI 的部分：路径解析、账号库读写、auth 文件切换、进程控制、自愈。

设计要点
--------
1. 所有路径基于 %USERPROFILE% 动态推导，不硬编码用户名。
2. WorkBuddy 5.13+ 把账号存储迁到了 ~/.workbuddy/auth，旧版工具仍写
   CodeBuddyExtension/.../auth。本工具用「目录联接(junction)」把两条路径
   绑到同一个物理目录，写入任何一条等于写同一个文件。
3. 切换必须「先杀进程 → 再写文件 → 再重启」：WorkBuddy 运行时会把内存态
   回写 auth 文件，不先关掉写了也会被覆盖。
4. cn / ai 是两个不同应用，各自一套 auth 文件与可执行文件，分开处理。
"""
from __future__ import annotations

import ctypes
import datetime
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import time
import winreg
from ctypes import wintypes

APP_NAME = "WorkBuddy Switch"
APP_VERSION = "1.0.0"

HOME = os.path.expanduser("~")
CONFIG_DIR = os.path.join(HOME, ".workbuddy")
AUTH_DIR = os.path.join(CONFIG_DIR, "auth")
UNIFIED_DIR = os.path.join(CONFIG_DIR, "auth-unified")
LEGACY_AUTH_DIR = os.path.join(
    HOME, "AppData", "Local", "CodeBuddyExtension", "Data", "Public", "auth"
)
DB_PATH = os.path.join(CONFIG_DIR, "workbuddy.db")

DATA_DIR = os.path.join(HOME, ".wb-switch")
ACCOUNTS_JSON = os.path.join(DATA_DIR, "accounts.json")
BACKUP_DIR = os.path.join(DATA_DIR, "backups")
APP_LOG = os.path.join(DATA_DIR, "wb-switch-app.log")

# variant -> auth 文件名
VARIANT_FILE = {
    "cn": "workbuddy-desktop.info",
    "ai": "workbuddy-desktop-ai.info",
}
VARIANT_LABEL = {"cn": "国内版", "ai": "海外版"}


# --------------------------------------------------------------------------
# 日志
# --------------------------------------------------------------------------
def log(msg: str) -> None:
    line = time.strftime("%Y-%m-%d %H:%M:%S") + "  " + msg
    try:
        os.makedirs(os.path.dirname(APP_LOG), exist_ok=True)
        with open(APP_LOG, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:
        pass


def _now_stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


# --------------------------------------------------------------------------
# junction 支持（目录联接，无需管理员权限，不需要符号链接特权）
# --------------------------------------------------------------------------
IO_REPARSE_TAG_MOUNT_POINT = 0xA0000003
FSCTL_SET_REPARSE_POINT = 0x000900A4
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x1
FILE_SHARE_WRITE = 0x2
OPEN_EXISTING = 3
FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
FILE_ATTRIBUTE_REPARSE_POINT = 0x400


def is_junction_to(path: str, target: str) -> bool:
    """path 是否为指向 target 的目录联接。"""
    try:
        if not os.path.isdir(path):
            return False
        attrs = ctypes.windll.kernel32.GetFileAttributesW(path)
        if attrs == -1 or not (attrs & FILE_ATTRIBUTE_REPARSE_POINT):
            return False
        return os.path.normcase(os.path.realpath(path)) == os.path.normcase(
            os.path.abspath(target)
        )
    except Exception:
        return False


def make_junction(link_path: str, target_path: str) -> None:
    """在 link_path 建一个指向 target_path 的目录联接。"""
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    if not os.path.isdir(os.path.dirname(link_path)):
        os.makedirs(os.path.dirname(link_path), exist_ok=True)
    # 链接点本身必须先是一个存在的目录，再对其设置 reparse point
    if not os.path.exists(link_path):
        os.makedirs(link_path, exist_ok=True)
    handle = kernel32.CreateFileW(
        link_path,
        GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS,
        None,
    )
    if handle == -1:
        raise ctypes.WinError(ctypes.get_last_error())
    target_abs = os.path.abspath(target_path)
    sub = ("\\??\\" + target_abs).encode("utf-16le") + b"\x00\x00"
    prt = target_abs.encode("utf-16le") + b"\x00\x00"
    header = struct.pack("<HHHH", 0, len(sub) - 2, len(sub), len(prt) - 2)
    reparse_data = header + sub + prt
    buf = struct.pack("<IHH", IO_REPARSE_TAG_MOUNT_POINT, len(reparse_data), 0) + reparse_data
    out = wintypes.DWORD(0)
    ok = kernel32.DeviceIoControl(
        handle, FSCTL_SET_REPARSE_POINT, buf, len(buf), None, 0, ctypes.byref(out), None
    )
    err = ctypes.get_last_error()
    kernel32.CloseHandle(handle)
    if not ok:
        raise ctypes.WinError(err)


# --------------------------------------------------------------------------
# 进程枚举 / 终止（纯 ctypes，不依赖 tasklist / taskkill）
# --------------------------------------------------------------------------
PROCESS_TERMINATE = 0x0001
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
TH32CS_SNAPPROCESS = 0x00000002
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value


class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [
        ("dwSize", wintypes.DWORD),
        ("cntUsage", wintypes.DWORD),
        ("th32ProcessID", wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.c_void_p),
        ("th32ModuleID", wintypes.DWORD),
        ("cntThreads", wintypes.DWORD),
        ("th32ParentProcessID", wintypes.DWORD),
        ("pcPriClassBase", wintypes.LONG),
        ("dwFlags", wintypes.DWORD),
        ("szExeFile", wintypes.WCHAR * 260),
    ]


def _kernel32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateToolhelp32Snapshot.restype = ctypes.c_void_p
    k.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    k.Process32FirstW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    k.Process32NextW.argtypes = [ctypes.c_void_p, ctypes.POINTER(PROCESSENTRY32W)]
    k.OpenProcess.restype = ctypes.c_void_p
    k.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k.TerminateProcess.argtypes = [ctypes.c_void_p, wintypes.UINT]
    k.CloseHandle.argtypes = [ctypes.c_void_p]
    k.QueryFullProcessImageNameW.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    return k


def process_image_path(pid: int) -> str:
    """取进程完整路径，取不到返回空串。"""
    k = _kernel32()
    h = k.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024)
        size = wintypes.DWORD(1024)
        if k.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        k.CloseHandle(h)


def list_processes() -> list[tuple[int, str, str]]:
    """返回 [(pid, exe_name, exe_path), ...]"""
    k = _kernel32()
    snap = k.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snap or snap == INVALID_HANDLE_VALUE:
        return []
    result = []
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if not k.Process32FirstW(snap, ctypes.byref(entry)):
            return []
        while True:
            name = entry.szExeFile
            pid = int(entry.th32ProcessID)
            result.append((pid, name, ""))
            if not k.Process32NextW(snap, ctypes.byref(entry)):
                break
    finally:
        k.CloseHandle(snap)
    return result


def _terminate(pid: int) -> bool:
    k = _kernel32()
    h = k.OpenProcess(PROCESS_TERMINATE, False, pid)
    if not h:
        return False
    try:
        return bool(k.TerminateProcess(h, 1))
    finally:
        k.CloseHandle(h)


# 自身及安装器不能被误杀
_SELF_NAMES = {
    os.path.basename(sys.executable).lower(),
    "workbuddy switch.exe",
    "workbuddyswitch.exe",
    "wb-switch-app.exe",
    "workbuddy-switch-setup.exe",
    "workbuddyswitch-setup.exe",
}


def is_workbuddy_process(name: str, path: str = "") -> bool:
    """判断是否属于 WorkBuddy 应用进程（排除本工具自己）。"""
    n = (name or "").lower()
    if n in _SELF_NAMES:
        return False
    if "switch" in n:
        return False
    combined = (n + "|" + (path or "")).lower()
    return "workbuddy" in combined


def workbuddy_processes() -> list[tuple[int, str, str]]:
    """列出 WorkBuddy 应用进程，附带 exe 路径。"""
    out = []
    for pid, name, _ in list_processes():
        if not name.lower().startswith("workbuddy") and "workbuddy" not in name.lower():
            continue
        if pid == os.getpid():
            continue
        path = process_image_path(pid)
        if is_workbuddy_process(name, path):
            out.append((pid, name, path))
    return out


def is_workbuddy_running() -> bool:
    return bool(workbuddy_processes())


def stop_workbuddy(timeout: float = 12.0) -> tuple[bool, str]:
    """终止所有 WorkBuddy 进程。返回 (是否已全部退出, 说明)。"""
    procs = workbuddy_processes()
    if not procs:
        return True, "WorkBuddy 未在运行"
    killed = 0
    for pid, name, _ in procs:
        if _terminate(pid):
            killed += 1
    start = time.time()
    while time.time() - start < timeout:
        if not workbuddy_processes():
            return True, "已关闭 %d 个 WorkBuddy 进程" % killed
        time.sleep(0.3)
        for pid, _, _ in workbuddy_processes():
            _terminate(pid)
    left = len(workbuddy_processes())
    return False, "仍有 %d 个进程未退出，可能被系统保护" % left


# --------------------------------------------------------------------------
# 定位 WorkBuddy 可执行文件
# --------------------------------------------------------------------------
def _reg_candidates() -> list[str]:
    """从注册表卸载项里找 WorkBuddy 安装路径。"""
    found = []
    roots = [
        (winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
    ]
    for hive, subkey in roots:
        try:
            with winreg.OpenKey(hive, subkey) as base:
                for i in range(winreg.QueryInfoKey(base)[0]):
                    try:
                        name = winreg.EnumKey(base, i)
                        with winreg.OpenKey(base, name) as k:
                            display = ""
                            try:
                                display = str(winreg.QueryValueEx(k, "DisplayName")[0])
                            except Exception:
                                pass
                            if "workbuddy" not in display.lower():
                                continue
                            for value_name in ("InstallLocation", "DisplayIcon", "UninstallString"):
                                try:
                                    val = str(winreg.QueryValueEx(k, value_name)[0]).strip('" ')
                                except Exception:
                                    continue
                                if not val:
                                    continue
                                if val.lower().endswith(".exe"):
                                    found.append(val)
                                else:
                                    found.append(os.path.join(val, "WorkBuddy.exe"))
                    except Exception:
                        pass
        except Exception:
            pass
    return [p for p in found if p and p.lower().endswith(".exe")]


def _launcher_names(variant: str) -> tuple[str, ...]:
    return ("WorkBuddyAI.exe",) if variant == "ai" else ("WorkBuddy.exe",)


def _find_launcher_near(exe_path: str, variant: str) -> str:
    """
    从某个 exe 路径向上找真正的启动器。
    WorkBuddy 的进程是 .../<Product>/versions/<ver>/WorkBuddy-app.exe，
    而启动入口是 .../<Product>/WorkBuddy.exe（上溯 2~3 级）。
    直接启动内部 app 进程会因参数校验立即退出，所以必须回到启动器。
    """
    if not exe_path:
        return ""
    names = {n.lower() for n in _launcher_names(variant)}
    d = os.path.dirname(os.path.abspath(exe_path))
    for _ in range(5):
        try:
            if os.path.isdir(d):
                for entry in os.listdir(d):
                    if entry.lower() in names:
                        full = os.path.join(d, entry)
                        if os.path.isfile(full):
                            return full
        except Exception:
            pass
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return ""


def find_workbuddy_exe(variant: str = "cn") -> str:
    """
    找到对应 variant 的启动器 exe。
    优先级：运行中进程反查启动器 > 已知配置 > 注册表 > 常见安装路径。
    """
    want_ai = variant == "ai"

    def matches(path: str) -> bool:
        if not path or not path.lower().endswith(".exe"):
            return False
        p = path.lower()
        if "uninstall" in p or "uninst" in p:
            return False
        has_ai = "workbuddyai" in p or "workbuddy-ai" in p
        return has_ai if want_ai else (not has_ai)

    # 1) 运行中的进程 -> 反查启动器
    for _, _, path in workbuddy_processes():
        if not matches(path):
            continue
        launcher = _find_launcher_near(path, variant)
        if launcher and matches(launcher):
            return launcher
        # 找不到启动器时退回进程自身（至少能启动）
        return path

    # 2) 已知配置
    cfg = os.path.join(DATA_DIR, "workbuddy_exe.json")
    try:
        if os.path.isfile(cfg):
            d = json.load(open(cfg, encoding="utf-8"))
            p = d.get("ai" if want_ai else "cn")
            if p and os.path.isfile(p) and matches(p):
                return p
    except Exception:
        pass

    # 3) 注册表
    for p in _reg_candidates():
        if os.path.isfile(p) and matches(p):
            return p

    # 4) 常见安装路径
    local_appdata = os.environ.get("LOCALAPPDATA", os.path.join(HOME, "AppData", "Local"))
    rel = "WorkBuddyAI\\WorkBuddyAI.exe" if want_ai else "WorkBuddy\\WorkBuddy.exe"
    bases = [
        os.path.join(local_appdata, "Programs"),
        r"C:\Program Files",
        r"C:\Program Files (x86)",
        r"D:\Program Files",
        r"E:\Program Files",
        os.path.join("D:\\Users", os.path.basename(HOME), "AppData", "Local", "Programs"),
    ]
    for base in bases:
        full = os.path.join(base, rel)
        if os.path.isfile(full):
            return full
    return ""


def launch_workbuddy(exe: str) -> bool:
    """以脱离当前进程树的方式启动 WorkBuddy。"""
    if not exe or not os.path.isfile(exe):
        return False
    try:
        DETACHED_PROCESS = 0x00000008
        CREATE_NEW_PROCESS_GROUP = 0x00000200
        subprocess.Popen(
            [exe],
            cwd=os.path.dirname(exe),
            creationflags=DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP,
            close_fds=True,
        )
        log("launched: " + exe)
        return True
    except Exception as e:
        log("launch failed: %r" % e)
        return False


# --------------------------------------------------------------------------
# 账号库
# --------------------------------------------------------------------------
def load_accounts() -> list[dict]:
    if not os.path.isfile(ACCOUNTS_JSON):
        return []
    try:
        data = json.load(open(ACCOUNTS_JSON, encoding="utf-8"))
    except Exception as e:
        log("load accounts failed: %r" % e)
        return []
    if isinstance(data, dict):
        for key in ("accounts", "items", "data"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
    return [a for a in data if isinstance(a, dict)] if isinstance(data, list) else []


def _save_accounts(accounts: list[dict]) -> bool:
    """写回账号库。写前备份一份。"""
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
        if os.path.isfile(ACCOUNTS_JSON):
            try:
                bak = ACCOUNTS_JSON + ".bak-" + _now_stamp()
                shutil.copy2(ACCOUNTS_JSON, bak)
                # 只留最近 5 份备份
                olds = sorted(f for f in os.listdir(DATA_DIR)
                              if f.startswith("accounts.json.bak-"))
                for f in olds[:-5]:
                    try:
                        os.remove(os.path.join(DATA_DIR, f))
                    except Exception:
                        pass
            except Exception:
                pass
        tmp = ACCOUNTS_JSON + ".switchtmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(accounts, f, ensure_ascii=False, indent=1)
        os.replace(tmp, ACCOUNTS_JSON)
        return True
    except Exception as e:
        log("save accounts failed: %r" % e)
        return False


def _to_ms(value) -> int:
    """把可能是秒也可能是毫秒的时间戳统一成毫秒。"""
    try:
        v = float(value)
    except Exception:
        return 0
    if v <= 0:
        return 0
    return int(v * 1000) if v < 1e11 else int(v)


def capture_current(variant: str = "cn") -> dict | None:
    """
    把当前 WorkBuddy 登录态保存进账号库（新增或更新）。
    返回保存的记录；没有登录态时返回 None。
    """
    data = read_auth_file(auth_file_for(variant))
    if not data:
        return None
    account = data.get("account")
    if not isinstance(account, dict) or not account.get("uid"):
        return None
    uid = str(account["uid"])
    au = data.get("auth") if isinstance(data.get("auth"), dict) else {}

    accounts = load_accounts()
    existing = next(
        (a for a in accounts if account_uid(a) == uid and account_variant(a) == variant),
        None,
    )

    # 昵称：auth 文件里通常被加密，优先沿用账号库里已有的明文
    nickname = (existing or {}).get("nickname")
    if not nickname:
        raw_name = account.get("nickname")
        if isinstance(raw_name, str) and raw_name and not raw_name.startswith("$"):
            nickname = raw_name
        else:
            nickname = uid[:8]

    record = dict(existing) if existing else {}
    record.update({
        "uid": uid,
        "nickname": nickname,
        "variant": variant,
        "domain": au.get("domain") or record.get("domain"),
        "access_token": au.get("accessToken") or record.get("access_token"),
        "refresh_token": au.get("refreshToken") or record.get("refresh_token"),
        "token_type": au.get("tokenType") or "Bearer",
        "expiresAt": _to_ms(au.get("expiresAt")) or record.get("expiresAt"),
        "refreshExpiresAt": _to_ms(au.get("refreshExpiresAt")) or record.get("refreshExpiresAt"),
        "refreshedAt": _to_ms(au.get("lastRefreshTime")) or record.get("refreshedAt"),
        "createdAt": record.get("createdAt") or int(time.time() * 1000),
        "auth_raw": {
            "account": account,
            "auth": au,
            "accounts": data.get("accounts", []),
            "allAccounts": data.get("allAccounts", []),
        },
    })

    if existing:
        accounts[accounts.index(existing)] = record
        action = "更新"
    else:
        accounts.append(record)
        action = "新增"
    if _save_accounts(accounts):
        log("capture %s %s / %s" % (action, nickname, uid[:8]))
        return record
    return None


def rename_account(acc: dict, new_name: str) -> bool:
    """重命名账号（只改账号库里的显示名）。"""
    new_name = (new_name or "").strip()
    if not new_name:
        return False
    accounts = load_accounts()
    uid, variant = account_uid(acc), account_variant(acc)
    for a in accounts:
        if account_uid(a) == uid and account_variant(a) == variant:
            a["nickname"] = new_name
            return _save_accounts(accounts)
    return False


def delete_account(acc: dict) -> bool:
    """从账号库移除一个账号（不动 WorkBuddy 的登录态）。"""
    accounts = load_accounts()
    uid, variant = account_uid(acc), account_variant(acc)
    left = [a for a in accounts
            if not (account_uid(a) == uid and account_variant(a) == variant)]
    if len(left) == len(accounts):
        return False
    return _save_accounts(left)


def account_variant(acc: dict) -> str:
    v = str(acc.get("variant") or "").strip().lower()
    return v if v in VARIANT_FILE else "cn"


def account_label(acc: dict) -> str:
    return str(acc.get("nickname") or acc.get("email") or acc.get("uid") or "未知")


def account_uid(acc: dict) -> str:
    uid = acc.get("uid")
    if uid:
        return str(uid)
    try:
        return str(acc["auth_raw"]["account"]["uid"])
    except Exception:
        return ""


def token_expiry(acc: dict) -> float:
    """返回毫秒时间戳，取不到返回 0。"""
    for key in ("expiresAt", "refreshExpiresAt"):
        v = acc.get(key)
        try:
            if v:
                return float(v)
        except Exception:
            pass
    try:
        return float(acc["auth_raw"]["auth"]["expiresAt"] or 0)
    except Exception:
        return 0.0


def fmt_expiry(acc: dict) -> tuple[str, str]:
    """返回 (日期文本, 状态: ok/warn/expired)。"""
    ms = token_expiry(acc)
    if not ms:
        return "-", "warn"
    try:
        if ms > 1e12:
            ms = ms / 1000.0
        dt = datetime.datetime.fromtimestamp(ms)
        days = (dt - datetime.datetime.now()).total_seconds() / 86400
        text = dt.strftime("%Y-%m-%d")
        if days <= 0:
            return text + " 已过期", "expired"
        if days <= 3:
            return text + "（%d 天）" % int(days), "warn"
        return text, "ok"
    except Exception:
        return "-", "warn"


def auth_file_for(variant: str) -> str:
    return os.path.join(AUTH_DIR, VARIANT_FILE.get(variant, VARIANT_FILE["cn"]))


def read_auth_file(path: str) -> dict | None:
    try:
        if os.path.isfile(path):
            return json.load(open(path, encoding="utf-8"))
    except Exception as e:
        log("read auth failed: %r" % e)
    return None


def current_uid(variant: str) -> str:
    data = read_auth_file(auth_file_for(variant))
    if not data:
        # 回退旧路径
        legacy = os.path.join(LEGACY_AUTH_DIR, VARIANT_FILE.get(variant, VARIANT_FILE["cn"]))
        data = read_auth_file(legacy)
    if data:
        try:
            return str(data["account"]["uid"])
        except Exception:
            pass
    return ""


def current_account_name(variant: str) -> str:
    """当前账号昵称（auth 文件里可能被加密，尽力而为）。"""
    uid = current_uid(variant)
    if not uid:
        return ""
    for acc in load_accounts():
        if account_uid(acc) == uid and account_variant(acc) == variant:
            return account_label(acc)
    return uid[:8]


# --------------------------------------------------------------------------
# 自愈
# --------------------------------------------------------------------------
def heal_junctions() -> list[str]:
    """确保两条 auth 路径都是指向统一目录的 junction。"""
    actions = []
    # 统一目录不存在时，以当前真实的新目录内容为基准建立
    if not os.path.isdir(UNIFIED_DIR):
        src = AUTH_DIR if (os.path.isdir(AUTH_DIR) and not is_junction_to(AUTH_DIR, UNIFIED_DIR)) else None
        if not src and os.path.isdir(LEGACY_AUTH_DIR):
            src = LEGACY_AUTH_DIR
        if src:
            try:
                shutil.copytree(src, UNIFIED_DIR)
                actions.append("建立统一目录 auth-unified（来自 %s）" % os.path.basename(os.path.dirname(src)))
            except Exception as e:
                log("create unified failed: %r" % e)
        if not os.path.isdir(UNIFIED_DIR):
            return ["无法建立统一目录，跳过 junction 修复"]

    for link in (AUTH_DIR, LEGACY_AUTH_DIR):
        if is_junction_to(link, UNIFIED_DIR):
            continue
        try:
            if os.path.isdir(link) and not is_junction_to(link, UNIFIED_DIR):
                bak = os.path.join(BACKUP_DIR, "auth-replaced-%s-%s" % (
                    _now_stamp(), os.path.basename(os.path.dirname(link))))
                try:
                    os.makedirs(BACKUP_DIR, exist_ok=True)
                    shutil.copytree(link, bak)
                    log("backed up real dir -> " + bak)
                except Exception as e:
                    log("backup real dir failed: %r" % e)
                shutil.rmtree(link)
            elif os.path.exists(link):
                os.remove(link)
            make_junction(link, UNIFIED_DIR)
            actions.append("重建 junction: " + link)
            log("FIX junction: " + link)
        except Exception as e:
            log("junction fix failed %s: %r" % (link, e))
            actions.append("junction 修复失败: %s" % os.path.basename(os.path.dirname(link)))
    return actions


def heal_sessions() -> list[str]:
    """把本地会话的 user_id 清空，实现「所有账号共用一份会话」。"""
    actions = []
    if not os.path.isfile(DB_PATH):
        return ["未找到会话数据库，跳过"]
    con = None
    try:
        con = sqlite3.connect(DB_PATH, timeout=10)
        pending = con.execute(
            "select count(*) from sessions where transport='local' and user_id<>''"
        ).fetchone()[0]
        if not pending:
            return []
        # 改前在线备份（滚动保留 3 份）
        bakdir = os.path.join(BACKUP_DIR, "autoheal-db")
        os.makedirs(bakdir, exist_ok=True)
        olds = sorted(f for f in os.listdir(bakdir) if f.startswith("db-"))
        for f in olds[:-2]:
            try:
                os.remove(os.path.join(bakdir, f))
            except Exception:
                pass
        out = sqlite3.connect(os.path.join(bakdir, "db-" + _now_stamp()))
        con.backup(out)
        out.close()
        con.execute("update sessions set user_id='' where transport='local' and user_id<>''")
        con.commit()
        actions.append("共享化 %d 条本地会话（清空 user_id）" % pending)
        log("FIX sessions: cleared uid on %d" % pending)
    except Exception as e:
        log("sessions heal failed: %r" % e)
        actions.append("会话共享修复失败: %s" % e)
    finally:
        if con:
            try:
                con.close()
            except Exception:
                pass
    return actions


def heal_snapshots() -> list[str]:
    """把条目最多的会话快照同步到所有账号目录。"""
    actions = []
    try:
        if not os.path.isdir(CONFIG_DIR):
            return []
        snaps = []
        for name in os.listdir(CONFIG_DIR):
            p = os.path.join(CONFIG_DIR, name, "sidebar-list-snapshot.json")
            if os.path.isfile(p):
                snaps.append(p)
        if len(snaps) < 2:
            return []

        def item_count(p: str) -> int:
            try:
                return len(json.load(open(p, encoding="utf-8")).get("items", []))
            except Exception:
                return -1

        src = max(snaps, key=item_count)
        raw = open(src, "rb").read()
        import hashlib
        src_md5 = hashlib.md5(raw).hexdigest()
        changed = 0
        for p in snaps:
            try:
                if hashlib.md5(open(p, "rb").read()).hexdigest() == src_md5:
                    continue
                with open(p, "wb") as f:
                    f.write(raw)
                changed += 1
            except Exception:
                pass
        if changed:
            actions.append("同步 %d 份会话快照（共 %d 条）" % (changed, item_count(src)))
            log("FIX snapshots: synced %d" % changed)
    except Exception as e:
        log("snapshots heal failed: %r" % e)
    return actions


def self_heal() -> list[str]:
    """跑一遍全部自愈，返回做了什么（空列表=状态本来就正常）。"""
    actions = []
    actions += heal_junctions()
    actions += heal_sessions()
    actions += heal_snapshots()
    return actions


# --------------------------------------------------------------------------
# 切换
# --------------------------------------------------------------------------
def build_payload(acc: dict, existing: dict | None) -> dict:
    """
    构造要写入 auth 文件的 JSON。
    以账号库里的 auth_raw 为准（含 account / accounts / allAccounts / auth），
    同时保留现有文件里 auth_raw 没有的字段，避免丢结构。
    """
    raw = acc.get("auth_raw")
    if not isinstance(raw, dict) or "account" not in raw:
        raise ValueError("该账号缺少可用的 auth_raw 数据，无法切换")
    payload = dict(existing) if isinstance(existing, dict) else {}
    payload.update(raw)
    # 账号身份必须来自 auth_raw.account
    payload["account"] = raw["account"]
    if "auth" in raw:
        payload["auth"] = raw["auth"]
    return payload


def backup_auth_file(path: str) -> str:
    """切换前备份当前 auth 文件。"""
    if not os.path.isfile(path):
        return ""
    try:
        bakdir = os.path.join(BACKUP_DIR, "switch-" + _now_stamp())
        os.makedirs(bakdir, exist_ok=True)
        dst = os.path.join(bakdir, os.path.basename(path))
        shutil.copy2(path, dst)
        return dst
    except Exception as e:
        log("backup auth failed: %r" % e)
        return ""


def write_auth_file(path: str, payload: dict) -> None:
    """原子写入 auth 文件。"""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".switchtmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, path)


def switch_account(acc: dict, restart: bool = True) -> dict:
    """
    切换到指定账号。

    返回 dict:
      ok: bool
      messages: list[str]
      variant: str
      uid: str
    """
    result = {"ok": False, "messages": [], "variant": "", "uid": ""}
    msgs = result["messages"]
    try:
        variant = account_variant(acc)
        uid = account_uid(acc)
        label = account_label(acc)
        result["variant"], result["uid"] = variant, uid
        target = auth_file_for(variant)
        msgs.append("目标：%s（%s / %s）" % (label, VARIANT_LABEL.get(variant, variant), uid[:8]))

        # 1) 先确保存储结构正确，再关进程
        for act in heal_junctions():
            msgs.append("存储修复：" + act)

        # 2) 关闭 WorkBuddy（必须先关，否则写文件会被回写覆盖）
        was_running = is_workbuddy_running()
        if was_running:
            ok, note = stop_workbuddy()
            msgs.append(note)
            if not ok:
                result["ok"] = False
                return result
        else:
            msgs.append("WorkBuddy 当前未运行")

        # 3) 备份并写入
        bak = backup_auth_file(target)
        if bak:
            msgs.append("已备份原 auth：%s" % os.path.basename(os.path.dirname(bak)))
        existing = read_auth_file(target)
        payload = build_payload(acc, existing)
        write_auth_file(target, payload)
        msgs.append("已写入账号文件：%s" % os.path.basename(target))

        # 4) 校验写入结果
        check = read_auth_file(target)
        written_uid = ""
        try:
            written_uid = str(check["account"]["uid"])
        except Exception:
            pass
        if written_uid != uid:
            msgs.append("校验失败：文件里的 uid（%s）与目标（%s）不一致" % (written_uid[:8], uid[:8]))
            return result
        msgs.append("校验通过")

        # 5) 重启
        if restart:
            exe = find_workbuddy_exe(variant)
            if exe and launch_workbuddy(exe):
                msgs.append("已启动 WorkBuddy：%s" % os.path.basename(exe))
            else:
                msgs.append("未找到 %s 的启动程序，请手动打开" % VARIANT_LABEL.get(variant, variant))
        else:
            msgs.append("未重启（下次打开 WorkBuddy 时生效）")

        result["ok"] = True
        log("switch ok -> %s / %s" % (label, uid[:8]))
    except Exception as e:
        log("switch failed: %r" % e)
        msgs.append("切换失败：%s" % e)
    return result


def open_folder(path: str) -> None:
    try:
        os.makedirs(path, exist_ok=True)
        os.startfile(path)  # noqa: S606
    except Exception as e:
        log("open folder failed: %r" % e)


def status_summary() -> dict:
    """给界面用的状态快照。"""
    cn_uid = current_uid("cn")
    ai_uid = current_uid("ai")
    accs = load_accounts()
    accounts_ok = bool(accs)
    junction_ok = is_junction_to(AUTH_DIR, UNIFIED_DIR)
    return {
        "accounts": len(accs),
        "accounts_ok": accounts_ok,
        "cn_uid": cn_uid,
        "ai_uid": ai_uid,
        "cn_name": _name_for(cn_uid, "cn"),
        "ai_name": _name_for(ai_uid, "ai"),
        "junction_ok": junction_ok,
        "running": is_workbuddy_running(),
        "accounts_path": ACCOUNTS_JSON,
        "auth_dir": AUTH_DIR,
    }


def _name_for(uid: str, variant: str) -> str:
    if not uid:
        return ""
    for acc in load_accounts():
        if account_uid(acc) == uid and account_variant(acc) == variant:
            return account_label(acc)
    return uid[:8]
