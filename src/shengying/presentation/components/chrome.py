"""Shared window chrome, typography and animated controls."""

import ctypes

from PySide6.QtCore import (
    QEvent,
    QObject,
    Qt,
)
from PySide6.QtWidgets import (
    QDialog,
    QWidget,
)

from shengying.presentation.i18n import ui_text


def window_radius(widget):
    if not hasattr(ctypes, "windll") or widget.testAttribute(Qt.WA_DontShowOnScreen):
        return
    hwnd = ctypes.c_void_p(int(widget.winId()))
    for index, value in [(20, 1), (33, 2)]:
        val = ctypes.c_int(value)
        ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, index, ctypes.byref(val), 4)


class TitleRow(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setFixedHeight(44)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and not self.window().isFullScreen():
            self.window().windowHandle().startSystemMove()

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton and not isinstance(self.window(), QDialog):
            self.zoom()

    def zoom(self):
        w = self.window()
        if w.isFullScreen():
            w.theatre()
        elif w.isMaximized():
            w.showNormal()
        else:
            w.showMaximized()


class Edge(QWidget):
    def __init__(self, w, sides, shape):
        super().__init__(w)
        self.sides = sides
        self.setCursor(shape)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.window().windowHandle().startSystemResize(self.sides)


class ResizeHandles(QObject):
    def __init__(self, w):
        super().__init__(w)
        self.w = w
        self.parts = []
        l, r, t, b = Qt.LeftEdge, Qt.RightEdge, Qt.TopEdge, Qt.BottomEdge
        for edges, shape in [
            (l, Qt.SizeHorCursor),
            (r, Qt.SizeHorCursor),
            (t, Qt.SizeVerCursor),
            (b, Qt.SizeVerCursor),
            (l | t, Qt.SizeFDiagCursor),
            (r | t, Qt.SizeBDiagCursor),
            (l | b, Qt.SizeBDiagCursor),
            (r | b, Qt.SizeFDiagCursor),
        ]:
            self.parts.append(Edge(w, edges, shape))
        w.installEventFilter(self)

    def eventFilter(self, obj, e):
        if e.type() in (QEvent.Show, QEvent.Resize, QEvent.WindowStateChange):
            if e.type() == QEvent.Show:
                window_radius(obj)
            x, y = obj.width(), obj.height()
            rects = [
                (0, 0, 5, y),
                (x - 5, 0, 5, y),
                (0, 0, x, 5),
                (0, y - 5, x, 5),
                (0, 0, 9, 9),
                (x - 9, 0, 9, 9),
                (0, y - 9, 9, 9),
                (x - 9, y - 9, 9, 9),
            ]
            for grip, r in zip(self.parts, rects):
                grip.setGeometry(*r)
                grip.setVisible(not obj.isMaximized() and not obj.isFullScreen())
                grip.raise_()
            if hasattr(obj, "maximize"):
                large = obj.isMaximized() or obj.isFullScreen()
                obj.maximize.setProperty("symbol", "restore" if large else "max")
                obj.maximize.setToolTip(ui_text("window.restore") if large else ui_text("window.maximize"))
                obj.maximize.update()
        return False


def app_identity():
    if hasattr(ctypes, "windll"):
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("ShengYing.Desktop.Dubbing")
