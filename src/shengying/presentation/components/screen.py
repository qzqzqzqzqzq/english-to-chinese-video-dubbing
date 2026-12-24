import time

from PySide6.QtCore import QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtMultimedia import QVideoSink
from PySide6.QtWidgets import QWidget


class Screen(QWidget):
    clicked = Signal()
    expand = Signal()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.tap.start(200)

    def mouseDoubleClickEvent(self, e):
        self.tap.stop()
        self.expand.emit()

    def __init__(self):
        super().__init__()
        self.sink = QVideoSink(self)
        self.sink.videoFrameChanged.connect(self.receive)
        self.frame = None
        self.tap = QTimer(self)
        self.tap.setSingleShot(True)
        self.tap.timeout.connect(self.clicked.emit)
        self.setCursor(Qt.PointingHandCursor)
        self.glow = None
        self.last = 0

    def videoSink(self):
        return self.sink

    def receive(self, frame):
        if frame.isValid():
            self.frame = frame.toImage()
            if time.monotonic() - self.last > 0.45 or self.glow is None:
                self.glow = self.frame.scaled(9, 6, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
                self.last = time.monotonic()
            self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        from PySide6.QtGui import QPainterPath

        p.setRenderHint(QPainter.Antialiasing)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 14, 14)
        p.setClipPath(path)
        p.fillRect(self.rect(), QColor("#11131b"))
        if self.glow is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.setOpacity(0.34)
            p.drawImage(self.rect(), self.glow)
            p.setOpacity(1)
        if self.frame and not self.frame.isNull():
            size = self.frame.size().scaled(self.size(), Qt.KeepAspectRatio)
            rect = self.rect()
            rect.setSize(size)
            rect.moveCenter(self.rect().center())
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(rect, self.frame)
        p.end()
