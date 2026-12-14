# -*- coding: utf-8 -*-
"""
WorkBuddy Switch - 安装 / 卸载
==============================
安装：拷贝主程序到 %LOCALAPPDATA%\\Programs\\WorkBuddySwitch，
创建桌面与开始菜单快捷方式，写入 HKCU 卸载项（无需管理员权限）。

同一个 exe 也承担卸载：`WorkBuddySwitch.exe --uninstall`。
"""
from __future__ import annotations

import os
import shutil
import sys
import time
import winreg

import shortcut

APP_NAME = "WorkBuddy Switch"
APP_VERSION = "1.0.0"
PUBLISHER = "Jacklady"
EXE_NAME = "WorkBuddySwitch.exe"

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\WorkBuddySwitch"


def default_install_dir() -> str:
    local = os.environ.get("LOCALAPPDATA") or os.path.join(
        os.path.expanduser("~"), "AppData", "Local")
    return os.path.join(local, "Programs", "WorkBuddySwitch")


def installed_exe(install_dir: str | None = None) -> str:
    d = install_dir or default_install_dir()
    return os.path.join(d, EXE_NAME)


def payload_exe() -> str:
    """待安装的主程序 exe 路径（打包后从解包目录取）。"""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        cand = os.path.join(meipass, EXE_NAME)
        if os.path.isfile(cand):
            return cand
    # 源码 / 构建目录下运行
    here = os.path.dirname(os.path.abspath(__file__))
    for rel in ("..", os.path.join("..", "dist")):
        cand = os.path.abspath(os.path.join(here, rel, EXE_NAME))
        if os.path.isfile(cand):
            return cand
    return ""


def is_installed() -> bool:
    return os.path.isfile(installed_exe())


def installed_version() -> str:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as k:
            return str(winreg.QueryValueEx(k, "DisplayVersion")[0])
    except Exception:
        return ""


# --------------------------------------------------------------------------
def install(install_dir: str | None = None, desktop: bool = True,
            start_menu: bool = True, progress=None) -> dict:
    """
    执行安装。progress: 可选回调 progress(percent:int, message:str)
    返回 {"ok": bool, "messages": [...], "install_dir": str}
    """
    msgs: list[str] = []
    result = {"ok": False, "messages": msgs, "install_dir": install_dir or default_install_dir()}
    d = result["install_dir"]

    def step(pct: int, text: str) -> None:
        msgs.append(text)
        if progress:
            try:
                progress(pct, text)
            except Exception:
                pass

    try:
        src = payload_exe()
        if not src:
            msgs.append("安装包内缺少主程序文件，无法安装")
            return result

        step(10, "创建安装目录：%s" % d)
        os.makedirs(d, exist_ok=True)

        # 若目标 exe 已存在（升级安装），先把它改名腾位。
        # 正在运行的 exe 不能覆盖，但可以同目录重命名，这是最稳的升级方式。
        dst = installed_exe(d)
        if os.path.isfile(dst):
            step(20, "检测到已安装版本，覆盖升级")
            old = dst + ".old"
            try:
                if os.path.isfile(old):
                    os.remove(old)
            except Exception:
                pass
            try:
                os.replace(dst, old)
            except Exception as e:
                msgs.append("旧版本文件改名失败：%s" % e)

        step(35, "拷贝主程序")
        shutil.copy2(src, dst)
        if not os.path.isfile(dst):
            msgs.append("拷贝失败：%s" % dst)
            return result

        icon = dst
        step(55, "创建快捷方式")
        made = []
        if desktop:
            lnk = os.path.join(shortcut.desktop_dir(), APP_NAME + ".lnk")
            if shortcut.create_shortcut(lnk, dst, workdir=d, icon=icon,
                                        desc="WorkBuddy 多账号快速切换"):
                made.append("桌面")
        if start_menu:
            sm = os.path.join(shortcut.start_menu_dir(), APP_NAME)
            os.makedirs(sm, exist_ok=True)
            lnk = os.path.join(sm, APP_NAME + ".lnk")
            if shortcut.create_shortcut(lnk, dst, workdir=d, icon=icon,
                                        desc="WorkBuddy 多账号快速切换"):
                made.append("开始菜单")
        msgs.append("快捷方式：" + ("、".join(made) if made else "未创建"))

        step(75, "写入卸载信息")
        _write_uninstall_registry(d, dst)

        step(90, "记录安装信息")
        import json
        with open(os.path.join(d, "install.json"), "w", encoding="utf-8") as f:
            json.dump({
                "name": APP_NAME,
                "version": APP_VERSION,
                "installed_at": time.strftime("%Y-%m-%d %H:%M:%S"),
                "install_dir": d,
            }, f, ensure_ascii=False, indent=2)

        step(100, "安装完成")
        result["ok"] = True
    except Exception as e:
        msgs.append("安装出错：%s" % e)
        result["ok"] = False
    return result


