# -*- coding: utf-8 -*-
"""
创建 / 读取 Windows 快捷方式（.lnk）
====================================
优先用 ctypes 直接调用 COM（IShellLinkW + IPersistFile），
不依赖 PowerShell / VBScript / pywin32，任何环境下都能用。
失败时降级到 PowerShell 的 WScript.Shell。
"""
from __future__ import annotations

import ctypes
import os
import subprocess
from ctypes import POINTER, Structure, byref, c_void_p
from ctypes import wintypes as wt

HRESULT = ctypes.c_long
CLSCTX_INPROC_SERVER = 1

CLSID_SHELLLINK = "{00021401-0000-0000-C000-000000000046}"
IID_ISHELLLINK_W = "{000214F9-0000-0000-C000-000000000046}"
IID_IPERSISTFILE = "{0000010B-0000-0000-C000-000000000046}"

ole32 = ctypes.WinDLL("ole32")


class GUID(Structure):
    _fields_ = [
        ("Data1", ctypes.c_ulong),
        ("Data2", ctypes.c_ushort),
        ("Data3", ctypes.c_ushort),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    def __init__(self, text: str = "") -> None:
        super().__init__()
        if text:
            self.parse(text)

    def parse(self, text: str) -> None:
        text = text.strip().strip("{}")
        parts = text.split("-")
        self.Data1 = int(parts[0], 16)
        self.Data2 = int(parts[1], 16)
        self.Data3 = int(parts[2], 16)
        raw = bytes.fromhex(parts[3] + parts[4])
        for i, b in enumerate(raw):
            self.Data4[i] = b


def _vtable_method(ptr: c_void_p, index: int, restype, *argtypes):
    """按 vtable 下标取出接口方法并包装成可调用函数。"""
    vtbl = ctypes.cast(ptr, POINTER(POINTER(c_void_p))).contents
    proto = ctypes.WINFUNCTYPE(restype, c_void_p, *argtypes)
    return proto(vtbl[index])


def _check(hr: int, what: str) -> None:
    if hr != 0:
        raise OSError("COM 调用失败 (%s) hr=0x%08X" % (what, hr & 0xFFFFFFFF))


def _create_via_com(lnk_path: str, target: str, arguments: str,
                    workdir: str, icon: str, desc: str) -> None:
    ole32.CoInitialize(None)
    clsid = GUID(CLSID_SHELLLINK)
    iid_link = GUID(IID_ISHELLLINK_W)
    iid_persist = GUID(IID_IPERSISTFILE)

    p_link = c_void_p()
    hr = ole32.CoCreateInstance(
        byref(clsid), None, CLSCTX_INPROC_SERVER, byref(iid_link), byref(p_link)
    )
    _check(hr, "CoCreateInstance")
    try:
        # IShellLinkW: 7=SetDescription 9=SetWorkingDirectory
        #              11=SetArguments 17=SetIconLocation 20=SetPath
        if desc:
            _vtable_method(p_link, 7, HRESULT, wt.LPCWSTR)(p_link, desc)
        if workdir:
            _vtable_method(p_link, 9, HRESULT, wt.LPCWSTR)(p_link, workdir)
        if arguments:
            _vtable_method(p_link, 11, HRESULT, wt.LPCWSTR)(p_link, arguments)
        if icon:
            _vtable_method(p_link, 17, HRESULT, wt.LPCWSTR, ctypes.c_int)(
                p_link, icon, 0
            )
        _check(_vtable_method(p_link, 20, HRESULT, wt.LPCWSTR, wt.DWORD)(p_link, target, 0),
               "SetPath")

        # 取 IPersistFile 接口
        p_persist = c_void_p()
        hr = _vtable_method(p_link, 0, HRESULT, POINTER(GUID), POINTER(c_void_p))(
            p_link, byref(iid_persist), byref(p_persist)
        )
        _check(hr, "QueryInterface IPersistFile")
        try:
            # IPersistFile: 6=Save
            _check(_vtable_method(p_persist, 6, HRESULT, wt.LPCWSTR, ctypes.c_int)(
                p_persist, os.path.abspath(lnk_path), 1), "IPersistFile::Save")
        finally:
            _vtable_method(p_persist, 2, ctypes.c_ulong)(p_persist)  # Release
    finally:
        _vtable_method(p_link, 2, ctypes.c_ulong)(p_link)  # Release


def _create_via_powershell(lnk_path: str, target: str, arguments: str,
                           workdir: str, icon: str, desc: str) -> None:
    def esc(s: str) -> str:
        return (s or "").replace("'", "''")

    script = [
        "$ws = New-Object -ComObject WScript.Shell",
        "$s = $ws.CreateShortcut('%s')" % esc(os.path.abspath(lnk_path)),
        "$s.TargetPath = '%s'" % esc(target),
    ]
    if arguments:
        script.append("$s.Arguments = '%s'" % esc(arguments))
    if workdir:
        script.append("$s.WorkingDirectory = '%s'" % esc(workdir))
    if icon:
        script.append("$s.IconLocation = '%s'" % esc(icon))
    if desc:
        script.append("$s.Description = '%s'" % esc(desc))
    script.append("$s.Save()")
    script.append("exit 0")
    proc = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
         "-Command", "; ".join(script)],
        capture_output=True, text=True, timeout=30,
    )
    if proc.returncode != 0 or not os.path.isfile(lnk_path):
        raise OSError("PowerShell 创建快捷方式失败: %s" % (proc.stderr or "")[:300])


