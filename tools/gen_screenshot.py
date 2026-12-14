# -*- coding: utf-8 -*-
"""
生成 README 用的界面截图（用虚构账号数据，避免泄露真实账号）。
"""
from __future__ import annotations

import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

SRC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")
sys.path.insert(0, SRC)

from PySide6.QtGui import QFontDatabase  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

import gui  # noqa: E402

FONT_DIRS = [r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\msyhbd.ttc"]

_DAY = 86400000
_now = int(time.time() * 1000)


def _fake_accounts() -> list[dict]:
    rows = [
        ("cn", "星空项目组", "7c41d9e2-5a10-4b33-9f01-8e2a1c3d5f01", 120),
        ("cn", "设计部-小林", "e83a15f7-2d49-4c88-a712-6b9f0d2e4a02", 120),
        ("cn", "内容运营", "2f90bc41-77e6-4a0d-8c35-1d7a5e9b2c03", 120),
        ("cn", "测试专用号", "9d27e6a3-4f18-4b62-9d07-3c8e2a1f6b04", 120),
        ("cn", "个人账号", "c5b18f40-9a73-4e25-b6d9-7f1c3a8e2d05", 3),
        ("ai", "studio.team", "4a7e2c90-1b56-4d83-a0f7-9e5c2b8d3a11", 260),
        ("ai", "research-alt", "8e13d5b7-6c02-4a91-b48e-2f7d0c5a9e12", 260),
        ("ai", "backup-01", "1c6f9a24-3e85-4b70-8d12-5a9b7e3c0f13", 260),
    ]
    out = []
    for variant, name, uid, days in rows:
        out.append({
            "uid": uid,
            "nickname": name,
            "variant": variant,
            "expiresAt": _now + days * _DAY,
            "refreshExpiresAt": _now + days * _DAY,
        })
    return out


def main() -> None:
    app = QApplication(sys.argv)
    for f in FONT_DIRS:
        if os.path.isfile(f):
            QFontDatabase.addApplicationFont(f)

    fake = _fake_accounts()
    current = {"cn": fake[1]["uid"], "ai": fake[5]["uid"]}

    gui.core.load_accounts = lambda: fake
    gui.core.current_uid = lambda v="cn": current.get(v, "")
    gui.core.status_summary = lambda: {
        "accounts": len(fake),
        "accounts_ok": True,
        "cn_uid": current["cn"],
        "ai_uid": current["ai"],
        "cn_name": fake[1]["nickname"],
        "ai_name": fake[5]["nickname"],
        "junction_ok": True,
        "running": True,
        "accounts_path": "~/.wb-switch/accounts.json",
        "auth_dir": "~/.workbuddy/auth",
    }

    app.setStyleSheet(gui.QSS)
    win = gui.MainWindow()
    win.resize(int(os.environ.get("WB_W", "1060")), int(os.environ.get("WB_H", "792")))
    win.show()
    if len(win.cards) > 1:
        win._select(win.cards[1].acc)
    win._append_log("已保存当前登录账号：「设计部-小林」（国内版）")
    win._append_log("» 校验通过：存储联接正常，本地会话已共享")
    for _ in range(5):
        app.processEvents()

    out_dir = os.path.join(os.path.dirname(SRC), "docs")
    os.makedirs(out_dir, exist_ok=True)
    out = os.path.join(out_dir, os.environ.get("WB_OUT", "screenshot.png"))
    win.grab().save(out)
    print("wrote", out, os.path.getsize(out), "bytes")


if __name__ == "__main__":
    main()
