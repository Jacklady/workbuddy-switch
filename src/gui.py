# -*- coding: utf-8 -*-
"""
WorkBuddy Switch - 图形界面
===========================
PySide6 实现。界面只负责展示与交互，所有实际动作在 core 里，
切换动作放到后台线程执行（关进程要等几秒，不能卡住窗口）。

布局：顶栏（品牌 + 状态胶囊）→ 工具栏 → 账号卡片网格 → 运行日志 → 底部操作条
"""
from __future__ import annotations

import os
import sys
import zlib

from PySide6.QtCore import QPoint, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QFontDatabase, QIcon
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMenu,
    QMessageBox,
    QPushButton,
    QScrollArea,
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


def load_fonts() -> None:
    """显式挂上系统雅黑，避免打包后中文变方框。"""
    for name in ("msyh.ttc", "msyhbd.ttc", "msyhl.ttc"):
        path = os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts", name)
        if os.path.isfile(path):
            QFontDatabase.addApplicationFont(path)


# --------------------------------------------------------------------------- #
# 样式
# --------------------------------------------------------------------------- #
QSS = """
* {
    font-family: "Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 13px;
    color: #e3e8f0;
}
QMainWindow, #root { background: #0f1115; }

/* ---------- 顶栏 ---------- */
#header {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 #161c26, stop:0.55 #12161e, stop:1 #10131a);
    border-bottom: 1px solid #1c222e;
}
#logoMark {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #4c8dff, stop:1 #8b6bff);
    border-radius: 13px;
    color: #ffffff;
    font-size: 19px;
    font-weight: 700;
}
#title { font-size: 18px; font-weight: 700; color: #f4f7fc; }
#subtitle { color: #78829a; font-size: 12px; }

QLabel[chip="true"] {
    background: #161b24;
    border: 1px solid #222a37;
    border-radius: 13px;
    padding: 5px 12px;
    color: #95a0b3;
    font-size: 12px;
}
QLabel[chip="true"][level="ok"] {
    color: #63e6a0; border-color: #1f4b37; background: #11241b;
}
QLabel[chip="true"][level="warn"] {
    color: #edc361; border-color: #4a3c21; background: #221c11;
}
QLabel[chip="true"][level="err"] {
    color: #f78484; border-color: #4a2626; background: #231517;
}

/* ---------- 工具栏 ---------- */
#sectionTitle { color: #8b95a8; font-size: 12px; font-weight: 600; }
#countBadge {
    background: #1b2230; border: 1px solid #26303f; border-radius: 9px;
    color: #7fa6f0; font-size: 11px; padding: 1px 8px;
}

/* ---------- 账号卡片 ---------- */
QScrollArea { background: transparent; border: none; }
QScrollArea > QWidget > QWidget { background: transparent; }
#scrollHolder { background: transparent; }

QFrame#card {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #171c26, stop:1 #14181f);
    border: 1px solid #222a36;
    border-radius: 14px;
}
QFrame#card[hover="true"] {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #1b222d, stop:1 #171d26);
    border: 1px solid #334055;
}
QFrame#card[current="true"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 #102a20, stop:1 #141a1f);
    border: 1px solid #2a6a4c;
}
QFrame#card[current="true"][hover="true"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 #123327, stop:1 #171d26);
    border: 1px solid #3a8a64;
}
QFrame#card[selected="true"] {
    border: 1px solid #4c8dff;
    background: #16202e;
}
QFrame#card[current="true"][selected="true"] {
    border: 1px solid #4c8dff;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1,
                stop:0 #102a20, stop:1 #16202e);
}

#avatar {
    border-radius: 21px; color: #ffffff; font-size: 16px; font-weight: 700;
}
#avatar[variant="cn"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #3f7dfa, stop:1 #6a5bff);
}
#avatar[variant="ai"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #8b5cf6, stop:1 #d256ef);
}
#avatar[tone="0"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #3f7dfa, stop:1 #6a5bff);
}
#avatar[tone="1"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #0ea5e9, stop:1 #2563eb);
}
#avatar[tone="2"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #8b5cf6, stop:1 #d256ef);
}
#avatar[tone="3"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #14b8a6, stop:1 #0d9488);
}
#avatar[tone="4"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #f59e0b, stop:1 #ef7d3a);
}
#avatar[tone="5"] {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #ec4899, stop:1 #be185d);
}
#cardName { font-size: 15px; font-weight: 600; color: #f0f4fa; }
#vchip { font-size: 11px; padding: 2px 8px; border-radius: 9px; }
#vchip[variant="cn"] { color: #7fa9ff; background: #152238; }
#vchip[variant="ai"] { color: #c79bf5; background: #241a35; }
#cardUid {
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 11px; color: #6b7587;
}
#badge { font-size: 11px; padding: 2px 8px; border-radius: 8px; }
#badge[kind="current"] { color: #63e6a0; background: #11241b; border: 1px solid #1f4b37; }
#badge[kind="expired"] { color: #f78484; background: #231517; border: 1px solid #4a2626; }
#expLabel { font-size: 11px; color: #697385; }
#expValue { font-size: 11px; color: #97a1b3; }
#expValue[state="warn"] { color: #e0b45c; }
#expValue[state="expired"] { color: #ef7d7d; }

#empty { color: #5d6678; font-size: 13px; }

/* ---------- 按钮 ---------- */
QPushButton {
    background: #1b212b;
    border: 1px solid #28313e;
    border-radius: 9px;
    padding: 7px 14px;
    color: #d8dfea;
}
QPushButton:hover { background: #222b38; border-color: #38445a; }
QPushButton:pressed { background: #171d26; }
QPushButton:disabled { color: #5b6373; background: #161a22; border-color: #1f2631; }

QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4f92ff, stop:1 #3d74e0);
    border: 1px solid #6ba1ff;
    border-radius: 10px;
    color: #ffffff;
    font-size: 13px;
    font-weight: 600;
    padding: 9px 20px;
}
QPushButton#primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #66a1ff, stop:1 #4b82ec);
}
QPushButton#primary:pressed {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3f7ce6, stop:1 #3363c4);
}
QPushButton#primary:disabled {
    background: #1b2534; border-color: #232f42; color: #66718a;
}

QPushButton#ghost {
    background: transparent; border: 1px solid transparent;
    color: #8b95a8; padding: 6px 10px; border-radius: 8px;
}
QPushButton#ghost:hover { background: #1a212c; color: #d6ddea; }
QPushButton#ghost:disabled { color: #4f5766; background: transparent; }

QPushButton#more {
    background: transparent; border: 1px solid transparent; border-radius: 7px;
    color: #717b8d; padding: 0px; font-size: 13px;
}
QPushButton#more:hover { background: #232c3a; color: #dfe6f2; }

/* ---------- 底部操作条 ---------- */
#footer { background: #11151c; border-top: 1px solid #1b212c; }
#selName { font-size: 14px; font-weight: 600; color: #e7ecf5; }
#selHint { font-size: 12px; color: #6f798b; }

/* ---------- 日志 ---------- */
#logPanel { background: #12161d; border: 1px solid #1d242f; border-radius: 14px; }
#logTitle { color: #6f7a8c; font-size: 11px; font-weight: 600; }
QTextEdit#log {
    background: transparent;
    border: none;
    color: #93a0b3;
    font-family: "Cascadia Mono", "Consolas", monospace;
    font-size: 12px;
    padding: 0px;
}

/* ---------- 菜单 / 滚动条 / 状态栏 ---------- */
QMenu {
    background: #171c25; border: 1px solid #29323f;
    border-radius: 10px; padding: 6px;
}
QMenu::item { padding: 7px 24px 7px 16px; border-radius: 6px; color: #d8dfea; }
QMenu::item:selected { background: #24324a; }
QMenu::separator { height: 1px; background: #232a36; margin: 5px 10px; }

QScrollBar:vertical { background: transparent; width: 9px; margin: 2px; }
QScrollBar::handle:vertical { background: #333b49; border-radius: 4px; min-height: 26px; }
QScrollBar::handle:vertical:hover { background: #46506a; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { background: transparent; height: 9px; margin: 2px; }
QScrollBar::handle:horizontal { background: #333b49; border-radius: 4px; min-width: 26px; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

QStatusBar { background: #11151c; color: #6d7789; border-top: 1px solid #1a202a; font-size: 12px; }
QStatusBar::item { border: none; }

QInputDialog, QMessageBox { background: #141922; }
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


class AccountCard(QFrame):
    """一个账号一张卡。单击选中、双击切换、右下角「···」出菜单。"""

    clicked = Signal(object)
    activated = Signal(object)
    menu_requested = Signal(object, object)

    def __init__(self, acc: dict, variant: str, uid: str, is_current: bool, parent=None):
        super().__init__(parent)
        self.acc = acc
        self.variant = variant
        self.setObjectName("card")
        self.setProperty("current", "true" if is_current else "false")
        self.setProperty("selected", "false")
        self.setProperty("hover", "false")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedHeight(112)
        self.setMinimumWidth(262)
        self._build(uid, is_current)

    # ---- 构建 ----
    def _build(self, uid: str, is_current: bool) -> None:
        label = core.account_label(self.acc)
        exp_text, exp_state = core.fmt_expiry(self.acc)

        outer = QHBoxLayout(self)
        outer.setContentsMargins(15, 13, 12, 12)
        outer.setSpacing(12)

        avatar = QLabel((label.strip()[:1] or "?").upper())
        avatar.setObjectName("avatar")
        avatar.setProperty("variant", self.variant)
        # 按账号稳定取一个色号，避免一堆手机号头像全是同一个「1」
        tone = zlib.crc32((uid or label).encode("utf-8")) % 6
        avatar.setProperty("tone", str(tone))
        avatar.setFixedSize(42, 42)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        outer.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)

        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)

        # 第一行：昵称 + 状态角标
        top = QHBoxLayout()
        top.setSpacing(6)
        name = QLabel(_short(label, 14))
        name.setObjectName("cardName")
        name.setToolTip(label)
        top.addWidget(name)
        top.addStretch(1)
        if is_current:
            badge = QLabel("使用中")
            badge.setObjectName("badge")
            badge.setProperty("kind", "current")
            top.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        elif exp_state == "expired":
            badge = QLabel("已过期")
            badge.setObjectName("badge")
            badge.setProperty("kind", "expired")
            top.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(top)

        # 第二行：平台 + UID
        sub = QHBoxLayout()
        sub.setSpacing(7)
        vchip = QLabel(core.VARIANT_LABEL.get(self.variant, self.variant))
        vchip.setObjectName("vchip")
        vchip.setProperty("variant", self.variant)
        sub.addWidget(vchip)
        uid_label = QLabel(uid[:8] if uid else "无 UID")
        uid_label.setObjectName("cardUid")
        sub.addWidget(uid_label)
        sub.addStretch(1)
        col.addLayout(sub)

        col.addStretch(1)

        # 第三行：有效期 + 更多
        bottom = QHBoxLayout()
        bottom.setSpacing(6)
        exp_title = QLabel("有效期")
        exp_title.setObjectName("expLabel")
        exp_value = QLabel(exp_text)
        exp_value.setObjectName("expValue")
        exp_value.setProperty("state", exp_state)
        bottom.addWidget(exp_title)
        bottom.addWidget(exp_value)
        bottom.addStretch(1)
        more = QPushButton("···")
        more.setObjectName("more")
        more.setCursor(Qt.CursorShape.PointingHandCursor)
        more.setFixedSize(26, 24)
        more.setToolTip("更多操作")
        more.clicked.connect(self._emit_menu)
        bottom.addWidget(more, 0, Qt.AlignmentFlag.AlignVCenter)
        col.addLayout(bottom)

        outer.addLayout(col, 1)

    # ---- 状态 ----
    def _restyle(self) -> None:
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def set_selected(self, on: bool) -> None:
        self.setProperty("selected", "true" if on else "false")
        self._restyle()

    def enterEvent(self, event) -> None:
        self.setProperty("hover", "true")
        self._restyle()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.setProperty("hover", "false")
        self._restyle()
        super().leaveEvent(event)

    # ---- 交互 ----
    def _emit_menu(self) -> None:
        self.clicked.emit(self.acc)
        self.menu_requested.emit(
            self.acc, self.mapToGlobal(QPoint(self.width() - 4, self.height() - 4))
        )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.RightButton:
            self.clicked.emit(self.acc)
            self.menu_requested.emit(self.acc, event.globalPos())
            return
        self.clicked.emit(self.acc)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.activated.emit(self.acc)
            return
        super().mouseDoubleClickEvent(event)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("%s v%s" % (core.APP_NAME, core.APP_VERSION))
        self.resize(1020, 730)
        self.setMinimumSize(780, 580)
        self.accounts: list[dict] = []
        self.cards: list[AccountCard] = []
        self.selected: dict | None = None
        self.worker = None
        self.healer = None
        self._busy = False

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
        layout.addWidget(self._build_toolbar())
        layout.addWidget(self._build_cards_area(), 1)
        layout.addWidget(self._build_log())
        layout.addWidget(self._build_footer())

        self.status = self.statusBar()
        self.status.showMessage("就绪")

        self.reload()

    # ---------------- 界面搭建 ----------------
    def _build_header(self) -> QWidget:
        header = QFrame()
        header.setObjectName("header")
        header.setFixedHeight(78)
        h = QHBoxLayout(header)
        h.setContentsMargins(20, 12, 20, 12)
        h.setSpacing(12)

        mark = QLabel("W")
        mark.setObjectName("logoMark")
        mark.setFixedSize(44, 44)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(mark)

        left = QVBoxLayout()
        left.setSpacing(1)
        title = QLabel("WorkBuddy Switch")
        title.setObjectName("title")
        subtitle = QLabel("多账号一键切换 · 账号文件与自愈状态自动校验")
        subtitle.setObjectName("subtitle")
        self.subtitle = subtitle
        left.addWidget(title)
        left.addWidget(subtitle)
        h.addLayout(left)
        h.addStretch(1)

        self.chip_accounts = QLabel("账号 —")
        self.chip_current = QLabel("当前 —")
        self.chip_junction = QLabel("存储 —")
        self.chip_running = QLabel("进程 —")
        for chip in (self.chip_accounts, self.chip_current, self.chip_junction, self.chip_running):
            chip.setProperty("chip", "true")
            chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
            h.addWidget(chip)
        return header

    def _build_toolbar(self) -> QWidget:
        bar = QWidget()
        row = QHBoxLayout(bar)
        row.setContentsMargins(20, 14, 20, 4)
        row.setSpacing(8)

        title = QLabel("账号列表")
        title.setObjectName("sectionTitle")
        row.addWidget(title)
        self.count_badge = QLabel("0")
        self.count_badge.setObjectName("countBadge")
        row.addWidget(self.count_badge)
        row.addStretch(1)

        self.btn_capture = QPushButton("保存当前")
        self.btn_capture.setObjectName("ghost")
        self.btn_capture.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_capture.setToolTip(
            "把当前 WorkBuddy 登录的账号存进列表。\n新增账号：先在 WorkBuddy 里登录，再点这里")
        self.btn_capture.clicked.connect(self._do_capture)

        self.btn_heal = QPushButton("自愈修复")
        self.btn_heal.setObjectName("ghost")
        self.btn_heal.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_heal.setToolTip("校验存储联接、共享本地会话、同步会话列表")
        self.btn_heal.clicked.connect(self._do_heal)

        self.btn_refresh = QPushButton("刷新")
        self.btn_refresh.setObjectName("ghost")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.clicked.connect(self.reload)

        self.btn_open = QPushButton("数据目录")
        self.btn_open.setObjectName("ghost")
        self.btn_open.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_open.setToolTip("打开 ~/.wb-switch")
        self.btn_open.clicked.connect(lambda: core.open_folder(core.DATA_DIR))

        for btn in (self.btn_capture, self.btn_heal, self.btn_refresh, self.btn_open):
            row.addWidget(btn)
        return bar

    def _build_cards_area(self) -> QWidget:
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.viewport().setAutoFillBackground(False)

        holder = QWidget()
        holder.setObjectName("scrollHolder")
        v = QVBoxLayout(holder)
        v.setContentsMargins(20, 6, 20, 10)
        v.setSpacing(0)

        self.grid_host = QWidget()
        self.grid = QGridLayout(self.grid_host)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(12)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        v.addWidget(self.grid_host)

        self.empty = QLabel("还没有保存的账号\n\n先在 WorkBuddy 里登录一个账号，再点右上角「保存当前」")
        self.empty.setObjectName("empty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setMinimumHeight(200)
        self.empty.hide()
        v.addWidget(self.empty)

        v.addStretch(1)
        self.scroll.setWidget(holder)
        return self.scroll

    def _build_log(self) -> QWidget:
        panel = QFrame()
        panel.setObjectName("logPanel")
        panel.setFixedHeight(96)
        v = QVBoxLayout(panel)
        v.setContentsMargins(12, 8, 12, 8)
        v.setSpacing(4)

        head = QHBoxLayout()
        head.setSpacing(6)
        title = QLabel("运行日志")
        title.setObjectName("logTitle")
        head.addWidget(title)
        head.addStretch(1)
        btn_clear = QPushButton("清空")
        btn_clear.setObjectName("ghost")
        btn_clear.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_clear.setFixedHeight(20)
        btn_clear.setStyleSheet("font-size:11px; padding:0px 6px;")
        btn_clear.clicked.connect(lambda: self.log_view.clear())
        head.addWidget(btn_clear)
        v.addLayout(head)

        self.log_view = QTextEdit()
        self.log_view.setObjectName("log")
        self.log_view.setReadOnly(True)
        v.addWidget(self.log_view, 1)

        wrap = QWidget()
        w = QVBoxLayout(wrap)
        w.setContentsMargins(20, 2, 20, 10)
        w.setSpacing(0)
        w.addWidget(panel)
        self.log_wrap = wrap
        return wrap

    def _build_footer(self) -> QWidget:
        footer = QFrame()
        footer.setObjectName("footer")
        footer.setFixedHeight(70)
        h = QHBoxLayout(footer)
        h.setContentsMargins(20, 10, 20, 12)
        h.setSpacing(14)

        info = QVBoxLayout()
        info.setSpacing(2)
        self.sel_name = QLabel("未选择账号")
        self.sel_name.setObjectName("selName")
        self.sel_hint = QLabel("点一张卡片选中，双击卡片可直接切换")
        self.sel_hint.setObjectName("selHint")
        info.addWidget(self.sel_name)
        info.addWidget(self.sel_hint)
        h.addLayout(info)
        h.addStretch(1)

        self.btn_switch = QPushButton("切换并重启  →")
        self.btn_switch.setObjectName("primary")
        self.btn_switch.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_switch.setMinimumWidth(180)
        self.btn_switch.setFixedHeight(42)
        self.btn_switch.setEnabled(False)
        self.btn_switch.setToolTip("关闭 WorkBuddy → 写入目标账号 → 自动启动")
        self.btn_switch.clicked.connect(lambda: self._do_switch(restart=True))
        h.addWidget(self.btn_switch)
        return footer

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

        prev = self.selected
        self._clear_cards()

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
            is_current = bool(uid) and uid == (cur_cn if variant == "cn" else cur_ai)
            card = AccountCard(acc, variant, uid, is_current)
            card.clicked.connect(self._select)
            card.activated.connect(lambda a: self._do_switch(True, a))
            card.menu_requested.connect(self._show_card_menu)
            self.cards.append(card)

        self.count_badge.setText(str(len(self.cards)))
        self.grid_host.setVisible(bool(self.cards))
        self.empty.setVisible(not self.cards)
        self._relayout_cards()

        restore = None
        if prev:
            for card in self.cards:
                if (core.account_uid(card.acc) == core.account_uid(prev)
                        and card.variant == core.account_variant(prev)):
                    restore = card.acc
                    break
        self._select(restore)

        self._apply_status()
        if not self.accounts:
            self._append_log("未找到账号库：%s" % core.ACCOUNTS_JSON)
            self._append_log("请先在 WorkBuddy 里登录，再点「保存当前」。")
        self.status.showMessage("已加载 %d 个账号" % len(self.cards))

    def _clear_cards(self) -> None:
        while self.grid.count():
            item = self.grid.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self.cards = []
        self.selected = None

    def _relayout_cards(self) -> None:
        if not self.cards:
            return
        while self.grid.count():
            self.grid.takeAt(0)
        for c in range(self.grid.columnCount()):
            self.grid.setColumnStretch(c, 0)
        width = max(260, self.scroll.viewport().width() - 40)
        gap = self.grid.spacing()
        min_w = 268
        cols = max(1, min(len(self.cards), int((width + gap) // (min_w + gap))))
        for i, card in enumerate(self.cards):
            self.grid.addWidget(card, i // cols, i % cols)
        for c in range(cols):
            self.grid.setColumnStretch(c, 1)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_header()
        # 等布局落定后再算列数，否则拿到的是旧的 viewport 宽度
        QTimer.singleShot(0, self._relayout_cards)

    def _fit_header(self) -> None:
        """窄/矮窗口下收掉次要信息，避免顶栏被裁、卡片区被日志挤没。"""
        if not hasattr(self, "chip_current"):
            return
        w, h = self.width(), self.height()
        self.subtitle.setVisible(w >= 900)
        self.chip_accounts.setVisible(w >= 860)
        self.chip_running.setVisible(w >= 860)
        if hasattr(self, "_cur_full"):
            self.chip_current.setText(self._cur_compact if w < 900 else self._cur_full)
        if hasattr(self, "log_wrap"):
            self.log_wrap.setVisible(h >= 650)

    def _apply_status(self) -> None:
        state = core.status_summary()
        self.chip_accounts.setText("账号 %d" % state["accounts"])
        self._set_chip(self.chip_accounts, "ok" if state["accounts_ok"] else "err")

        cur_text = []
        short_text = []
        if state["cn_name"]:
            cur_text.append("国内 " + _short(state["cn_name"], 12))
            short_text.append("国内 " + _short(state["cn_name"], 6))
        if state["ai_name"]:
            cur_text.append("海外 " + _short(state["ai_name"], 12))
            short_text.append("海外 " + _short(state["ai_name"], 6))
        cur = " / ".join(cur_text)
        cur_short = " / ".join(short_text)
        self._cur_full = "当前 " + (cur if cur else "未登录")
        self._cur_compact = "当前 " + (cur_short if cur_short else "未登录")
        self.chip_current.setText(self._cur_full)
        self._set_chip(self.chip_current, "ok" if cur_text else "warn")

        self.chip_junction.setText("存储 " + ("已联通" if state["junction_ok"] else "需修复"))
        self._set_chip(self.chip_junction, "ok" if state["junction_ok"] else "warn")

        self.chip_running.setText("进程 " + ("运行中" if state["running"] else "未运行"))
        self._set_chip(self.chip_running, "")
        self._fit_header()

    def _set_chip(self, chip: QLabel, level: str) -> None:
        chip.setProperty("level", level)
        chip.style().unpolish(chip)
        chip.style().polish(chip)

    # ---------------- 选中 ----------------
    def _select(self, acc) -> None:
        self.selected = acc
        for card in self.cards:
            card.set_selected(acc is not None and card.acc is acc)
        if acc:
            variant = core.account_variant(acc)
            uid = core.account_uid(acc) or "-"
            self.sel_name.setText(core.account_label(acc))
            self.sel_hint.setText("%s · UID %s" % (
                core.VARIANT_LABEL.get(variant, variant), uid[:8]))
        else:
            self.sel_name.setText("未选择账号")
            self.sel_hint.setText("点一张卡片选中，双击卡片可直接切换")
        self.btn_switch.setEnabled(bool(acc) and not self._busy)

    # ---------------- 动作 ----------------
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

    def _show_card_menu(self, acc: dict, pos: QPoint) -> None:
        menu = QMenu(self)
        act_switch = menu.addAction("切换并重启")
        act_write = menu.addAction("仅写入（不重启）")
        menu.addSeparator()
        act_rename = menu.addAction("重命名…")
        act_delete = menu.addAction("从列表移除")
        chosen = menu.exec(pos)
        if chosen is act_switch:
            self._do_switch(True, acc)
        elif chosen is act_write:
            self._do_switch(False, acc)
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

    def _do_switch(self, restart: bool, acc: dict | None = None) -> None:
        acc = acc or self.selected
        if not acc:
            QMessageBox.information(self, "未选择", "请先选中一张账号卡片。")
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
        self._busy = busy
        for btn in (self.btn_capture, self.btn_heal, self.btn_refresh, self.btn_open):
            btn.setEnabled(not busy)
        self.btn_switch.setEnabled(not busy and self.selected is not None)
        for card in self.cards:
            card.setEnabled(not busy)

    def _append_log(self, text: str) -> None:
        self.log_view.append(text)
        bar = self.log_view.verticalScrollBar()
        bar.setValue(bar.maximum())


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    load_fonts()
    app.setApplicationName(core.APP_NAME)
    app.setApplicationVersion(core.APP_VERSION)
    app.setStyleSheet(QSS)
    win = MainWindow()
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
