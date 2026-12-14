# -*- coding: utf-8 -*-
"""
WorkBuddy Switch - 安装向导
===========================
独立的安装程序入口（打包为 WorkBuddySwitch-Setup.exe）。
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFontDatabase, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

import installer

QSS = """
* { font-family: "Microsoft YaHei UI","Segoe UI",sans-serif; font-size: 13px; }
#root { background: #0f1115; }
#title { font-size: 19px; font-weight: 600; color: #f4f7fc; }
#sub { color: #78829a; font-size: 12px; }
QLabel { color: #d8dfea; }
#sectionTitle { color: #8b95a8; font-size: 12px; font-weight: 600; }
QLineEdit {
    background: #161b24; border: 1px solid #232b38; border-radius: 7px;
    padding: 7px 10px; color: #d8dfea; selection-background-color: #4f92ff;
}
QLineEdit:focus { border-color: #4f92ff; }
QCheckBox { color: #d8dfea; spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px; border-radius: 4px;
    border: 1px solid #38445a; background: #161b24;
}
QCheckBox::indicator:checked { background: #4f92ff; border-color: #6ba1ff; }
QPushButton {
    background: #1b212b; color: #d8dfea; border: 1px solid #28313e;
    border-radius: 7px; padding: 8px 16px; font-weight: 500;
}
QPushButton:hover { background: #222b38; border-color: #38445a; }
QPushButton:disabled { color: #5b6373; background: #161a22; border-color: #1f2631; }
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4f92ff, stop:1 #3d74e0);
    border: 1px solid #6ba1ff; border-radius: 9px; color: #fff; font-weight: 600;
    padding: 9px 26px;
}
QPushButton#primary:hover { background: #6ba1ff; }
QPushButton#primary:disabled { background: #1b2534; border-color: #232f42; color: #66718a; }
QProgressBar {
    background: #161b24; border: 1px solid #1f2631; border-radius: 6px;
    height: 10px; text-align: center; color: transparent;
}
QProgressBar::chunk { background: #4f92ff; border-radius: 5px; }
#status { color: #78829a; font-size: 12px; }
#done { color: #4ade80; font-size: 12px; }
#err { color: #f87171; font-size: 12px; }
"""


class InstallWorker(QThread):
    progress = Signal(int, str)
    finished_with_result = Signal(dict)

    def __init__(self, target: str, desktop: bool, start_menu: bool, parent=None):
        super().__init__(parent)
        self.target = target
        self.desktop = desktop
        self.start_menu = start_menu

    def run(self) -> None:
        try:
            result = installer.install(
                self.target, self.desktop, self.start_menu,
                progress=lambda p, m: self.progress.emit(p, m),
            )
        except Exception as e:
            result = {"ok": False, "messages": ["未预期的错误：%s" % e], "install_dir": self.target}
        self.finished_with_result.emit(result)


def resource_path(rel: str) -> str:
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


class SetupWindow(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setObjectName("root")
        self.setWindowTitle("WorkBuddy Switch 安装程序")
        self.setFixedSize(600, 470)
        icon = resource_path(os.path.join("assets", "icon.ico"))
        if os.path.isfile(icon):
            self.setWindowIcon(QIcon(icon))

        self.worker = None
        self.done = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 20)
        layout.setSpacing(14)

        layout.addLayout(self._build_head())
        layout.addWidget(self._divider())

        layout.addWidget(self._label("安装位置", "sectionTitle"))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.path_edit = QLineEdit(installer.default_install_dir())
        browse = QPushButton("浏览…")
        browse.setFixedWidth(74)
        browse.clicked.connect(self._browse)
        row.addWidget(self.path_edit, 1)
        row.addWidget(browse)
        layout.addLayout(row)

        layout.addSpacing(4)
        self.cb_desktop = QCheckBox("创建桌面快捷方式")
        self.cb_desktop.setChecked(True)
        self.cb_start = QCheckBox("创建开始菜单快捷方式")
        self.cb_start.setChecked(True)
        layout.addWidget(self.cb_desktop)
        layout.addWidget(self.cb_start)

        layout.addStretch(1)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        layout.addWidget(self.progress)

        self.status = self._label("准备就绪", "status")
        layout.addWidget(self.status)

        layout.addWidget(self._divider())

        btns = QHBoxLayout()
        current = installer.installed_version()
        hint = "检测到已安装 v%s，可覆盖升级" % current if current else ""
        self.hint_label = self._label(hint, "status")
        btns.addWidget(self.hint_label)
        btns.addStretch(1)

        self.btn_uninstall = QPushButton("卸载")
        self.btn_uninstall.setVisible(bool(current))
        self.btn_uninstall.clicked.connect(self._do_uninstall)
        btns.addWidget(self.btn_uninstall)

        self.btn_cancel = QPushButton("退出")
        self.btn_cancel.clicked.connect(self.close)
        btns.addWidget(self.btn_cancel)

        self.btn_install = QPushButton("开始安装")
        self.btn_install.setObjectName("primary")
        self.btn_install.clicked.connect(self._do_install)
        btns.addWidget(self.btn_install)
        layout.addLayout(btns)

    def _build_head(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(14)
        icon_path = resource_path(os.path.join("assets", "icon.png"))
        if os.path.isfile(icon_path):
            pic = QLabel()
            pic.setPixmap(QIcon(icon_path).pixmap(52, 52))
            pic.setFixedSize(52, 52)
            row.addWidget(pic)
        text = QVBoxLayout()
        text.setSpacing(3)
        t = QLabel("WorkBuddy Switch")
        t.setObjectName("title")
        s = QLabel("多账号一键切换 · 自动校验账号文件与共享会话   v%s" % installer.APP_VERSION)
        s.setObjectName("sub")
        text.addWidget(t)
        text.addWidget(s)
        row.addLayout(text, 1)
        return row

    def _divider(self) -> QFrame:
        line = QFrame()
        line.setFrameShape(QFrame.Shape.HLine)
        line.setStyleSheet("background:#262b33; border:none; max-height:1px;")
        return line

    def _label(self, text: str, name: str) -> QLabel:
        lb = QLabel(text)
        lb.setObjectName(name)
        lb.setWordWrap(True)
        return lb

    # ---------------- 动作 ----------------
    def _browse(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择安装位置", self.path_edit.text())
        if d:
            self.path_edit.setText(os.path.join(d, "WorkBuddySwitch"))

    def _do_install(self) -> None:
        if self.worker and self.worker.isRunning():
            return
        target = self.path_edit.text().strip()
        if not target:
            QMessageBox.warning(self, "路径无效", "请填写安装位置。")
            return
        self.btn_install.setEnabled(False)
        self.btn_cancel.setEnabled(False)
        self.btn_uninstall.setEnabled(False)
        self.path_edit.setEnabled(False)
        self.cb_desktop.setEnabled(False)
        self.cb_start.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setValue(3)

        self.worker = InstallWorker(target, self.cb_desktop.isChecked(),
                                    self.cb_start.isChecked(), self)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_with_result.connect(self._on_done)
        self.worker.start()

    def _on_progress(self, pct: int, msg: str) -> None:
        self.progress.setValue(max(self.progress.value(), pct))
        self.status.setObjectName("status")
        self.status.setText(msg)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def _on_done(self, result: dict) -> None:
        ok = result.get("ok")
        self.progress.setValue(100 if ok else self.progress.value())
        if ok:
            self.done = True
            self.status.setObjectName("done")
            self.status.setText("安装完成 · %s" % result.get("install_dir", ""))
            self.btn_install.setText("启动程序")
            self.btn_install.setEnabled(True)
            try:
                self.btn_install.clicked.disconnect()
            except Exception:
                pass
            self.btn_install.clicked.connect(self._launch)
            self.btn_cancel.setText("关闭")
            self.btn_cancel.setEnabled(True)
            self.btn_uninstall.setVisible(False)
        else:
            self.status.setObjectName("err")
            self.status.setText("安装失败")
            self.btn_install.setEnabled(True)
            self.btn_cancel.setEnabled(True)
            self.path_edit.setEnabled(True)
            self.cb_desktop.setEnabled(True)
            self.cb_start.setEnabled(True)
            QMessageBox.warning(self, "安装失败", "\n".join(result.get("messages", [])[-5:]))
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self.worker = None

    def _launch(self) -> None:
        exe = installer.installed_exe(self.path_edit.text().strip())
        try:
            import subprocess
            subprocess.Popen([exe], cwd=os.path.dirname(exe),
                             creationflags=0x00000008, close_fds=True)
        except Exception as e:
            QMessageBox.warning(self, "启动失败", str(e))
        self.close()

    def _do_uninstall(self) -> None:
        ans = QMessageBox.question(
            self, "确认卸载",
            "将删除程序文件与快捷方式。\n\n已保存的账号列表（~/.wb-switch）会保留。\n确定卸载吗？",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        result = installer.uninstall()
        QMessageBox.information(self, "卸载", "\n".join(result.get("messages", [])))
        self.close()


def main() -> int:
    app = QApplication(sys.argv)
    app.setApplicationName("WorkBuddy Switch Setup")
    app.setStyleSheet(QSS)
    win = SetupWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
