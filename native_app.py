#!/usr/bin/env python3
"""NetDiag — Windows 11 Fluent 风格纯原生桌面版（PyQt5）。

完全使用 Qt 原生控件，不依赖任何浏览器内核（无 WebView2 / IE / MSHTML），
兼容旧版 Windows 10。界面采用 Win11 Fluent 设计语言：圆角无边框窗口、
自绘标题栏、左侧 NavigationView、卡片式内容区、Segoe UI 字体与系统强调色。
扫描逻辑复用 server.py，扫描在后台线程执行，通过信号回传结果，避免界面卡死。
"""

from __future__ import annotations

import csv
import json
import os
import sys
import threading
from pathlib import Path

from PyQt5.QtCore import (
    QThread, pyqtSignal, Qt, QEvent, QRect, QRectF, QPointF, QPoint, QSize, QTimer,
)
from PyQt5.QtGui import (
    QIcon, QFont, QColor, QPainter, QPen, QCursor, QPixmap,
)
from PyQt5.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFrame, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QLabel, QLineEdit, QSpinBox, QDoubleSpinBox, QCheckBox,
    QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, QPlainTextEdit,
    QFileDialog, QMessageBox, QFormLayout, QSizePolicy, QAbstractItemView,
    QGraphicsDropShadowEffect, QMenu, QLayout,
)

if getattr(sys, "frozen", False):
    BASE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
else:
    BASE_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(BASE_DIR))

# Linux/Xwayland 下无边框 + 透明背景会把圆角外区域渲染成黑色（黑框），
# 因此 Linux 平台改用普通不透明窗口 + 系统标题栏。
IS_LINUX = sys.platform.startswith("linux")

import server  # noqa: E402  复用扫描逻辑


def _load_version() -> str:
    """从包内 VERSION 文件读取版本号，缺省与发行版本保持一致。"""
    try:
        value = (BASE_DIR / "VERSION").read_text(encoding="utf-8").strip()
        if value:
            return value
    except OSError:
        pass
    return "1.0.1"


APP_VERSION = _load_version()


# ----------------------------- 后台线程 -----------------------------
class ScanWorker(QThread):
    """在后台执行扫描，避免阻塞界面。progress 信号用于实时回传单项结果。

    stoppable=True 时给任务注入 stop_event，任务内部轮询该事件即可中断。
    """

    finished_ok = pyqtSignal(object)
    failed = pyqtSignal(str)
    progress = pyqtSignal(object, int, int)  # (item, done, total)

    def __init__(self, func, kwargs, parent=None, want_progress=False,
                 want_stop=False):
        super().__init__(parent)
        self.func = func
        self.kwargs = kwargs
        self.want_progress = want_progress
        self.want_stop = want_stop
        self.stop_event = threading.Event()

    def run(self):
        try:
            if self.want_progress:
                self.kwargs["progress"] = lambda item, done, total: self.progress.emit(
                    item, done, total)
            if self.want_stop:
                self.kwargs["stop_event"] = self.stop_event
            result = self.func(**self.kwargs)
            self.finished_ok.emit(result)
        except Exception as exc:  # noqa: BLE001
            self.failed.emit(str(exc))

    def request_stop(self):
        self.stop_event.set()


# ----------------------------- 左侧导航按钮 -----------------------------
class NavButton(QPushButton):
    """Win11 NavigationView 风格的导航项：矢量图标 + 文字 + 选中态。"""

    def __init__(self, text: str, icon_type: str, parent=None):
        super().__init__(text, parent)
        self.icon_type = icon_type
        self.setCheckable(True)
        self.setFixedHeight(40)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect()
        checked = self.isChecked()

        body = QRectF(2, 2, rect.width() - 4, rect.height() - 4)
        if checked:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#E8F0FE"))
            painter.drawRoundedRect(body, 5, 5)
            # 左侧选中指示条（圆角胶囊）
            painter.setBrush(QColor("#0067C0"))
            painter.drawRoundedRect(QRectF(2, 9, 3, rect.height() - 18), 1.5, 1.5)
        elif self.underMouse():
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor("#F0F0F0"))
            painter.drawRoundedRect(body, 5, 5)

        color = QColor("#0067C0") if checked else QColor("#3B3B3B")
        icon_box = QRectF(20, (rect.height() - 17) / 2, 17, 17)
        self._draw_icon(painter, icon_box, color)

        font = QFont("Segoe UI", 10)
        if checked:
            font.setBold(True)
        painter.setFont(font)
        painter.setPen(color)
        painter.drawText(rect.adjusted(52, 0, -8, 0), Qt.AlignVCenter, self.text())

    def _draw_icon(self, p: QPainter, box: QRectF, color: QColor):
        p.save()
        p.translate(box.x(), box.y())
        pen = QPen(color)
        pen.setWidthF(1.5)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)

        if self.icon_type == "scan":  # 雷达扫描
            p.drawEllipse(QRectF(2, 2, 14, 14))
            p.drawEllipse(QRectF(5.5, 5.5, 7, 7))
            p.drawLine(QPointF(9, 9), QPointF(15.5, 3.5))
            p.setPen(Qt.NoPen)
            p.setBrush(color)
            p.drawEllipse(QRectF(7.5, 7.5, 3, 3))
        elif self.icon_type == "ports":  # 端口矩阵
            for row in range(3):
                for col in range(3):
                    x, y = 3 + col * 5.5, 3 + row * 5.5
                    p.setBrush(color if (row + col) % 2 == 0 else QColor("#FFFFFF"))
                    p.drawEllipse(QRectF(x, y, 3.6, 3.6))
        elif self.icon_type == "route":  # 路由节点
            pts = [QPointF(3, 14), QPointF(9, 4), QPointF(15, 12)]
            p.drawLine(pts[0], pts[1])
            p.drawLine(pts[1], pts[2])
            p.setBrush(color)
            for pt in pts:
                p.drawEllipse(QRectF(pt.x() - 2.8, pt.y() - 2.8, 5.6, 5.6))
        elif self.icon_type == "bigping":  # 大包：数据包方块 + 加号
            p.drawRect(QRectF(1.5, 4, 11, 10))
            p.drawLine(QPointF(4.5, 7.5), QPointF(9.5, 7.5))
            p.drawLine(QPointF(4.5, 10.5), QPointF(8, 10.5))
            p.drawLine(QPointF(14, 8), QPointF(14, 14))
            p.drawLine(QPointF(11, 11), QPointF(17, 11))
        elif self.icon_type == "longping":  # 长 ping：波形折线
            pts = [QPointF(1.5, 10), QPointF(5, 6), QPointF(8.5, 12),
                   QPointF(12, 5), QPointF(16.5, 11)]
            for i in range(len(pts) - 1):
                p.drawLine(pts[i], pts[i + 1])
            p.setBrush(color)
            p.drawEllipse(QRectF(pts[-1].x() - 1.6, pts[-1].y() - 1.6, 3.2, 3.2))
        p.restore()


def show_about(parent=None):
    """显示版本与功能说明。"""
    QMessageBox.information(
        parent,
        "关于 NetDiag",
        f"NetDiag 网络诊断工具\n版本：v{APP_VERSION}\n\n"
        "功能：IP 存活扫描、TCP 端口扫描、路由追踪、大包 Ping 检测、长 Ping 存活检测。\n"
        "请仅在授权网络内使用。",
    )