def _write_uninstall_registry(install_dir: str, exe: str) -> None:
    with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY, 0,
                            winreg.KEY_WRITE) as k:
        winreg.SetValueEx(k, "DisplayName", 0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(k, "DisplayVersion", 0, winreg.REG_SZ, APP_VERSION)
        winreg.SetValueEx(k, "Publisher", 0, winreg.REG_SZ, PUBLISHER)
        winreg.SetValueEx(k, "InstallLocation", 0, winreg.REG_SZ, install_dir)
        winreg.SetValueEx(k, "DisplayIcon", 0, winreg.REG_SZ, exe)
        winreg.SetValueEx(k, "UninstallString", 0, winreg.REG_SZ,
                          '"%s" --uninstall' % exe)
        winreg.SetValueEx(k, "QuietUninstallString", 0, winreg.REG_SZ,
                          '"%s" --uninstall --silent' % exe)
        winreg.SetValueEx(k, "NoModify", 0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(k, "NoRepair", 0, winreg.REG_DWORD, 1)
        try:
            size_kb = int(os.path.getsize(exe) / 1024)
            winreg.SetValueEx(k, "EstimatedSize", 0, winreg.REG_DWORD, size_kb)
        except Exception:
            pass


# --------------------------------------------------------------------------
def uninstall(silent: bool = False) -> dict:
    """卸载：删快捷方式、注册表项、程序目录。用户数据（~/.wb-switch）保留。"""
    msgs: list[str] = []
    result = {"ok": False, "messages": msgs}
    d = default_install_dir()
    try:
        for lnk in (
            os.path.join(shortcut.desktop_dir(), APP_NAME + ".lnk"),
            os.path.join(shortcut.start_menu_dir(), APP_NAME, APP_NAME + ".lnk"),
        ):
            if os.path.isfile(lnk):
                try:
                    os.remove(lnk)
                    msgs.append("已删除快捷方式：%s" % os.path.basename(lnk))
                except Exception as e:
                    msgs.append("删除快捷方式失败：%s" % e)
        try:
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
            msgs.append("已移除卸载登记")
        except Exception:
            pass

        sm = os.path.join(shortcut.start_menu_dir(), APP_NAME)
        if os.path.isdir(sm):
            try:
                shutil.rmtree(sm)
            except Exception:
                pass

        if os.path.isdir(d):
            removed = _remove_install_dir(d)
            if removed:
                msgs.append("已删除程序目录：%s" % d)
            else:
                msgs.append("程序正在运行，目录将在下次开机时自动清理：%s" % d)
        result["ok"] = True
        msgs.append("账号数据（~/.wb-switch）已保留，删除它会丢失已保存的账号列表。")
    except Exception as e:
        msgs.append("卸载出错：%s" % e)
    return result


def _remove_install_dir(directory: str) -> bool:
    """
    删除安装目录。运行中的 exe 无法直接删，但可以在 NTFS 上重命名，
    重命名后进程继续运行、其余文件即可删除，残留的 .old 交给 RunOnce 清理。
    """
    if not os.path.isdir(directory):
        return True

    # 1) 直接删（程序没在运行时一次成功）
    try:
        shutil.rmtree(directory)
        return True
    except Exception:
        pass

    # 2) 重命名运行中的 exe，再删目录
    exe = os.path.join(directory, EXE_NAME)
    if os.path.isfile(exe):
        try:
            os.replace(exe, exe + ".old")
        except Exception:
            pass
    try:
        shutil.rmtree(directory)
        return True
    except Exception:
        pass

    # 3) 删掉能删的，剩下的挂到 RunOnce 下次登录清理
    leftovers = False
    try:
        for name in os.listdir(directory):
            p = os.path.join(directory, name)
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
            except Exception:
                leftovers = True
    except Exception:
        leftovers = True

    if leftovers:
        try:
            key = r"Software\Microsoft\Windows\CurrentVersion\RunOnce"
            with winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_WRITE) as k:
                winreg.SetValueEx(
                    k, "WorkBuddySwitchCleanup", 0, winreg.REG_SZ,
                    'cmd /c rmdir /s /q "%s"' % directory,
                )
        except Exception:
            pass
    return not os.path.isdir(directory)
