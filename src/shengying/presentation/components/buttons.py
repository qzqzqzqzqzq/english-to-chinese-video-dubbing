"""Shared window chrome, typography and animated controls."""

import math

from PySide6.QtCore import (
    QEasingCurve,
    QEvent,
    QPoint,
    QPointF,
    QRectF,
    QSize,
    Qt,
    QTimer,
    QVariantAnimation,
)
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QButtonGroup, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy

from shengying.presentation.components.theme import font, mix, run, tween


class Button(QPushButton):
    """Hover and press are painted inside the original hit rectangle."""

    def __init__(self, text="", kind="normal", parent=None):
        super().__init__(text, parent)
        self.kind = kind or "normal"
        self.hover = 0.0
        self.depth = 0.0
        self.hot = tween(self, self.setHot, 160)
        self.press = tween(self, self.setDepth, 105)
        self.sweep = 1.0
        self.flash = tween(self, self.setSweep, 560)
        self.flash.setEasingCurve(QEasingCurve.InOutSine)
        self.setCursor(Qt.PointingHandCursor)
        self.setAutoDefault(False)
        self.setIconSize(QSize(18, 18))
        self.setFocusPolicy(Qt.StrongFocus)
        self.pressed.connect(lambda: run(self.press, self.depth, 1.0))
        self.released.connect(self.release)
        self.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        h = {
            "tab": 34,
            "icon": 32,
            "transport": 40,
            "play": 42,
            "primary": 46,
            "window": 31,
            "close": 31,
            "inline": 31,
            "danger": 40,
            "save": 40,
            "tool": 32,
        }.get(self.kind, 37)
        self.setFixedHeight(h)
        if self.kind == "tool":
            self.setFixedWidth(35)
        if self.kind in ("play", "transport", "icon", "window", "close"):
            self.setFixedWidth(h)

    def release(self):
        run(self.press, max(self.depth, 0.46), 0.0)

    def sizeHint(self):
        if self.kind == "tool":
            return QSize(35, self.height())
        if self.kind in ("play", "transport", "icon", "window", "close"):
            return QSize(self.height(), self.height())
        f = font(15 if self.kind == "primary" else 14, self.kind in ("primary", "save", "danger"))
        from PySide6.QtGui import QFontMetrics

        iw = self.symbolWidth()
        return QSize(
            QFontMetrics(f).horizontalAdvance(self.text())
            + (14 if self.kind == "tab" else 28)
            + (iw + 7 if iw else 0),
            self.height(),
        )

    def symbolWidth(self):
        return 0 if self.icon().isNull() else self.iconSize().width()

    def drawSymbol(self, p, size, color):
        self.icon().paint(p, -size // 2, -size // 2, size, size)

    def minimumSizeHint(self):
        return self.sizeHint()

    def setHot(self, v):
        self.hover = v
        self.update()

    def setDepth(self, v):
        self.depth = v
        self.update()

    def setSweep(self, v):
        self.sweep = v
        self.update()

    def enterEvent(self, e):
        if self.isEnabled() and self.kind in ("primary", "save", "stop", "danger"):
            run(self.flash, 0.0, 1.0)
        run(self.hot, self.hover, 1.0)
        super().enterEvent(e)

    def leaveEvent(self, e):
        run(self.hot, self.hover, 0.0)
        super().leaveEvent(e)

    def changeEvent(self, e):
        if e.type() == QEvent.EnabledChange and not self.isEnabled():
            self.hot.stop()
            self.press.stop()
            self.flash.stop()
            self.hover = self.depth = 0.0
            self.sweep = 1.0
        super().changeEvent(e)

    def paintEvent(self, e):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        q.setRenderHint(QPainter.SmoothPixmapTransform)
        k = self.kind
        enabled = self.isEnabled()
        h = self.hover if enabled else 0.0
        down = self.depth if enabled else 0.0
        main = k in ("primary", "save", "danger", "play")
        center = QRectF(self.rect()).center()
        q.translate(center)
        if k in ("primary", "stop", "save", "danger"):
            q.translate(0, 0.8 * (down - h))
        scale = 1.0 - (0.065 if k in ("play", "transport", "icon") else 0.029) * down
        if k == "play":
            scale += 0.043 * h
        q.scale(scale, scale)
        q.translate(-center)
        q.setPen(Qt.NoPen)
        area = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        fg = QColor("#ececf5")
        radius = 10
        if k in ("primary", "save"):
            g = QLinearGradient(area.topLeft(), area.bottomRight())
            if self.property("gold"):
                g.setColorAt(0, mix("#ffebac", "#fff5cc", h))
                g.setColorAt(1, mix("#ffbc72", "#ffce85", h))
                fg = QColor("#402211")
            else:
                g.setColorAt(0, mix("#d5c4ff", "#ebdeff", h))
                g.setColorAt(1, mix("#b09aff", "#c9b4ff", h))
                fg = QColor("#211733")
            q.setBrush(g)
            radius = 11
        elif k == "quiet":
            q.setBrush(mix("#00000000", "#14ffffff", h))
            fg = mix("#bcbdd2", "#f6f3ff", h)
        elif k == "danger":
            q.setBrush(mix("#ffaca9", "#ffc6be", h))
            fg = QColor("#38191f")
        elif k == "play":
            q.setBrush(mix("#ede8ff", "#ffffff", h))
            radius = area.height() / 2
        elif k == "tab":
            q.setBrush(mix("#00000000", "#12ffffff", 0 if self.isChecked() else h))
            fg = mix("#acaec2", "#ffffff", h) if not self.isChecked() else QColor("#e2d8ff")
            radius = 7
        elif k in ("icon", "transport", "window", "close"):
            q.setBrush(mix("#00000000", "#c74256" if k == "close" else "#21ffffff", h))
            radius = area.height() / 2 if k == "transport" else 8
        elif k == "stop":
            g = QLinearGradient(area.topLeft(), area.bottomRight())
            g.setColorAt(0, mix("#402830", "#72303f", h))
            g.setColorAt(1, mix("#382632", "#55283b", h))
            q.setBrush(g)
            fg = mix("#ffb5bc", "#ffe0de", h)
            q.setPen(QPen(mix("#653743", "#da7284", h), 1))
        elif k == "tool":
            q.setBrush(
                mix("#0012131b", "#3e365b" if self.property("symbol") == "preview" else "#30323f", h)
            )
            radius = 8
        elif k == "inline":
            q.setBrush(mix("#4c3926", "#634a2d", h))
            fg = QColor("#ffda9f")
        else:
            q.setBrush(mix("#292b37", "#3a3d50", h))
        if not enabled:
            if k not in ("window", "close", "icon", "tab", "transport", "tool"):
                q.setBrush(QColor("#272834"))
            fg = QColor("#aca5c6" if self.isChecked() else "#83859b")
        q.drawRoundedRect(area, radius, radius)
        if enabled and k in ("primary", "stop", "save", "danger") and self.sweep < 1:
            q.save()
            path = QPainterPath()
            path.addRoundedRect(area, radius, radius)
            q.setClipPath(path)
            x = (self.width() + 140) * self.sweep - 70
            shine = QLinearGradient(x - 56, 0, x + 56, self.height() * 0.6)
            for point, alpha in ((0, 0), (0.5, 62 if k != "stop" else 32), (1, 0)):
                shine.setColorAt(point, QColor(255, 255, 255, int(alpha * h)))
            q.fillRect(area, shine)
            q.restore()
        if self.hasFocus() and self.focusReasonIsKeyboard():
            q.setPen(QPen(QColor("#bca9ff"), 1.25))
            q.setBrush(Qt.NoBrush)
            q.drawRoundedRect(area, radius, radius)
        q.setFont(font(15 if k == "primary" else 14, main or k == "stop"))
        text = self.text()
        tw = q.fontMetrics().horizontalAdvance(text)
        iw = 18 if k == "stop" else self.symbolWidth()
        gap = 7 if text and iw else 0
        x = (self.width() - tw - iw - gap) / 2
        if k in ("window", "close"):
            q.setPen(QPen(mix("#bdc0d1", "white", h), 1.25))
            q.setBrush(Qt.NoBrush)
            sym = self.property("symbol")
            if sym == "min":
                q.drawLine(QPointF(10, 16), QPointF(21, 16))
            elif sym == "max":
                q.drawRoundedRect(QRectF(10.5, 10.5, 10, 10), 1.6, 1.6)
            elif sym == "restore":
                q.drawRoundedRect(QRectF(9.5, 12.5, 9, 9), 1, 1)
                q.drawPolyline(
                    [QPointF(12, 11), QPointF(12, 9), QPointF(21, 9), QPointF(21, 18), QPointF(20, 18)]
                )
            else:
                q.drawLine(QPointF(10.5, 10.5), QPointF(20.5, 20.5))
                q.drawLine(QPointF(10.5, 20.5), QPointF(20.5, 10.5))
        elif iw:
            q.save()
            if not enabled:
                q.setOpacity(0.44)
            q.translate(x + iw / 2, self.height() / 2)
            if k in ("transport", "icon", "tool"):
                q.scale(1 + h * 0.075, 1 + h * 0.075)
            if k == "transport":
                q.rotate((1 if self.property("forward") else -1) * 7 * h)
            beat = math.sin(math.pi * self.sweep) * h
            if k == "stop":
                q.rotate(12 * beat)
                q.setPen(QPen(fg, 1.35))
                q.setBrush(Qt.NoBrush)
                q.drawEllipse(QPointF(0, 0), 8 + beat, 8 + beat)
                q.setBrush(fg)
                q.setPen(Qt.NoPen)
                size = 6.7 + 1.6 * h - 1.4 * down
                q.drawRoundedRect(QRectF(-size / 2, -size / 2, size, size), 1.5, 1.5)
            elif k == "primary" and self.property("motion") == "voice":
                q.setPen(QPen(fg, 2.1, Qt.SolidLine, Qt.RoundCap))
                for j, base in enumerate((2, 5, 3, 7, 3)):
                    height = base + beat * 3 * math.sin(2 * math.pi * self.sweep - j * 1.5)
                    height = max(1.2, height)
                    q.drawLine(QPointF((j - 2) * 3.8, -height), QPointF((j - 2) * 3.8, height))
            else:
                if k == "primary":
                    q.translate(0, -2.8 * math.sin(self.sweep * math.pi * 2) * beat + 1.5 * down)
                if k == "tool":
                    shift = {"in": -1.4, "out": 1.4, "preview": 1.1}.get(self.property("symbol"), 0)
                    q.translate(shift * h, 0)
                self.drawSymbol(q, iw, fg)
            q.restore()
        if text:
            q.setPen(fg)
            q.drawText(QRectF(x + iw + gap - 2, 0, tw + 4, self.height()), Qt.AlignCenter, text)
        q.end()

    def focusReasonIsKeyboard(self):
        return getattr(self, "keyboardFocus", False)

    def focusInEvent(self, e):
        self.keyboardFocus = e.reason() in (
            Qt.TabFocusReason,
            Qt.BacktabFocusReason,
            Qt.ShortcutFocusReason,
        )
        super().focusInEvent(e)


class HoverHint(QFrame):
    """Local tooltip with a shortcut badge, anchored to the hovered control."""

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setObjectName("hoverHint")
        self.setStyleSheet("""
          QFrame#hoverHint{background:#302f41;border:1px solid #514e68;border-radius:7px}
          QLabel{background:transparent;color:#f4f2ff;font:12px 'MiSans','Noto Sans SC','Microsoft YaHei UI'}
          QLabel#hintKey{padding:0 5px;border:1px solid #68617f;border-radius:4px;color:#e2d9ff;background:#403c54;font:11px 'Segoe UI'}
        """)
        box = QHBoxLayout(self)
        box.setContentsMargins(9, 5, 9, 5)
        box.setSpacing(8)
        self.description = QLabel()
        self.description.setTextFormat(Qt.PlainText)
        self.key = QLabel()
        self.key.setObjectName("hintKey")
        box.addWidget(self.description)
        box.addWidget(self.key)
        self.owner = None
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.reveal)
        self.slide = tween(self, lambda pt: self.move(pt), 135)
        self.hide()

    def dismiss(self):
        self.owner = None
        self.delay.stop()
        self.slide.stop()
        self.hide()

    def eventFilter(self, w, event):
        kind = event.type()
        if kind == QEvent.ToolTip and w.toolTip():
            return True
        if kind == QEvent.Enter:
            self.dismiss()
            if w.toolTip():
                self.owner = w
                self.delay.start(300)
        elif w == self.owner and kind in (
            QEvent.Leave,
            QEvent.Hide,
            QEvent.MouseButtonPress,
            QEvent.FocusOut,
            QEvent.KeyPress,
        ):
            self.dismiss()
        return False

    def reveal(self):
        w = self.owner
        if not w or not w.isVisible() or not w.toolTip():
            return
        text, _, key = w.toolTip().partition("   ")
        self.description.setText(text)
        self.key.setText(key)
        self.key.setVisible(bool(key))
        self.layout().activate()
        self.adjustSize()
        pos = w.mapTo(self.parentWidget(), QPoint(w.width() // 2, 0))
        x = max(10, min(pos.x() - self.width() // 2, self.parentWidget().width() - self.width() - 10))
        y = pos.y() - self.height() - 7
        if y < 6:
            y = pos.y() + w.height() + 7
        target = QPoint(x, y)
        start = target + QPoint(0, 4)
        self.move(start)
        self.raise_()
        self.show()
        run(self.slide, start, target)


class Segments(QFrame):
    def __init__(self, names, fn):
        super().__init__()
        self.g = QButtonGroup(self)
        self.setFixedHeight(40)
        self.indicator = QRectF()
        self.slide = tween(self, self.shift, 210)
        l = QHBoxLayout(self)
        l.setContentsMargins(3, 3, 3, 3)
        l.setSpacing(1)
        for index, name in enumerate(names):
            b = Button(name, "tab")
            b.setCheckable(True)
            self.g.addButton(b, index)
            l.addWidget(b, 1)
        self.g.idToggled.connect(self.select)
        self.g.button(0).setChecked(True)
        self.g.idClicked.connect(fn)

    def shift(self, r):
        self.indicator = r
        self.update()

    def select(self, index, on):
        if not on:
            return
        target = QRectF(self.g.button(index).geometry())
        if self.isVisible() and not self.indicator.isEmpty():
            run(self.slide, self.indicator, target)
        else:
            self.shift(target)

    def resizeEvent(self, e):
        self.slide.stop()
        self.layout().activate()
        self.shift(QRectF(self.g.checkedButton().geometry()))
        super().resizeEvent(e)

    def paintEvent(self, e):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        q.setPen(Qt.NoPen)
        q.setBrush(QColor("#101119"))
        q.drawRoundedRect(QRectF(self.rect()), 10, 10)
        if self.slide.state() != QVariantAnimation.Running:
            self.indicator = QRectF(self.g.checkedButton().geometry())
        q.setBrush(QColor("#38304f" if self.g.checkedButton().isEnabled() else "#29273b"))
        q.setPen(QPen(QColor("#574b75"), 0.75))
        q.drawRoundedRect(self.indicator.adjusted(0.5, 0.5, -0.5, -0.5), 7, 7)
        q.end()


def win_button(l, name, tip, fn):
    b = Button("", "close" if name == "close" else "window")
    b.setProperty("symbol", name)
    b.setToolTip(tip)
    b.setAccessibleName(tip)
    b.clicked.connect(fn)
    l.addWidget(b)
    return b
