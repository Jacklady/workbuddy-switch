# -*- coding: utf-8 -*-
"""
WorkBuddy Switch - 主入口
=========================
无参数          启动主界面
--uninstall     卸载（GUI 确认）
--install       打开安装向导
--heal          静默跑一次自愈后退出（供计划任务/脚本调用）
--version       打印版本
"""
from __future__ import annotations

import sys


def _run_uninstall() -> int:
    from PySide6.QtWidgets import QApplication, QMessageBox

    import installer

    app = QApplication(sys.argv)
    app.setApplicationName("WorkBuddy Switch")
    ans = QMessageBox.question(
        None, "卸载 WorkBuddy Switch",
        "将删除程序文件与快捷方式，并移除卸载登记。\n\n"
        "已保存的账号列表（~/.wb-switch）会保留。\n\n确定卸载吗？",
        QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        QMessageBox.StandardButton.No,
    )
    if ans != QMessageBox.StandardButton.Yes:
        return 0
    result = installer.uninstall()
    QMessageBox.information(None, "卸载完成", "\n".join(result.get("messages", [])))
    return 0


def main() -> int:
    args = [a.lower() for a in sys.argv[1:]]

    if "--version" in args or "-v" in args:
        import core
        print(core.APP_VERSION)
        return 0

    if "--install" in args or "--setup" in args:
        import setup_gui
        return setup_gui.main()

    if "--uninstall" in args:
        return _run_uninstall()

    if "--heal" in args:
        import core
        actions = core.self_heal()
        if actions:
            print("\n".join(actions))
        else:
            print("state ok")
        return 0

    import gui
    return gui.main()


if __name__ == "__main__":
    sys.exit(main())
