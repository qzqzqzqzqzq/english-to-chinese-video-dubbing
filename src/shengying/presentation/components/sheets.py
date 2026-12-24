"""Shared window chrome, typography and animated controls."""

from PySide6.QtCore import QEasingCurve, QEvent, QPoint, QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGraphicsEffect,
    QHBoxLayout,
    QLabel,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from shengying.paths import ROOT
from shengying.presentation.components.buttons import Button, win_button
from shengying.presentation.components.chrome import TitleRow
from shengying.presentation.components.theme import run, setup_fonts, tween
from shengying.presentation.i18n import ui_text


class PageStack(QStackedWidget):
    """Fade through the panel color while the live page takes focus immediately."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.cover = _Cover(self)
        self.cover.hide()

    def setCurrentIndex(self, index):
        if index == self.currentIndex():
            return
        if self.isVisible() and self.currentWidget() and 0 <= index < self.count():
            # Grabbing the stack also includes an unfinished transition on rapid clicks.
            old = self.grab()
            direction = 1 if index > self.currentIndex() else -1
            super().setCurrentIndex(index)
            self.cover.start(old, direction)
        else:
            super().setCurrentIndex(index)


class _Cover(QWidget):
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.fade = tween(self, self.change, 190)
        self.fade.setEasingCurve(QEasingCurve.InOutSine)
        self.fade.finished.connect(self.hide)
        self.old = None

    def start(self, old, direction):
        self.old, self.direction = old, direction
        self.setGeometry(self.parentWidget().rect())
        self.change(0.0)
        self.show()
        self.raise_()
        run(self.fade, 0.0, 1.0)

    def change(self, t):
        self.t = t
        self.update()

    def paintEvent(self, e):
        if not self.old:
            return
        with QPainter(self) as p:
            # Separate the text-heavy parts of the two pages during a fast switch.
            p.setOpacity(min(1.0, (1 - self.t) / 0.55))
            p.fillRect(self.rect(), QColor("#1c1e28"))
            p.setOpacity(max(0.0, 1 - self.t / 0.55))
            p.drawPixmap(round(-10 * self.direction * self.t), 0, self.old)

    def hideEvent(self, event):
        self.fade.stop()
        self.old = None
        super().hideEvent(event)


class _Veil(QWidget):
    """One dimmer per owner. Reuse it when a dialog opens another on dismissal."""

    def __init__(self, owner):
        super().__init__(owner)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.level = 0.0
        self.fade = tween(self, self.change, 200)
        self.fade.finished.connect(self.settle)
        self.delay = QTimer(self, singleShot=True, interval=24)
        self.delay.timeout.connect(self.retire)
        owner.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize:
            self.setGeometry(obj.rect())
        return False

    def change(self, level):
        self.level = level
        self.update()

    def reveal(self):
        level = self.level
        self.delay.stop()
        self.setGeometry(self.parentWidget().rect())
        self.show()
        self.raise_()
        self.fade.setDuration(200)
        run(self.fade, level, 1.0)

    def retire(self):
        level = self.level
        self.fade.setDuration(150)
        run(self.fade, level, 0.0)

    def settle(self):
        if self.level == 0:
            self.hide()

    def paintEvent(self, event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(5, 6, 13, round(135 * self.level)))
            radius = 19 if self.parentWidget().objectName() == "sheet" else 0
            p.drawRoundedRect(QRectF(self.rect()), radius, radius)


class _Lift(QGraphicsEffect):
    """Animate a single composited surface without changing native window opacity."""

    def __init__(self, parent):
        super().__init__(parent)
        self.level = 1.0

    def inset(self, height):
        return 0.0165 * (1 - self.level) * height

    def offset(self, height):
        # Small panels must stay inside the source rectangle at every frame.
        return min(10 * (1 - self.level), self.inset(height))

    def draw(self, painter):
        t = self.level
        if t >= 1:
            self.drawSource(painter)
            return
        if t <= 0:
            return
        size = self.sourceBoundingRect().size()
        offset = QPoint()
        image = self.sourcePixmap(Qt.LogicalCoordinates, offset, QGraphicsEffect.NoPad)
        painter.save()
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.setOpacity(t)
        painter.translate(size.width() / 2, size.height() / 2 + self.offset(size.height()))
        k = 0.967 + 0.033 * t
        painter.scale(k, k)
        painter.drawPixmap(QPointF(offset) - QPointF(size.width() / 2, size.height() / 2), image)
        painter.restore()


class Sheet(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent, Qt.Dialog | Qt.FramelessWindowHint)
        setup_fonts()
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setWindowIcon(QIcon(str(ROOT / "assets/shengying.ico")))
        self.setStyleSheet("""
            QDialog{background:transparent}
            QLabel{background:transparent;color:#edeef7;font:14px 'MiSans','Noto Sans SC','Microsoft YaHei UI'}
            QFrame#sheet{background:#1c1e28;border:1px solid #414350;border-radius:19px}
        """)
        l = QVBoxLayout(self)
        l.setContentsMargins(22, 22, 22, 22)
        self.panel = QFrame()
        self.panel.setObjectName("sheet")
        l.addWidget(self.panel)
        self.lift = _Lift(self.panel)
        self.panel.setGraphicsEffect(self.lift)
        self.v = QVBoxLayout(self.panel)
        self.v.setContentsMargins(24, 16, 24, 22)
        self.v.setSpacing(12)
        self.fade = tween(self, self._transition, 220)
        self.fade.finished.connect(self._settled)
        self.scrim = None
        self._closing = None

    def _transition(self, t):
        self.lift.level = t
        self.lift.update()
        self.update()

    def _settled(self):
        if self._closing is not None:
            super().done(self._closing)

    def animated(self):
        return not self.testAttribute(Qt.WA_DontShowOnScreen)

    def done(self, code):
        if self._closing is not None:
            return
        if not self.isVisible() or not self.animated():
            super().done(code)
            return
        self._closing = code
        level = self.lift.level
        self.panel.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocus()
        self.fade.stop()
        self.fade.setDuration(max(1, round(145 * level)))
        self.fade.setEasingCurve(QEasingCurve.InOutQuad)
        run(self.fade, level, 0.0)

    def keyPressEvent(self, event):
        if self._closing is None:
            super().keyPressEvent(event)
        else:
            event.accept()

    def paintEvent(self, event):
        # A static, soft outline avoids blurring every video/particle frame.
        t = self.lift.level
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            rect = QRectF(self.panel.geometry())
            rect.moveCenter(rect.center() + QPointF(0, self.lift.offset(rect.height())))
            dx, dy = self.lift.inset(rect.width()), self.lift.inset(rect.height())
            rect.adjust(dx, dy, -dx, -dy)
            outside = QPainterPath()
            outside.addRect(QRectF(self.rect()))
            outside.addRoundedRect(rect, 19, 19)
            p.setClipPath(outside)
            rect.translate(0, 4)
            p.setPen(Qt.NoPen)
            for i in range(16, 0, -1):
                p.setBrush(QColor(0, 0, 0, round((17 - i) * 1.23 * t)))
                p.drawRoundedRect(rect.adjusted(-i, -i, i, i), 19 + i, 19 + i)

    def title(self, title):
        self.setWindowTitle(title)
        bar = TitleRow(self.panel)
        l = QHBoxLayout(bar)
        l.setContentsMargins(0, 0, 0, 0)
        heading = QLabel(title)
        heading.setAttribute(Qt.WA_TransparentForMouseEvents)
        heading.setStyleSheet("font:20px 'Noto Sans SC Medium','Microsoft YaHei UI';color:#f4f2fd")
        l.addWidget(heading, 1)
        win_button(l, "close", ui_text("window.close"), self.reject)
        self.v.addWidget(bar)

    def showEvent(self, e):
        self._closing = None
        self.panel.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        self._transition(0.0 if self.animated() else 1.0)
        super().showEvent(e)
        parent = self.parentWidget()
        if parent and parent.isVisible():
            owner = parent.window()
            if isinstance(owner, Sheet):
                owner = owner.panel
            if not hasattr(owner, "_sheetVeil"):
                owner._sheetVeil = _Veil(owner)
            self.scrim = owner._sheetVeil
            self.scrim.reveal()
        if self.animated():
            self.fade.setDuration(220)
            self.fade.setEasingCurve(QEasingCurve.OutCubic)
            run(self.fade, 0.0, 1.0)

    def hideEvent(self, e):
        self.fade.stop()
        if self.scrim:
            self.scrim.delay.start()
            self.scrim = None
        super().hideEvent(e)


class Notice(Sheet):
    def __init__(self, parent, title, text, action=None):
        super().__init__(parent)
        self.setFixedWidth(470)
        self.title(title)
        msg = QLabel(text)
        msg.setTextFormat(Qt.PlainText)
        msg.setWordWrap(True)
        msg.setStyleSheet("color:#c3c6d6;font-size:15px;margin-bottom:12px")
        msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.v.addWidget(msg)
        line = QHBoxLayout()
        line.setSpacing(10)
        self.v.addLayout(line)
        if action:
            self.keep = Button(ui_text("action.resume"))
            self.keep.setFixedHeight(40)
            self.keep.clicked.connect(self.reject)
            line.addWidget(self.keep, 1)
            self.keep.setDefault(True)
            self.keep.setFocus()
        else:
            line.addStretch()
        self.ok = Button(action or ui_text("action.ok"), "danger" if action else "save")
        self.ok.setAutoDefault(False)
        self.ok.clicked.connect(self.accept)
        line.addWidget(self.ok, 1 if action else 0)


def notify(parent, title, text, action=None):
    dlg = Notice(parent, title, text, action)
    answer = dlg.exec() == QDialog.Accepted
    dlg.deleteLater()
    return answer