def create_shortcut(lnk_path: str, target: str, arguments: str = "",
                    workdir: str = "", icon: str = "", desc: str = "") -> bool:
    """创建 .lnk 快捷方式，成功返回 True。"""
    os.makedirs(os.path.dirname(os.path.abspath(lnk_path)), exist_ok=True)
    if os.path.exists(lnk_path):
        try:
            os.remove(lnk_path)
        except Exception:
            pass
    for impl in (_create_via_com, _create_via_powershell):
        try:
            impl(lnk_path, target, arguments, workdir, icon, desc)
            if os.path.isfile(lnk_path):
                return True
        except Exception:
            continue
    return False


def read_shortcut_target(lnk_path: str) -> str:
    """读回 .lnk 指向的目标路径（用于自检），失败返回空串。"""
    try:
        ole32.CoInitialize(None)
        p_link = c_void_p()
        hr = ole32.CoCreateInstance(
            byref(GUID(CLSID_SHELLLINK)), None, CLSCTX_INPROC_SERVER,
            byref(GUID(IID_ISHELLLINK_W)), byref(p_link),
        )
        if hr != 0:
            return ""
        try:
            p_persist = c_void_p()
            hr = _vtable_method(p_link, 0, HRESULT, POINTER(GUID), POINTER(c_void_p))(
                p_link, byref(GUID(IID_IPERSISTFILE)), byref(p_persist)
            )
            if hr != 0:
                return ""
            try:
                hr = _vtable_method(p_persist, 5, HRESULT, wt.LPCWSTR, ctypes.c_int)(
                    p_persist, os.path.abspath(lnk_path), 0
                )
                if hr != 0:
                    return ""
                buf = ctypes.create_unicode_buffer(1024)
                hr = _vtable_method(
                    p_link, 3, HRESULT,
                    ctypes.c_wchar_p, ctypes.c_int, c_void_p, wt.DWORD,
                )(p_link, buf, 1024, None, 0)
                return buf.value if hr == 0 else ""
            finally:
                _vtable_method(p_persist, 2, ctypes.c_ulong)(p_persist)
        finally:
            _vtable_method(p_link, 2, ctypes.c_ulong)(p_link)
    except Exception:
        return ""


def desktop_dir() -> str:
    """桌面路径（优先 UserProfile\\Desktop，兼容被重定向的情况）。"""
    candidates = []
    up = os.environ.get("USERPROFILE")
    if up:
        candidates.append(os.path.join(up, "Desktop"))
    candidates.append(os.path.join(os.path.expanduser("~"), "Desktop"))
    for c in candidates:
        if os.path.isdir(c):
            return c
    return candidates[0]


def start_menu_dir() -> str:
    appdata = os.environ.get("APPDATA") or os.path.join(
        os.path.expanduser("~"), "AppData", "Roaming")
    return os.path.join(appdata, "Microsoft", "Windows", "Start Menu", "Programs")
