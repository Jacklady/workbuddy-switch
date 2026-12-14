# -*- coding: utf-8 -*-
"""
WorkBuddy Switch - 图形界面
===========================
PySide6 实现。界面只负责展示与交互，所有实际动作在 core 里，
切换动作放到后台线程执行（关进程要等几秒，不能卡住窗口）。
"""
from __future__ import annotations

import os
import sys

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QColor, QFont, QIcon
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

import core


def resource_path(rel: str) -> str:
    """兼容源码运行与 PyInstaller 单文件打包后的资源定位。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def _short(text: str, limit: int = 18) -> str:
    text = str(text)
    return text if len(text) <= limit else text[: limit - 1] + "…"


QSS = """
* {
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QMainWindow, #root {
    background: #16181d;
}
#header {
    background: #1d2027;
    border-bottom: 1px solid #2a2e37;
}
#title {
    font-size: 17px;
    font-weight: 600;
    color: #f2f4f8;
}
#subtitle {
    color: #7d8592;
    font-size: 12px;
}
.chip {
    background: #23272f;
    border: 1px solid #2f343e;
    border-radius: 11px;
    padding: 4px 11px;
    color: #9aa3b2;
    font-size: 12px;
}
.chip-ok { color: #4ade80; border-color: #2b4433; background: #1b2a20; }
.chip-warn { color: #fbbf24; border-color: #453a22; background: #2a241a; }
.chip-err { color: #f87171; border-color: #452626; background: #2a1c1c; }

QTableWidget {
    background: #1a1d23;
    alternate-background-color: #1e222a;
    border: 1px solid #2a2e37;
    border-radius: 8px;
    gridline-color: transparent;
    selection-background-color: #2b3648;
    selection-color: #ffffff;
    outline: 0;
}
QTableWidget::item {
    padding: 7px 6px;
    border-bottom: 1px solid #21252c;
}
QHeaderView::section {
    background: #20242b;
    color: #8b94a3;
    border: none;
    border-bottom: 1px solid #2a2e37;
    padding: 8px 6px;
    font-weight: 600;
    font-size: 12px;
}
QPushButton {
    background: #262b34;
    color: #dfe4ec;
    border: 1px solid #333946;
    border-radius: 7px;
    padding: 8px 16px;
    font-weight: 500;
}
QPushButton:hover { background: #2e3440; border-color: #3f475a; }
QPushButton:pressed { background: #232830; }
QPushButton:disabled { color: #5b6270; background: #20242b; border-color: #2a2e37; }
QPushButton#primary {
    background: #3b6fe0;
    border: 1px solid #4a7ce8;
    color: #ffffff;
    font-weight: 600;
}
QPushButton#primary:hover { background: #4a7ce8; }
QPushButton#primary:disabled { background: #2a3a56; border-color: #2f405e; color: #7d8ba3; }
QTextEdit#log {
    background: #12141a;
    border: 1px solid #262b33;
    border-radius: 8px;
    color: #96a0b0;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    padding: 8px;
}
QScrollBar:vertical {
    background: transparent; width: 9px; margin: 2px;
}
QScrollBar::handle:vertical {
    background: #363c48; border-radius: 4px; min-height: 24px;
}
QScrollBar::handle:vertical:hover { background: #454c5c; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar:horizontal { background: transparent; height: 9px; margin: 2px; }
QScrollBar::handle:horizontal { background: #363c48; border-radius: 4px; min-width: 24px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }
"""


class SwitchWorker(QThread):
    finished_with_result = Signal(dict)

    def __init__(self, acc: dict, restart: bool, parent=None):
        super().__init__(parent)
        self.acc = acc
        self.restart = restart

    def run(self) -> None:
        try:
            result = core.switch_account(self.acc, restart=self.restart)
        except Exception as e:  # 兜底，绝不让线程静默死掉
            result = {"ok": False, "messages": ["未预期的错误：%s" % e], "variant": "", "uid": ""}
        self.finished_with_result.emit(result)


class HealWorker(QThread):
    finished_with_result = Signal(list)

    def run(self) -> None:
        try:
            actions = core.self_heal()
        except Exception as e:
            actions = ["自愈出错：%s" % e]
        self.finished_with_result.emit(actions)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("%s v%s" % (core.APP_NAME, core.APP_VERSION))
        self.resize(980, 700)
        self.setMinimumSize(760, 540)
        self.accounts: list[dict] = []
        self.worker = None
        self.healer = None

        icon_path = resource_path(os.path.join("assets", "icon.ico"))
        if os.path.isfile(icon_path):
            self.setWindowIcon(QIcon(icon_path))

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        layout.addWidget(self._build_header())

        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(18, 14, 18, 14)
        body_layout.setSpacing(12)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["平台", "昵称", "UID", "有效期", "当前"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.doubleClicked.connect(self._on_double_click)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(0, 88)
        self.table.setColumnWidth(2, 104)
        self.table.setColumnWidth(3, 158)
        self.table.setColumnWidth(4, 84)
        body_layout.addWidget(self.table, 3)

        body_layout.addWidget(self._build_actions())

        self.log_view = QTextEdit()
        self.log_view.setObjectName("log")
        self.log_view.setReadOnly(True)
        self.log_view.setFixedHeight(116)
        body_layout.addWidget(self.log_view, 1)

        layout.addWidget(body, 1)

        self.status = self.statusBar()
        self.status.setStyleSheet("color:#7d8592; background:#1d2027; border-top:1px solid #2a2e37;")
        self.status.showMessage("就绪")

        self.reload()

    # ---------------- 界面搭建 ----------------
    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(72)
        h = QHBoxLayout(header)
        h.setContentsMargins(20, 12, 20, 12)
        h.setSpacing(10)

        left = QVBoxLayout()
        left.setSpacing(2)
        title = QLabel("WorkBuddy Switch")
        title.setObjectName("title")
        subtitle = QLabel("多账号一键切换 · 账号文件与自愈状态自动校验")
        subtitle.setObjectName("subtitle")
        left.addWidget(title)
        left.addWidget(subtitle)
        h.addLayout(left)
        h.addStretch(1)

        self.chip_accounts = QLabel("账号 —")
        self.chip_current = QLabel("当前 —")
        self.chip_junction = QLabel("存储 —")
        self.chip_running = QLabel("进程 —")
        for chip in (self.chip_accounts, self.chip_current, self.chip_junction, self.chip_running):
            chip.setProperty("class", "chip")
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            h.addWidget(chip)
        return header

    def _build_actions(self) -> QWidget:
        bar = QFrame()
        row = QHBoxLayout(bar)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(9)

        self.btn_switch = QPushButton("切换并重启")
        self.btn_switch.setObjectName("primary")
        self.btn_switch.setToolTip("关闭 WorkBuddy → 写入目标账号 → 自动启动")
        self.btn_switch.clicked.connect(lambda: self._do_switch(restart=True))

        self.btn_write = QPushButton("仅写入")
        self.btn_write.setToolTip("只写账号文件，不关闭也不重启 WorkBuddy（下次启动生效）")
        self.btn_write.clicked.connect(lambda: self._do_switch(restart=False))

        self.btn_capture = QPushButton("保存当前")
        self.btn_capture.setToolTip("把当前 WorkBuddy 登录的账号存进列表。\n新增账号：先在 WorkBuddy 里登录，再点这里")
        self.btn_capture.clicked.connect(self._do_capture)

        self.btn_heal = QPushButton("自愈修复")
        self.btn_heal.setToolTip("校验存储联接、共享本地会话、同步会话列表")
        self.btn_heal.clicked.connect(self._do_heal)

        self.btn_refresh = QPushButton("刷新")
        self.btn_refresh.clicked.connect(self.reload)

        self.btn_open = QPushButton("数据目录")
        self.btn_open.setToolTip("打开 ~/.wb-switch")
        self.btn_open.clicked.connect(lambda: core.open_folder(core.DATA_DIR))

        row.addWidget(self.btn_switch)
        row.addWidget(self.btn_write)
        row.addWidget(self.btn_capture)
        row.addWidget(self.btn_heal)
        row.addStretch(1)
        row.addWidget(self.btn_refresh)
        row.addWidget(self.btn_open)
        return bar

    # ---------------- 数据加载 ----------------
    def reload(self) -> None:
        self.accounts = core.load_accounts()
        if not self.accounts:
            # 首次运行：自动把当前登录态收进列表，避免开箱是空列表
            captured = []
            for v in ("cn", "ai"):
                rec = core.capture_current(v)
                if rec:
                    captured.append("「%s」（%s）" % (rec.get("nickname"),
                                                    core.VARIANT_LABEL.get(v, v)))
            if captured:
                self._append_log("首次运行：已自动保存当前登录账号 " + "、".join(captured))
            self.accounts = core.load_accounts()
        self.table.setRowCount(0)
        cur_cn = core.current_uid("cn")
        cur_ai = core.current_uid("ai")

        ordered = sorted(
            self.accounts,
            key=lambda a: (0 if core.account_variant(a) == "cn" else 1,
                           core.account_label(a).lower()),
        )
        for acc in ordered:
            variant = core.account_variant(acc)
            uid = core.account_uid(acc)
            is_current = uid and uid == (cur_cn if variant == "cn" else cur_ai)
            self._add_row(acc, variant, uid, is_current)

        state = core.status_summary()
        self.chip_accounts.setText("账号 %d" % state["accounts"])
        self._set_chip(self.chip_accounts, "chip-ok" if state["accounts_ok"] else "chip-err")

        cur_text = []
        if state["cn_name"]:
            cur_text.append("国内 " + _short(state["cn_name"]))
        if state["ai_name"]:
            cur_text.append("海外 " + _short(state["ai_name"]))
        self.chip_current.setText("当前 " + (" / ".join(cur_text) if cur_text else "未登录"))
        self._set_chip(self.chip_current, "chip-ok" if cur_text else "chip-warn")

        self.chip_junction.setText("存储 " + ("已联通" if state["junction_ok"] else "需修复"))
        self._set_chip(self.chip_junction, "chip-ok" if state["junction_ok"] else "chip-warn")

        self.chip_running.setText("进程 " + ("运行中" if state["running"] else "未运行"))
        self._set_chip(self.chip_running, "chip-ok" if state["running"] else "")

        if not self.accounts:
            self._append_log("未找到账号库：%s" % core.ACCOUNTS_JSON)
            self._append_log("请确认旧版 workbuddy-switch 已经登录过账号（账号库由它维护）。")
        self.status.showMessage("已加载 %d 个账号" % len(self.accounts))

    def _set_chip(self, chip: QLabel, css_class: str) -> None:
        chip.setProperty("class", "chip " + css_class)
        chip.style().unpolish(chip)
        chip.style().polish(chip)

    def _add_row(self, acc: dict, variant: str, uid: str, is_current: bool) -> None:
        row = self.table.rowCount()
        self.table.insertRow(row)
        center = Qt.AlignmentFlag.AlignCenter

        platform = QTableWidgetItem(core.VARIANT_LABEL.get(variant, variant))
        platform.setForeground(QColor("#7ea6ff" if variant == "cn" else "#c792ea"))
        platform.setData(Qt.ItemDataRole.UserRole, acc)
        platform.setTextAlignment(center)
        self.table.setItem(row, 0, platform)

        name = QTableWidgetItem(core.account_label(acc))
        if is_current:
            f = QFont()
            f.setBold(True)
            name.setFont(f)
        name.setTextAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
        self.table.setItem(row, 1, name)

        uid_item = QTableWidgetItem(uid[:8] if uid else "-")
        uid_item.setForeground(QColor("#6f7887"))
        f = QFont("Consolas", 9)
        uid_item.setFont(f)
        uid_item.setTextAlignment(center)
        self.table.setItem(row, 2, uid_item)

        exp_text, exp_state = core.fmt_expiry(acc)
        exp_item = QTableWidgetItem(exp_text)
        color = {"ok": "#8b94a3", "warn": "#fbbf24", "expired": "#f87171"}[exp_state]
        exp_item.setForeground(QColor(color))
        exp_item.setTextAlignment(center)
        self.table.setItem(row, 3, exp_item)

        mark = QTableWidgetItem("● 当前" if is_current else "")
        if is_current:
            mark.setForeground(QColor("#4ade80"))
        mark.setTextAlignment(center)
        self.table.setItem(row, 4, mark)

        self.table.setRowHeight(row, 38)

    # ---------------- 动作 ----------------
    def _selected_account(self) -> dict | None:
        row = self.table.currentRow()
        if row < 0:
            return None
        item = self.table.item(row, 0)
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _on_double_click(self, _index) -> None:
        self._do_switch(restart=True)

    def _do_capture(self) -> None:
        saved = []
        for v in ("cn", "ai"):
            rec = core.capture_current(v)
            if rec:
                saved.append("「%s」（%s）" % (rec.get("nickname"), core.VARIANT_LABEL.get(v, v)))
        if saved:
            self._append_log("已保存当前登录账号：" + "、".join(saved))
            self.status.showMessage("已保存当前账号")
        else:
            self._append_log("没能读到登录态：请在 WorkBuddy 里登录后再点「保存当前」")
            self.status.showMessage("未检测到登录态")
        self.reload()

    def _on_context_menu(self, pos) -> None:
        index = self.table.indexAt(pos)
        if not index.isValid():
            return
        self.table.selectRow(index.row())
        acc = self._selected_account()
        if not acc:
            return
        menu = QMenu(self)
        act_switch = menu.addAction("切换并重启")
        act_write = menu.addAction("仅写入（不重启）")
        menu.addSeparator()
        act_rename = menu.addAction("重命名…")
        act_delete = menu.addAction("从列表移除")
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is act_switch:
            self._do_switch(restart=True)
        elif chosen is act_write:
            self._do_switch(restart=False)
        elif chosen is act_rename:
            self._rename_account(acc)
        elif chosen is act_delete:
            self._delete_account(acc)

    def _rename_account(self, acc: dict) -> None:
        name, ok = QInputDialog.getText(
            self, "重命名账号", "显示名称：", text=core.account_label(acc)
        )
        if ok and name.strip():
            if core.rename_account(acc, name.strip()):
                self._append_log("已重命名为「%s」" % name.strip())
                self.reload()

    def _delete_account(self, acc: dict) -> None:
        ans = QMessageBox.question(
            self, "从列表移除",
            "只从列表移除「%s」，不会影响 WorkBuddy 当前登录。\n确定吗？" % core.account_label(acc),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            if core.delete_account(acc):
                self._append_log("已从列表移除「%s」" % core.account_label(acc))
                self.reload()

    def _do_switch(self, restart: bool) -> None:
        acc = self._selected_account()
        if not acc:
            QMessageBox.information(self, "未选择", "请先在列表里选一个账号。")
            return
        if self.worker and self.worker.isRunning():
            return

        label = core.account_label(acc)
        variant = core.account_variant(acc)
        if restart and core.is_workbuddy_running():
            ans = QMessageBox.question(
                self,
                "确认切换",
                "即将关闭正在运行的 WorkBuddy，并切换到账号：\n\n"
                "    %s（%s）\n\n"
                "注意：当前正在进行的对话会被中断，未保存的输入会丢失。\n"
                "确定继续吗？" % (label, core.VARIANT_LABEL.get(variant, variant)),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        self._set_busy(True)
        self._append_log("— 开始切换：%s（%s）—" % (label, core.VARIANT_LABEL.get(variant, variant)))
        self.status.showMessage("正在切换…")

        self.worker = SwitchWorker(acc, restart, self)
        self.worker.finished_with_result.connect(self._on_switch_done)
        self.worker.start()

    def _on_switch_done(self, result: dict) -> None:
        self._set_busy(False)
        for msg in result.get("messages", []):
            self._append_log(("» " if result.get("ok") else "- ") + msg)
        if result.get("ok"):
            self._append_log("— 切换完成 —")
            self.status.showMessage("切换成功")
        else:
            self.status.showMessage("切换失败")
            QMessageBox.warning(self, "切换失败", "\n".join(result.get("messages", [])[-3:]))
        self.reload()
        self.worker = None

    def _do_heal(self) -> None:
        if self.healer and self.healer.isRunning():
            return
        self.btn_heal.setEnabled(False)
        self.status.showMessage("正在自愈…")
        self._append_log("— 开始自愈检查 —")
        self.healer = HealWorker(self)
        self.healer.finished_with_result.connect(self._on_heal_done)
        self.healer.start()

    def _on_heal_done(self, actions: list) -> None:
        self.btn_heal.setEnabled(True)
        if actions:
            for a in actions:
                self._append_log("» " + str(a))
            self._append_log("— 自愈完成，已修复 %d 项 —" % len(actions))
            self.status.showMessage("自愈完成")
        else:
            self._append_log("· 检查完毕，所有状态正常，无需修复")
            self.status.showMessage("状态正常")
        self.reload()
        self.healer = None

    def _set_busy(self, busy: bool) -> None:
        for btn in (self.btn_switch, self.btn_write, self.btn_heal, self.btn_refresh):
            btn.setEnabled(not busy)
        self.table.setEnabled(not busy)

    def _append_log(self, text: str) -> None:
        self.log_view.append(text)
        self.log_view.verticalScrollBar().setValue(
            self.log_view.verticalScrollBar().maximum()
        )


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(core.APP_NAME)
    app.setApplicationVersion(core.APP_VERSION)
    app.setStyleSheet(QSS)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