class _VersionLabel(QLabel):
    """可点击的版本标签。"""

    def mousePressEvent(self, event):
        show_about(self.window())


# ----------------------------- 自绘标题栏 -----------------------------
class TitleBar(QFrame):
    """Win11 风格标题栏：左侧图标+标题，右侧最小化/最大化/关闭，支持拖动与双击最大化。"""

    def __init__(self, window: "MainWindow"):
        super().__init__()
        self.window_ref = window
        self.setObjectName("titlebar")
        self.setFixedHeight(46)
        self._drag_pos = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 0, 0, 0)
        layout.setSpacing(6)

        icon_label = QLabel()
        icon_path = BASE_DIR / "app.ico"
        if icon_path.exists():
            icon_label.setPixmap(QIcon(str(icon_path)).pixmap(18, 18))
        icon_label.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(icon_label)

        title = QLabel("NetDiag 网络诊断工具")
        title.setObjectName("apptitle")
        title.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        layout.addWidget(title)

        ver = _VersionLabel(f"v{APP_VERSION}")
        ver.setObjectName("appversion")
        ver.setToolTip("点击查看详情")
        ver.setCursor(QCursor(Qt.PointingHandCursor))
        layout.addWidget(ver)
        layout.addStretch()

        self.min_btn = QPushButton("−")
        self.min_btn.setObjectName("win_min")
        self.min_btn.setFixedSize(46, 46)
        self.min_btn.setToolTip("最小化")
        self.min_btn.clicked.connect(window.showMinimized)

        self.max_btn = QPushButton("□")
        self.max_btn.setObjectName("win_max")
        self.max_btn.setFixedSize(46, 46)
        self.max_btn.setToolTip("最大化")
        self.max_btn.clicked.connect(window.toggle_maximize)

        self.close_btn = QPushButton("✕")
        self.close_btn.setObjectName("win_close")
        self.close_btn.setFixedSize(46, 46)
        self.close_btn.setToolTip("关闭")
        self.close_btn.clicked.connect(window.close)

        layout.addWidget(self.min_btn)
        layout.addWidget(self.max_btn)
        layout.addWidget(self.close_btn)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self.window_ref.isMaximized():
            self._drag_pos = event.globalPos() - self.window_ref.frameGeometry().topLeft()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._drag_pos is not None and event.buttons() & Qt.LeftButton:
            self.window_ref.move(event.globalPos() - self._drag_pos)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self._drag_pos = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        self.window_ref.toggle_maximize()
        super().mouseDoubleClickEvent(event)


# ----------------------------- 中文右键菜单 -----------------------------
def install_chinese_context_menu(widget):
    """给输入控件安装中文右键菜单（撤销/重做/剪切/复制/粘贴/删除/全选）。

    Qt 自带翻译只有繁体 zh_TW，无简体；自定义菜单不依赖翻译文件，
    打包更干净，且各控件行为统一。
    """
    widget.setContextMenuPolicy(Qt.CustomContextMenu)

    def show_menu(pos):
        # QSpinBox / QDoubleSpinBox 的实际文本编辑在内部 lineEdit 上
        editor = widget.lineEdit() if isinstance(widget, (QSpinBox, QDoubleSpinBox)) else widget
        menu = QMenu(widget)
        has_sel = editor.hasSelectedText()
        clipboard = QApplication.clipboard()

        def add(label, enabled, slot):
            action = menu.addAction(label)
            action.setEnabled(bool(enabled))
            action.triggered.connect(slot)
            return action

        add("撤销", editor.isUndoAvailable(), editor.undo)
        add("重做", editor.isRedoAvailable(), editor.redo)
        menu.addSeparator()
        add("剪切", has_sel, editor.cut)
        add("复制", has_sel, editor.copy)
        add("粘贴", clipboard.text(), editor.paste)
        add("删除", has_sel, lambda: editor.insert(""))
        menu.addSeparator()
        add("全选", True, editor.selectAll)

        menu.exec_(widget.mapToGlobal(pos))

    widget.customContextMenuRequested.connect(show_menu)


def install_chinese_menus(window):
    """为窗口内所有文本输入控件批量安装中文右键菜单。"""
    from PyQt5.QtWidgets import QAbstractSpinBox
    types = (QLineEdit, QPlainTextEdit, QSpinBox, QDoubleSpinBox)
    for widget in window.findChildren(QWidget):
        # 跳过 QSpinBox 内部的 QLineEdit，避免与外层控件重复安装
        if isinstance(widget, QLineEdit) and isinstance(widget.parent(), QAbstractSpinBox):
            continue
        if isinstance(widget, types):
            install_chinese_context_menu(widget)


# ----------------------------- 小工具 -----------------------------
class FlowLayout(QLayout):
    """自动换行的流式布局：宽度不够时把子项折到下一行，避免被压缩变形。"""

    def __init__(self, parent=None, hspacing: int = 8, vspacing: int = 6):
        super().__init__(parent)
        self._items: list = []
        self._hspace = hspacing
        self._vspace = vspacing
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item):
        self._items.append(item)

    def count(self):
        return len(self._items)

    def itemAt(self, index):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self):
        return Qt.Orientations(Qt.Orientation(0))

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, width):
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect):
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self):
        return self.minimumSize()

    def minimumSize(self):
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(),
                            margins.top() + margins.bottom())

    def _do_layout(self, rect, test_only):
        margins = self.contentsMargins()
        area = rect.adjusted(margins.left(), margins.top(), -margins.right(), -margins.bottom())
        x, y, line_height = area.x(), area.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            next_x = x + hint.width() + self._hspace
            if next_x - self._hspace > area.right() and line_height > 0:
                x = area.x()
                y = y + line_height + self._vspace
                next_x = x + hint.width() + self._hspace
                line_height = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x = next_x
            line_height = max(line_height, hint.height())
        return y + line_height - rect.y() + margins.bottom()


