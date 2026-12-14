# -*- coding: utf-8 -*-
"""
WorkBuddy Switch - 打包脚本
===========================
用法:
    python build.py            打包主程序 + 安装器
    python build.py app        只打包主程序
    python build.py setup      只打包安装器（需主程序已存在）
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(ROOT, "src")
DIST = os.path.join(ROOT, "dist")
BUILDDIR = os.path.join(ROOT, "build")
ICON = os.path.join(SRC, "assets", "icon.ico")
APP_NAME = "WorkBuddySwitch"
SETUP_NAME = "WorkBuddySwitch-Setup"

# 排除用不到的 Qt 模块，能显著减小体积
EXCLUDES = [
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick",
    "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.Qt3DInput", "PySide6.Qt3DLogic",
    "PySide6.Qt3DAnimation", "PySide6.Qt3DExtras",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs",
    "PySide6.QtMultimedia", "PySide6.QtMultimediaWidgets",
    "PySide6.QtQuick", "PySide6.QtQuick3D", "PySide6.QtQml", "PySide6.QtQuickWidgets",
    "PySide6.QtBluetooth", "PySide6.QtNfc", "PySide6.QtPositioning",
    "PySide6.QtSerialPort", "PySide6.QtSerialBus", "PySide6.QtTest",
    "PySide6.QtSql", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtPdf",
    "PySide6.QtPdfWidgets", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets",
    "PySide6.QtSpatialAudio", "PySide6.QtTextToSpeech", "PySide6.QtWebChannel",
    "PySide6.QtWebSockets", "PySide6.QtRemoteObjects", "PySide6.QtScxml",
    "PySide6.QtSensors", "PySide6.QtStateMachine", "PySide6.QtUiTools",
    "PySide6.QtConcurrent", "PySide6.QtHttpServer", "PySide6.QtNetworkAuth",
]


def _pyinstaller(entry: str, name: str, extra: list[str] | None = None) -> str:
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", name,
        "--icon", ICON,
        "--distpath", DIST,
        "--workpath", BUILDDIR,
        "--specpath", BUILDDIR,
        "--paths", SRC,
        "--add-data", "%s%s%s" % (os.path.join(SRC, "assets"), os.pathsep, "assets"),
        "--log-level", "WARN",
    ]
    for mod in EXCLUDES:
        cmd += ["--exclude-module", mod]
    if extra:
        cmd += extra
    cmd.append(os.path.join(SRC, entry))
    print("\n>>> " + " ".join(cmd[:12]) + " ...")
    proc = subprocess.run(cmd, cwd=ROOT)
    if proc.returncode != 0:
        raise SystemExit("PyInstaller 失败，退出码 %d" % proc.returncode)
    out = os.path.join(DIST, name + ".exe")
    if not os.path.isfile(out):
        raise SystemExit("未生成预期文件：%s" % out)
    print("OK -> %s (%.1f MB)" % (out, os.path.getsize(out) / 1024 / 1024))
    return out


def build_app() -> str:
    return _pyinstaller("app.py", APP_NAME)


def build_setup() -> str:
    app_exe = os.path.join(DIST, APP_NAME + ".exe")
    if not os.path.isfile(app_exe):
        raise SystemExit("请先打包主程序（python build.py app）")
    # 主程序作为数据文件嵌进安装器
    return _pyinstaller("setup_gui.py", SETUP_NAME, extra=[
        "--add-data", "%s%s%s" % (app_exe, os.pathsep, ".")
    ])


def main() -> None:
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    os.makedirs(DIST, exist_ok=True)
    if what in ("all", "app"):
        build_app()
    if what in ("all", "setup"):
        build_setup()
    print("\n=== dist ===")
    for f in sorted(os.listdir(DIST)):
        p = os.path.join(DIST, f)
        if os.path.isfile(p):
            print("  %-38s %7.2f MB" % (f, os.path.getsize(p) / 1024 / 1024))


if __name__ == "__main__":
    main()