class MetricBar(QWidget):
    """结果摘要指标条：一排小胶囊显示「标签 + 数值」，宽度不足时自动换行。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._layout = FlowLayout(self)
        policy = QSizePolicy(QSizePolicy.Preferred, QSizePolicy.Minimum)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.set_metrics([])

    def set_metrics(self, items: list, placeholder: str = "尚未检测"):
        # 清空旧胶囊
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                # 先脱离父控件再延迟销毁，避免重建期间旧胶囊残影
                widget.setParent(None)
                widget.deleteLater()

        if not items:
            empty = QLabel(placeholder)
            empty.setProperty("class", "hint")
            self._layout.addWidget(empty)
            return

        for label, value, *rest in items:
            state = rest[0] if rest else None
            chip = QFrame()
            chip.setObjectName("chip")
            chip_layout = QHBoxLayout(chip)
            chip_layout.setContentsMargins(10, 3, 10, 3)
            chip_layout.setSpacing(6)
            name = QLabel(label); name.setObjectName("chiplabel")
            val = QLabel(str(value)); val.setObjectName("chipvalue")
            if state:
                val.setProperty("state", state)
            chip_layout.addWidget(name)
            chip_layout.addWidget(val)
            self._layout.addWidget(chip)
        self.updateGeometry()


def make_table(headers: list[str]) -> QTableWidget:
    table = QTableWidget(0, len(headers))
    table.setHorizontalHeaderLabels(headers)
    table.setEditTriggers(QAbstractItemView.NoEditTriggers)
    table.setSelectionBehavior(QAbstractItemView.SelectRows)
    table.setAlternatingRowColors(True)
    table.setSortingEnabled(True)
    table.horizontalHeader().setSectionResizeMode(QHeaderView.Interactive)
    table.horizontalHeader().setStretchLastSection(True)
    table.horizontalHeader().setMinimumSectionSize(80)
    table.verticalHeader().setVisible(False)
    table.verticalHeader().setDefaultSectionSize(32)
    # 清除默认排序指示，避免表头左上角出现多余箭头
    table.horizontalHeader().setSortIndicator(-1, Qt.AscendingOrder)
    return table


def _even_columns(table: QTableWidget):
    """第一列按内容自适应，其余均分剩余宽度（用于列少的检测结果表）。"""
    header = table.horizontalHeader()
    header.setStretchLastSection(False)
    header.setSectionResizeMode(0, QHeaderView.ResizeToContents)
    for col in range(1, table.columnCount()):
        header.setSectionResizeMode(col, QHeaderView.Stretch)


def set_row(table: QTableWidget, row: int, values: list):
    for col, value in enumerate(values):
        item = QTableWidgetItem("" if value is None else str(value))
        item.setTextAlignment(Qt.AlignVCenter | Qt.AlignLeft)
        table.setItem(row, col, item)


def export_csv(table: QTableWidget, parent):
    path, _ = QFileDialog.getSaveFileName(parent, "保存 CSV", "result.csv", "CSV 文件 (*.csv)")
    if not path:
        return
    try:
        with open(path, "w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            headers = [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())]
            writer.writerow(headers)
            for row in range(table.rowCount()):
                writer.writerow([
                    table.item(row, col).text() if table.item(row, col) else ""
                    for col in range(table.columnCount())
                ])
        QMessageBox.information(parent, "完成", "已导出到：\n" + path)
    except OSError as exc:
        QMessageBox.warning(parent, "导出失败", str(exc))


def copy_table(table: QTableWidget, parent):
    lines = []
    headers = [table.horizontalHeaderItem(i).text() for i in range(table.columnCount())]
    lines.append("\t".join(headers))
    for row in range(table.rowCount()):
        lines.append("\t".join(
            table.item(row, col).text() if table.item(row, col) else ""
            for col in range(table.columnCount())
        ))
    QApplication.clipboard().setText("\n".join(lines))
    QMessageBox.information(parent, "完成", "结果已复制到剪贴板。")


# ----------------------------- 主窗口 -----------------------------
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"NetDiag 网络诊断工具 v{APP_VERSION}")
        self.setMinimumSize(1024, 700)
        self.resize(1200, 840)
        if IS_LINUX:
            # 保留自绘标题栏但使用不透明窗口，避免 Xwayland 下透明区域渲染为黑框
            self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowSystemMenuHint)
            self.setAttribute(Qt.WA_TranslucentBackground, False)
        else:
            self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowSystemMenuHint)
            self.setAttribute(Qt.WA_TranslucentBackground, True)
        icon_path = BASE_DIR / "app.ico"
        if icon_path.exists():
            self.setWindowIcon(QIcon(str(icon_path)))
        self.workers: list[ScanWorker] = []
        self.active_workers: dict[str, ScanWorker] = {}
        self._build_ui()
        self._apply_style()

    # ---------- 样式 ----------
    def _apply_style(self):
        check = (BASE_DIR / "check.png").as_posix().replace("\\", "/")
        style = """
            QWidget { font-family: 'Segoe UI', 'Microsoft YaHei', sans-serif; font-size: 10pt; color: #1B1B1B; }
            QWidget#central { background: #FFFFFF; }
            QFrame#container { background: #F3F3F3; border: 1px solid #DFDFDF; border-radius: 10px; }
            QFrame#container[maximized="true"] { border: none; border-radius: 0px; }

            QFrame#titlebar { background: #FFFFFF; border-bottom: 1px solid #E8E8E8;
                              border-top-left-radius: 10px; border-top-right-radius: 10px; }
            QFrame#container[maximized="true"] QFrame#titlebar { border-radius: 0px; }
            QLabel#apptitle { font-size: 11pt; font-weight: 600; color: #1B1B1B; }
            QLabel#appversion { font-size: 8.5pt; color: #8A8A8A; padding: 0 4px; }
            QLabel#appversion:hover { color: #0078D4; }
            QPushButton#win_min, QPushButton#win_max, QPushButton#win_close {
                background: transparent; border: none; font-family: 'Segoe UI';
                font-size: 17px; color: #1B1B1B; }
            QPushButton#win_min:hover, QPushButton#win_max:hover { background: #EDEDED; }
            QPushButton#win_close:hover { background: #C42B1C; color: #FFFFFF; }

            QFrame#infobar { background: #EFF6FC; border: 1px solid #CCE4F7; border-radius: 6px; }
            QLabel#infotext { color: #0F5C9C; font-size: 9pt; }

            QFrame#nav { background: #FAFAFA; border-right: 1px solid #E8E8E8; }
            QLabel#navlabel { color: #8A8A8A; font-size: 9pt; font-weight: 600; padding-left: 20px; }
            QLabel#navgroup { color: #9A9A9A; font-size: 8.5pt; font-weight: 600;
                              padding: 8px 0 2px 22px; letter-spacing: 1px; }
            QStackedWidget { background: #F3F3F3; }
            QWidget#page { background: #F3F3F3; }
            QFrame#card { background: #FFFFFF; border: 1px solid #E8E8E8; border-radius: 8px; }
            QLabel#cardtitle { font-size: 11pt; font-weight: 600; color: #1B1B1B; }
            QLabel[class="hint"] { color: #8A8A8A; font-size: 9pt; }

            QFrame#chip { background: #F7F7F7; border: 1px solid #EDEDED; border-radius: 11px; }
            QLabel#chiplabel { color: #8A8A8A; font-size: 9pt; }
            QLabel#chipvalue { color: #1B1B1B; font-size: 9pt; font-weight: 600; }
            QLabel#chipvalue[state="accent"] { color: #0067C0; }
            QLabel#chipvalue[state="danger"] { color: #C42B1C; }

            QLineEdit, QSpinBox, QDoubleSpinBox {
                background: #FFFFFF; border: 1px solid #D6D6D6; border-radius: 4px;
                padding: 5px 9px; min-height: 20px; selection-background-color: #0067C0; }
            QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid #0067C0; }
            QSpinBox::up-button, QSpinBox::down-button,
            QDoubleSpinBox::up-button, QDoubleSpinBox::down-button {
                width: 16px; border: none; background: transparent; }

            QPushButton#primary {
                background: #0067C0; color: #FFFFFF; border: 1px solid #0067C0;
                border-radius: 4px; padding: 8px 22px; font-weight: 600; }
            QPushButton#primary:hover { background: #005A9E; border-color: #005A9E; }
            QPushButton#primary:pressed { background: #004578; }
            QPushButton#primary:disabled { background: #E8E8E8; color: #A0A0A0; border-color: #E8E8E8; }
            QPushButton#secondary {
                background: #FFFFFF; color: #1B1B1B; border: 1px solid #D6D6D6;
                border-radius: 4px; padding: 6px 14px; }
            QPushButton#secondary:hover { background: #F5F5F5; }
            QPushButton#secondary:pressed { background: #EDEDED; }
            QPushButton#secondary:disabled { background: #FAFAFA; color: #B0B0B0; border-color: #EAEAEA; }

            QCheckBox { spacing: 8px; }
            QCheckBox::indicator {
                width: 18px; height: 18px; border: 1px solid #8A8A8A;
                border-radius: 3px; background: #FFFFFF; }
            QCheckBox::indicator:hover { border-color: #0067C0; }
            QCheckBox::indicator:checked {
                background: #0067C0; border: 1px solid #0067C0;
                image: url('__CHECK_ICON__'); }

            QTableWidget {
                background: #FFFFFF; border: 1px solid #E8E8E8; border-radius: 6px;
                gridline-color: #F0F0F0; selection-background-color: #E8F0FE;
                selection-color: #1B1B1B; alternate-background-color: #FAFAFA; }
            QHeaderView::section {
                background: #F7F7F7; color: #616161; font-weight: 600;
                border: none; border-bottom: 1px solid #E8E8E8; padding: 8px 10px; }
            QPlainTextEdit {
                background: #FAFAFA; border: 1px solid #E8E8E8; border-radius: 6px;
                font-family: Consolas, 'Courier New', monospace; font-size: 9pt; padding: 8px; }
            QScrollBar:vertical { background: transparent; width: 12px; margin: 0; }
            QScrollBar::handle:vertical { background: #CDCDCD; border-radius: 6px; min-height: 30px; }
            QScrollBar::handle:vertical:hover { background: #A6A6A6; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
        """.replace("__CHECK_ICON__", check)
        self.setStyleSheet(style)

    # ---------- 布局 ----------
    def _build_ui(self):
        central = QWidget()
        central.setObjectName("central")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        # Linux 下不留透明边距，避免 Xwayland 把边距渲染成黑框
        root.setContentsMargins(0, 0, 0, 0) if IS_LINUX else root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(0)

        self.container = QFrame()
        self.container.setObjectName("container")
        root.addWidget(self.container)

        if not IS_LINUX:
            # 阴影依赖透明边距，Linux 下会导致黑框，故禁用
            shadow = QGraphicsDropShadowEffect(self)
            shadow.setBlurRadius(22)
            shadow.setColor(QColor(0, 0, 0, 45))
            shadow.setOffset(0, 3)
            self.container.setGraphicsEffect(shadow)

        cl = QVBoxLayout(self.container)
        cl.setContentsMargins(0, 0, 0, 0)
        cl.setSpacing(0)

        # 标题栏
        self.titlebar = TitleBar(self)
        cl.addWidget(self.titlebar)

        # 信息条
        info = QFrame()
        info.setObjectName("infobar")
        info_layout = QHBoxLayout(info)
        info_layout.setContentsMargins(14, 8, 14, 8)
        info_text = QLabel("ⓘ  请仅对你有权测试的网络或主机使用本工具。扫描结果仅供参考，不会对目标进行任何修改。")
        info_text.setObjectName("infotext")
        info_text.setWordWrap(True)
        info_layout.addWidget(info_text)
        info.setStyleSheet("QFrame#infobar { margin: 10px 14px 0 14px; }")
        cl.addWidget(info)

        # 主体：左侧导航 + 右侧内容
        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 10, 0, 0)
        body_layout.setSpacing(0)

        nav = QFrame()
        nav.setObjectName("nav")
        nav.setFixedWidth(210)
        nav_layout = QVBoxLayout(nav)
        nav_layout.setContentsMargins(6, 8, 6, 12)
        nav_layout.setSpacing(2)

        self.nav_buttons = []

        def add_group(title):
            label = QLabel(title)
            label.setObjectName("navgroup")
            nav_layout.addWidget(label)

        def add_nav(text, icon, index):
            btn = NavButton(text, icon)
            btn.clicked.connect(lambda checked, i=index: self.switch_page(i))
            nav_layout.addWidget(btn)
            self.nav_buttons.append(btn)

        add_group("扫描")
        add_nav("IP 存活扫描", "scan", 0)
        add_nav("端口扫描", "ports", 1)
        add_nav("路由追踪", "route", 2)
        add_group("连通性检测")
        add_nav("大包 Ping 检测", "bigping", 3)
        add_nav("长 Ping 存活检测", "longping", 4)
        nav_layout.addStretch()
        body_layout.addWidget(nav)

        self.content = QStackedWidget()
        self.content.addWidget(self._build_ip_page())
        self.content.addWidget(self._build_ports_page())
        self.content.addWidget(self._build_trace_page())
        self.content.addWidget(self._build_bigping_page())
        self.content.addWidget(self._build_longping_page())
        body_layout.addWidget(self.content, 1)

        cl.addWidget(body, 1)
        self.nav_buttons[0].setChecked(True)

        # 所有输入控件统一安装中文右键菜单
        install_chinese_menus(self)

    def switch_page(self, index: int):
        self.content.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)

    # ---------- 窗口控制 ----------
    def toggle_maximize(self):
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._update_max_state()

    def _update_max_state(self):
        maximized = self.isMaximized()
        self.container.setProperty("maximized", "true" if maximized else "false")
        self.style().polish(self.container)
        self.titlebar.max_btn.setText("❐" if maximized else "□")
        self.titlebar.max_btn.setToolTip("还原" if maximized else "最大化")

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.WindowStateChange:
            QTimer.singleShot(0, self._update_max_state)

    def closeEvent(self, event):
        """关闭窗口前中止仍在运行的检测线程，避免长时间检测时无法退出。"""
        running = [w for w in self.workers if w.isRunning()]
        for worker in running:
            worker.request_stop()
        for worker in running:
            if not worker.wait(3000):
                worker.terminate()
                worker.wait(500)
        super().closeEvent(event)

    # ---------- IP 扫描页 ----------
    def _build_ip_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        form = QFrame(); form.setObjectName("card")
        fv = QVBoxLayout(form); fv.setContentsMargins(18, 12, 18, 12); fv.setSpacing(6)
        t = QLabel("扫描参数"); t.setObjectName("cardtitle"); fv.addWidget(t)
        fl = QFormLayout(); fl.setSpacing(8); fl.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.ip_target = QLineEdit("127.0.0.1")
        self.ip_target.setPlaceholderText("例如：192.168.1.0/24 或 192.168.1.1-50 或 8.8.8.8,1.1.1.1")
        self.ip_timeout = QDoubleSpinBox(); self.ip_timeout.setRange(0.2, 10.0); self.ip_timeout.setSingleStep(0.1); self.ip_timeout.setValue(1.0)
        self.ip_workers = QSpinBox(); self.ip_workers.setRange(1, 256); self.ip_workers.setValue(64)
        self.ip_fingerprint = QCheckBox("识别设备类型与系统版本（额外探测少量关键端口）")
        self.ip_fingerprint.setChecked(True)
        fl.addRow("目标地址：", self.ip_target)
        fl.addRow("单次超时（秒）：", self.ip_timeout)
        fl.addRow("并发数：", self.ip_workers)
        fl.addRow("", self.ip_fingerprint)
        fv.addLayout(fl)
        layout.addWidget(form)

        self.ip_progress = QLabel(""); self.ip_progress.setProperty("class", "hint")
        btn_row = QHBoxLayout()
        self.ip_run = QPushButton("开始扫描"); self.ip_run.setObjectName("primary")
        self.ip_run.clicked.connect(self.run_ip)
        btn_row.addWidget(self.ip_run)
        btn_row.addWidget(self.ip_progress)
        btn_row.addStretch()
        hint = QLabel("最多扫描 4096 个地址"); hint.setProperty("class", "hint")
        btn_row.addWidget(hint)
        layout.addLayout(btn_row)

        result = QFrame(); result.setObjectName("card")
        rv = QVBoxLayout(result); rv.setContentsMargins(14, 14, 14, 14); rv.setSpacing(10)
        rt = QLabel("扫描结果"); rt.setObjectName("cardtitle"); rv.addWidget(rt)
        self.ip_table = make_table(["IP 地址", "状态", "设备类型", "操作系统", "系统/服务版本", "置信度", "延迟(ms)", "依据"])
        rv.addWidget(self.ip_table, 1)
        tools = QHBoxLayout()
        b1 = QPushButton("导出 CSV"); b1.setObjectName("secondary"); b1.clicked.connect(lambda: export_csv(self.ip_table, self))
        b2 = QPushButton("复制结果"); b2.setObjectName("secondary"); b2.clicked.connect(lambda: copy_table(self.ip_table, self))
        tools.addWidget(b1); tools.addWidget(b2); tools.addStretch()
        rv.addLayout(tools)
        layout.addWidget(result, 1)
        return page

    # ---------- 端口扫描页 ----------
    def _build_ports_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        form = QFrame(); form.setObjectName("card")
        fv = QVBoxLayout(form); fv.setContentsMargins(18, 12, 18, 12); fv.setSpacing(6)
        t = QLabel("扫描参数"); t.setObjectName("cardtitle"); fv.addWidget(t)
        fl = QFormLayout(); fl.setSpacing(8); fl.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.port_target = QLineEdit("127.0.0.1")
        self.port_target.setPlaceholderText("例如：192.168.1.1、192.168.1.0/24、192.168.1.1-50、10.0.0.1,10.0.0.2")
        self.port_list = QLineEdit("common")
        self.port_list.setPlaceholderText("例如：0-65535、common、80,443、1-1024、80,443,8000-8080")
        self.port_timeout = QDoubleSpinBox(); self.port_timeout.setRange(0.05, 10.0); self.port_timeout.setSingleStep(0.05); self.port_timeout.setValue(0.3)
        self.port_workers = QSpinBox(); self.port_workers.setRange(32, 4096); self.port_workers.setSingleStep(32); self.port_workers.setValue(1024)
        self.port_banner = QCheckBox("尝试抓取服务横幅（会略微降低扫描速度）")
        fl.addRow("目标主机：", self.port_target)
        fl.addRow("端口范围：", self.port_list)
        fl.addRow("连接超时（秒）：", self.port_timeout)
        fl.addRow("并发连接数：", self.port_workers)
        fl.addRow("", self.port_banner)
        note = QLabel(
            "<b>端口写法示例</b><br>"
            "<span style='color:#0067C0;'>common</span> 常用端口（约 70 个） &nbsp;·&nbsp; "
            "<span style='color:#0067C0;'>0-65535</span> 全部端口<br>"
            "<span style='color:#0067C0;'>80,443</span> 多个端口 &nbsp;·&nbsp; "
            "<span style='color:#0067C0;'>8000-8080</span> 连续范围 &nbsp;·&nbsp; "
            "<span style='color:#0067C0;'>22,80,8000-8080</span> 混合写法<br>"
            "<span style='color:#8A8A8A;'>支持 1-65535，单个目标最多扫描全部 65535 个端口；总任务数上限 20 万。</span>"
        )
        note.setProperty("class", "hint"); note.setWordWrap(True); note.setTextFormat(Qt.RichText)
        fl.addRow("", note)
        fv.addLayout(fl)
        layout.addWidget(form)

        btn_row = QHBoxLayout()
        self.port_run = QPushButton("开始扫描"); self.port_run.setObjectName("primary")
        self.port_run.clicked.connect(self.run_ports)
        btn_row.addWidget(self.port_run)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        result = QFrame(); result.setObjectName("card")
        rv = QVBoxLayout(result); rv.setContentsMargins(14, 14, 14, 14); rv.setSpacing(10)
        rt = QLabel("扫描结果"); rt.setObjectName("cardtitle"); rv.addWidget(rt)
        self.port_table = make_table(["目标", "解析地址", "端口", "服务", "横幅"])
        rv.addWidget(self.port_table, 1)
        tools = QHBoxLayout()
        b1 = QPushButton("导出 CSV"); b1.setObjectName("secondary"); b1.clicked.connect(lambda: export_csv(self.port_table, self))
        b2 = QPushButton("复制结果"); b2.setObjectName("secondary"); b2.clicked.connect(lambda: copy_table(self.port_table, self))
        tools.addWidget(b1); tools.addWidget(b2); tools.addStretch()
        rv.addLayout(tools)
        layout.addWidget(result, 1)
        return page

    # ---------- 路由追踪页 ----------
    def _build_trace_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(12)

        form = QFrame(); form.setObjectName("card")
        fv = QVBoxLayout(form); fv.setContentsMargins(18, 12, 18, 12); fv.setSpacing(6)
        t = QLabel("追踪参数"); t.setObjectName("cardtitle"); fv.addWidget(t)
        fl = QFormLayout(); fl.setSpacing(8); fl.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.trace_target = QLineEdit("8.8.8.8")
        self.trace_target.setPlaceholderText("例如：8.8.8.8 或 example.com")
        self.trace_hops = QSpinBox(); self.trace_hops.setRange(1, 64); self.trace_hops.setValue(30)
        self.trace_timeout = QDoubleSpinBox(); self.trace_timeout.setRange(0.2, 10.0); self.trace_timeout.setSingleStep(0.5); self.trace_timeout.setValue(1.0)
        fl.addRow("目标主机：", self.trace_target)
        fl.addRow("最大跳数：", self.trace_hops)
        fl.addRow("每跳超时（秒）：", self.trace_timeout)
        fv.addLayout(fl)
        layout.addWidget(form)

        btn_row = QHBoxLayout()
        self.trace_run = QPushButton("开始追踪"); self.trace_run.setObjectName("primary")
        self.trace_run.clicked.connect(self.run_trace)
        btn_row.addWidget(self.trace_run)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        result = QFrame(); result.setObjectName("card")
        rv = QVBoxLayout(result); rv.setContentsMargins(14, 14, 14, 14); rv.setSpacing(10)
        rt = QLabel("追踪结果"); rt.setObjectName("cardtitle"); rv.addWidget(rt)
        self.trace_table = make_table(["跳数", "地址", "往返时间", "状态"])
        rv.addWidget(self.trace_table, 1)
        raw_label = QLabel("原始输出："); raw_label.setProperty("class", "hint"); rv.addWidget(raw_label)
        self.trace_raw = QPlainTextEdit()
        self.trace_raw.setReadOnly(True)
        self.trace_raw.setPlaceholderText("原始输出将显示在这里")
        rv.addWidget(self.trace_raw)
        tools = QHBoxLayout()
        b1 = QPushButton("导出文本"); b1.setObjectName("secondary"); b1.clicked.connect(self.export_trace)
        b2 = QPushButton("复制结果"); b2.setObjectName("secondary"); b2.clicked.connect(lambda: copy_table(self.trace_table, self))
        tools.addWidget(b1); tools.addWidget(b2); tools.addStretch()
        rv.addLayout(tools)
        layout.addWidget(result, 1)
        return page

    # ---------- 大包 Ping 检测页 ----------
    def _build_bigping_page(self) -> QWidget:
        page = QWidget(); page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16); layout.setSpacing(12)

        form = QFrame(); form.setObjectName("card")
        fv = QVBoxLayout(form); fv.setContentsMargins(18, 12, 18, 12); fv.setSpacing(6)
        t = QLabel("大包检测参数"); t.setObjectName("cardtitle"); fv.addWidget(t)
        fl = QFormLayout(); fl.setSpacing(8); fl.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.big_target = QLineEdit("127.0.0.1")
        self.big_target.setPlaceholderText("例如：8.8.8.8 或 example.com")
        self.big_size = QSpinBox(); self.big_size.setRange(1, 65500); self.big_size.setSingleStep(100); self.big_size.setValue(1472)
        self.big_count = QSpinBox(); self.big_count.setRange(1, 1000); self.big_count.setValue(4)
        self.big_timeout = QDoubleSpinBox(); self.big_timeout.setRange(0.2, 10.0); self.big_timeout.setSingleStep(0.5); self.big_timeout.setValue(2.0)
        fl.addRow("目标主机：", self.big_target)
        inline = QHBoxLayout(); inline.setSpacing(8)
        for label_text, field in (("包大小", self.big_size), ("发送次数", self.big_count),
                                  ("超时(秒)", self.big_timeout)):
            field.setFixedWidth(96)
            inline.addWidget(QLabel(label_text))
            inline.addWidget(field)
            inline.addSpacing(12)
        inline.addStretch()
        fl.addRow("", inline)
        note = QLabel(
            "发送指定大小的 ICMP 数据包，检测大包能否正常往返，用于排查 MTU 与链路质量问题。<br>"
            "<span style='color:#8A8A8A;'>参考：1472 字节 = 以太网 MTU 1500 减去 IP/ICMP 头部 28 字节，是不分片的最大值。</span>"
        )
        note.setProperty("class", "hint"); note.setWordWrap(True); note.setTextFormat(Qt.RichText)
        fv.addLayout(fl)
        fv.addWidget(note)
        layout.addWidget(form)

        btn_row = QHBoxLayout()
        self.big_run = QPushButton("开始检测"); self.big_run.setObjectName("primary")
        self.big_run.clicked.connect(self.run_bigping)
        self.big_stop = QPushButton("停止"); self.big_stop.setObjectName("secondary")
        self.big_stop.setEnabled(False)
        self.big_stop.setMinimumWidth(80)
        self.big_stop.clicked.connect(lambda: self._stop_worker(self.big_stop, "big"))
        btn_row.addWidget(self.big_run); btn_row.addWidget(self.big_stop)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        result = QFrame(); result.setObjectName("card")
        rv = QVBoxLayout(result); rv.setContentsMargins(16, 12, 16, 12); rv.setSpacing(8)
        head = QHBoxLayout()
        rt = QLabel("检测结果"); rt.setObjectName("cardtitle")
        head.addWidget(rt); head.addStretch()
        self.big_raw_toggle = QCheckBox("显示原始输出")
        self.big_raw_toggle.toggled.connect(lambda on: self._toggle_raw(self.big_raw, on))
        head.addWidget(self.big_raw_toggle)
        rv.addLayout(head)

        self.big_metrics = MetricBar()
        rv.addWidget(self.big_metrics)

        self.big_table = make_table(["序号", "时间", "延迟(ms)", "TTL", "状态"])
        self.big_table.setMinimumHeight(140)
        _even_columns(self.big_table)
        rv.addWidget(self.big_table, 1)

        tools = QHBoxLayout()
        tools.addStretch()
        b1 = QPushButton("复制结果"); b1.setObjectName("secondary")
        b1.clicked.connect(lambda: copy_table(self.big_table, self))
        tools.addWidget(b1)
        rv.addLayout(tools)

        self.big_raw = QPlainTextEdit(); self.big_raw.setReadOnly(True)
        self.big_raw.setPlaceholderText("原始输出将显示在这里")
        self.big_raw.setFixedHeight(120)
        self.big_raw.setVisible(False)
        rv.addWidget(self.big_raw)
        layout.addWidget(result, 1)
        return page

    # ---------- 长 Ping 存活检测页 ----------
    def _build_longping_page(self) -> QWidget:
        page = QWidget(); page.setObjectName("page")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(20, 16, 20, 16); layout.setSpacing(12)

        form = QFrame(); form.setObjectName("card")
        fv = QVBoxLayout(form); fv.setContentsMargins(18, 12, 18, 12); fv.setSpacing(6)
        t = QLabel("长 Ping 检测参数"); t.setObjectName("cardtitle"); fv.addWidget(t)
        fl = QFormLayout(); fl.setSpacing(8); fl.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.long_target = QLineEdit("127.0.0.1")
        self.long_target.setPlaceholderText("例如：8.8.8.8 或 example.com")
        self.long_count = QSpinBox(); self.long_count.setRange(1, 9999999)
        self.long_count.setSingleStep(10); self.long_count.setValue(10)
        self.long_interval = QDoubleSpinBox(); self.long_interval.setRange(0.2, 5.0); self.long_interval.setSingleStep(0.1); self.long_interval.setValue(1.0)
        self.long_timeout = QDoubleSpinBox(); self.long_timeout.setRange(0.2, 10.0); self.long_timeout.setSingleStep(0.5); self.long_timeout.setValue(2.0)
        self.long_size = QSpinBox(); self.long_size.setRange(0, 65500); self.long_size.setSingleStep(100); self.long_size.setValue(0)
        fl.addRow("目标主机：", self.long_target)
        inline = QHBoxLayout(); inline.setSpacing(6)
        for label_text, field in (("次数", self.long_count), ("间隔(秒)", self.long_interval),
                                  ("超时(秒)", self.long_timeout), ("包大小", self.long_size)):
            field.setFixedWidth(92)
            inline.addWidget(QLabel(label_text))
            inline.addWidget(field)
            inline.addSpacing(10)
        inline.addStretch()
        fl.addRow("", inline)
        note = QLabel(
            "连续发送多次 ICMP 包，统计丢包率、平均延迟与抖动，判断链路稳定性。"
            "每完成一次即时显示在下方表格。<br>"
            "<span style='color:#8A8A8A;'>次数不设上限，可填任意大数值做长时间稳定性观测，随时点「停止」结束。</span>"
        )
        note.setProperty("class", "hint"); note.setWordWrap(True); note.setTextFormat(Qt.RichText)
        fv.addLayout(fl)
        fv.addWidget(note)
        layout.addWidget(form)

        btn_row = QHBoxLayout()
        self.long_run = QPushButton("开始检测"); self.long_run.setObjectName("primary")
        self.long_run.clicked.connect(self.run_longping)
        self.long_stop = QPushButton("停止"); self.long_stop.setObjectName("secondary")
        self.long_stop.setEnabled(False)
        self.long_stop.setMinimumWidth(80)
        self.long_stop.clicked.connect(lambda: self._stop_worker(self.long_stop, "long"))
        btn_row.addWidget(self.long_run); btn_row.addWidget(self.long_stop)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        result = QFrame(); result.setObjectName("card")
        rv = QVBoxLayout(result); rv.setContentsMargins(16, 12, 16, 12); rv.setSpacing(8)
        head = QHBoxLayout()
        rt = QLabel("检测结果"); rt.setObjectName("cardtitle")
        head.addWidget(rt); head.addStretch()
        self.long_raw_toggle = QCheckBox("显示逐次记录")
        self.long_raw_toggle.toggled.connect(lambda on: self._toggle_raw(self.long_raw, on))
        head.addWidget(self.long_raw_toggle)
        rv.addLayout(head)

        self.long_metrics = MetricBar()
        rv.addWidget(self.long_metrics)

        self.long_table = make_table(["序号", "时间", "延迟(ms)", "TTL", "状态"])
        self.long_table.setMinimumHeight(140)
        _even_columns(self.long_table)
        rv.addWidget(self.long_table, 1)

        tools = QHBoxLayout()
        tools.addStretch()
        b1 = QPushButton("复制结果"); b1.setObjectName("secondary")
        b1.clicked.connect(lambda: copy_table(self.long_table, self))
        tools.addWidget(b1)
        rv.addLayout(tools)

        self.long_raw = QPlainTextEdit(); self.long_raw.setReadOnly(True)
        self.long_raw.setPlaceholderText("逐次 ping 记录将显示在这里")
        self.long_raw.setFixedHeight(120)
        self.long_raw.setVisible(False)
        rv.addWidget(self.long_raw)
        layout.addWidget(result, 1)
        return page

    # ---------- 扫描动作 ----------
    def _start(self, button: QPushButton, func, kwargs, on_done, on_progress=None,
               stop_button=None, worker_key=None):
        button.setEnabled(False)
        button.setText("处理中…")
        if stop_button is not None:
            stop_button.setEnabled(True)
            stop_button.setText("停止")
        QApplication.setOverrideCursor(QCursor(Qt.WaitCursor))
        worker = ScanWorker(func, kwargs, self,
                            want_progress=(on_progress is not None),
                            want_stop=(stop_button is not None))
        self.workers.append(worker)
        if worker_key:
            self.active_workers[worker_key] = worker

        def done(result):
            on_done(result)
            self._restore(button)
            if stop_button is not None:
                stop_button.setEnabled(False)
                stop_button.setText("停止")
            if worker_key and self.active_workers.get(worker_key) is worker:
                self.active_workers.pop(worker_key, None)
        def fail(message):
            QMessageBox.warning(self, "扫描失败", message)
            self._restore(button)
            if stop_button is not None:
                stop_button.setEnabled(False)
                stop_button.setText("停止")
            if worker_key and self.active_workers.get(worker_key) is worker:
                self.active_workers.pop(worker_key, None)
        worker.finished_ok.connect(done)
        worker.failed.connect(fail)
        if on_progress:
            worker.progress.connect(on_progress)
        worker.finished.connect(lambda: self.workers.remove(worker) if worker in self.workers else None)
        worker.start()

    def _stop_worker(self, stop_button: QPushButton, key: str):
        """请求停止指定后台任务（当前这一轮探测完成后立即结束）。"""
        worker = self.active_workers.get(key)
        if worker is None:
            return
        stop_button.setEnabled(False)
        stop_button.setText("停止中…")
        worker.request_stop()

    @staticmethod
    def _toggle_raw(box: QPlainTextEdit, visible: bool):
        box.setVisible(visible)

    @staticmethod
    def _fmt(value, suffix: str = "") -> str:
        if value is None or value == "":
            return "—"
        return f"{value}{suffix}"

    def _restore(self, button):
        button.setEnabled(True)
        if button is self.ip_run:
            button.setText("开始扫描")
        elif button is self.port_run:
            button.setText("开始扫描")
        elif button is self.trace_run:
            button.setText("开始追踪")
        elif button is self.big_run:
            button.setText("开始检测")
        elif button is self.long_run:
            button.setText("开始检测")
        QApplication.restoreOverrideCursor()

    @staticmethod
    def _ip_row_values(h: dict) -> list:
        return [
            h.get("ip"), "在线" if h.get("alive") else "离线",
            h.get("device_type", "未知设备"), h.get("os", "未知"),
            h.get("os_version", "未知"), h.get("confidence", "低"),
            "" if h.get("latency_ms") is None else h.get("latency_ms"),
            h.get("evidence", ""),
        ]

    def run_ip(self):
        # 开始扫描前清空旧结果，随后每探测完一个 IP 就实时追加一行
        self.ip_table.setRowCount(0)
        self.ip_table.setSortingEnabled(False)
        self.ip_progress.setText("准备中…")
        self._start(self.ip_run, server.scan_ip, {
            "target": self.ip_target.text(), "timeout": self.ip_timeout.value(),
            "workers": self.ip_workers.value(), "fingerprint": self.ip_fingerprint.isChecked(),
        }, self._show_ip, on_progress=self._on_ip_progress)

    def _on_ip_progress(self, item, done, total):
        # 实时追加单个扫描结果
        row = self.ip_table.rowCount()
        self.ip_table.insertRow(row)
        set_row(self.ip_table, row, self._ip_row_values(item))
        self.ip_table.scrollToBottom()
        self.ip_progress.setText(f"已扫描 {done}/{total}")

    def _show_ip(self, data):
        # 扫描完成：用最终结果（含指纹信息）整体刷新表格
        all_results = data.get("all_results") or data.get("hosts", [])
        self.ip_table.setRowCount(0)
        for h in all_results:
            row = self.ip_table.rowCount()
            self.ip_table.insertRow(row)
            set_row(self.ip_table, row, self._ip_row_values(h))
        self.ip_table.setSortingEnabled(True)
        alive_count = data.get("alive_count", 0)
        self.ip_progress.setText(f"完成：{alive_count} 台在线 / 共 {data.get('total', 0)} 个")
        if not alive_count:
            QMessageBox.information(self, "结果", "未发现在线主机，请检查目标或增大超时时间。")

    def run_ports(self):
        self._start(self.port_run, server.scan_ports, {
            "target": self.port_target.text(), "ports_text": self.port_list.text(),
            "timeout": self.port_timeout.value(), "workers": self.port_workers.value(),
            "grab_banner": self.port_banner.isChecked(),
        }, self._show_ports)

    def _show_ports(self, data):
        hosts = data.get("hosts", [])
        self.port_table.setRowCount(0)
        self.port_table.setSortingEnabled(False)
        for h in hosts:
            ports = h.get("ports", [])
            if not ports:
                row = self.port_table.rowCount()
                self.port_table.insertRow(row)
                set_row(self.port_table, row, [h.get("target"), h.get("resolved_ip"), "—", "—", "无开放端口"])
                continue
            for p in ports:
                row = self.port_table.rowCount()
                self.port_table.insertRow(row)
                set_row(self.port_table, row, [
                    h.get("target"), h.get("resolved_ip"), p.get("port"),
                    p.get("service"), p.get("banner"),
                ])
        self.port_table.setSortingEnabled(True)
        if not data.get("total_open"):
            QMessageBox.information(self, "结果", "未发现开放端口，请检查目标或端口范围。")

    def run_trace(self):
        self._start(self.trace_run, server.trace_route, {
            "target": self.trace_target.text(), "max_hops": self.trace_hops.value(),
            "timeout": self.trace_timeout.value(),
        }, self._show_trace)

    def _show_trace(self, data):
        hops = data.get("hops", [])
        self.trace_table.setRowCount(0)
        self.trace_table.setSortingEnabled(False)
        for h in hops:
            row = self.trace_table.rowCount()
            self.trace_table.insertRow(row)
            ips = " / ".join(h.get("ips", []))
            rtt = " / ".join(h.get("rtt_ms", []))
            set_row(self.trace_table, row, [h.get("hop"), ips, rtt, "超时" if h.get("timeout") else "响应"])
        self.trace_table.setSortingEnabled(True)
        self.trace_raw.setPlainText(data.get("raw", ""))

    # ---------- 大包 Ping 检测动作 ----------
    def run_bigping(self):
        self.big_table.setRowCount(0)
        self.big_table.setSortingEnabled(False)
        self.big_metrics.set_metrics([], "检测中…")
        self.big_raw.setPlainText("")
        self._big_recv = 0
        self._start(self.big_run, server.large_ping, {
            "target": self.big_target.text(), "packet_size": self.big_size.value(),
            "timeout": self.big_timeout.value(), "count": self.big_count.value(),
        }, self._show_bigping, on_progress=self._on_bigping_progress,
            stop_button=self.big_stop, worker_key="big")

    def _on_bigping_progress(self, item, done, total):
        row = self.big_table.rowCount(); self.big_table.insertRow(row)
        set_row(self.big_table, row, [
            item.get("seq"), item.get("time", ""), item.get("latency_ms", "—"),
            item.get("ttl", "—"), "响应" if item.get("alive") else "超时",
        ])
        if item.get("alive"):
            self._big_recv = getattr(self, "_big_recv", 0) + 1
        self.big_table.scrollToBottom()
        loss = round(100.0 * (done - self._big_recv) / done, 1) if done else 0.0
        self.big_metrics.set_metrics([
            ("已检测", f"{done} / {total}"),
            ("响应", self._big_recv),
            ("丢包率", f"{loss}%", "danger" if loss > 0 else None),
        ])

    def _show_bigping(self, data):
        self.big_table.setSortingEnabled(True)
        received = data.get("received", 0)
        sent = data.get("sent", 0)
        loss = data.get("loss", 0)
        metrics = [
            ("目标", data.get("resolved_ip", "")),
            ("包大小", f"{data.get('packet_size', 0)} 字节"),
            ("发送 / 收到", f"{sent} / {received}"),
            ("丢包率", f"{loss}%", "danger" if loss else None),
            ("平均", self._fmt(data.get("avg_ms"), " ms")),
            ("最小", self._fmt(data.get("min_ms"), " ms")),
            ("最大", self._fmt(data.get("max_ms"), " ms")),
        ]
        if data.get("stopped"):
            metrics.append(("状态", "已停止", "accent"))
        self.big_metrics.set_metrics(metrics)
        self.big_raw.setPlainText(data.get("raw", ""))

    # ---------- 长 Ping 存活检测动作 ----------
    def run_longping(self):
        self.long_table.setRowCount(0)
        self.long_table.setSortingEnabled(False)
        self.long_metrics.set_metrics([], "检测中…")
        self.long_raw.setPlainText("")
        self._long_recv = 0
        self._start(self.long_run, server.long_ping, {
            "target": self.long_target.text(), "count": self.long_count.value(),
            "interval": self.long_interval.value(), "timeout": self.long_timeout.value(),
            "packet_size": self.long_size.value(),
        }, self._show_longping, on_progress=self._on_longping_progress,
            stop_button=self.long_stop, worker_key="long")

    def _on_longping_progress(self, item, done, total):
        row = self.long_table.rowCount(); self.long_table.insertRow(row)
        set_row(self.long_table, row, [
            item.get("seq"), item.get("time", ""), item.get("latency_ms", "—"),
            item.get("ttl", "—"), "响应" if item.get("alive") else "超时",
        ])
        if item.get("alive"):
            self._long_recv = getattr(self, "_long_recv", 0) + 1
        self.long_table.scrollToBottom()
        loss = round(100.0 * (done - self._long_recv) / done, 1) if done else 0.0
        self.long_metrics.set_metrics([
            ("已检测", f"{done} / {total}"),
            ("响应", self._long_recv),
            ("丢包率", f"{loss}%", "danger" if loss > 0 else None),
        ])

    def _show_longping(self, data):
        self.long_table.setSortingEnabled(True)
        loss = data.get("loss", 0)
        metrics = [
            ("目标", data.get("resolved_ip", "")),
            ("发送 / 收到", f"{data.get('sent', 0)} / {data.get('received', 0)}"),
            ("丢包率", f"{loss}%", "danger" if loss else None),
            ("平均", self._fmt(data.get("avg_ms"), " ms")),
            ("最小", self._fmt(data.get("min_ms"), " ms")),
            ("最大", self._fmt(data.get("max_ms"), " ms")),
            ("抖动", self._fmt(data.get("jitter"), " ms")),
        ]
        if data.get("stopped"):
            metrics.append(("状态", "已停止", "accent"))
        self.long_metrics.set_metrics(metrics)
        self.long_raw.setPlainText(data.get("raw", ""))

    def export_trace(self):
        text = self.trace_raw.toPlainText()
        if not text:
            QMessageBox.information(self, "提示", "当前没有可导出的结果。")
            return
        path, _ = QFileDialog.getSaveFileName(self, "保存文本", "trace-route.txt", "文本文件 (*.txt)")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(text)
            QMessageBox.information(self, "完成", "已导出到：\n" + path)
        except OSError as exc:
            QMessageBox.warning(self, "导出失败", str(exc))


def main():
    if hasattr(Qt, "AA_EnableHighDpiScaling"):
        QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    if hasattr(Qt, "AA_UseHighDpiPixmaps"):
        QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    app = QApplication(sys.argv)
    app.setApplicationName("NetDiag")
    app.setApplicationVersion(APP_VERSION)
    font = QFont("Segoe UI", 10)
    app.setFont(font)
    window = MainWindow()
    window.show()

    # 自检模式：验证界面可创建、截图并退出，结果写文件
    if os.environ.get("NETDIAG_SELFTEST") == "1":
        result_dir = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else BASE_DIR

        def selftest():
            report = {
                "window_title": window.windowTitle(),
                "pages": window.content.count(),
                "nav_items": len(window.nav_buttons),
                "tables": len(window.findChildren(QTableWidget)),
            }
            try:
                (result_dir / "selftest_result.json").write_text(
                    json.dumps(report, ensure_ascii=False), encoding="utf-8"
                )
                window.grab().save(str(result_dir / "selftest_window.png"))
            except OSError:
                pass
            app.quit()

        QTimer.singleShot(1500, selftest)

    sys.exit(app.exec_())


if __name__ == "__main__":
    main()
