import math
import threading

import numpy as np
from PySide6.QtCore import QLineF, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from shengying.infrastructure.media.preview import waveform
from shengying.presentation.components.theme import font


def tc(ms, frac=False):
    s = max(0, int(ms)) // 1000
    return f"{s // 3600:02}:{s // 60 % 60:02}:{s % 60:02}" + (f".{int(ms) % 1000:03}" if frac else "")


class Wave(QWidget):
    seek = Signal(int)
    cut = Signal(int, int, int)
    ready = Signal(str, object)
    viewChanged = Signal()

    def __init__(self):
        super().__init__()
        self.setFixedHeight(100)
        self.setMouseTracking(True)
        self.pos = self.a = self.left = 0
        self.total = self.span = self.b = 1
        self.data = []
        self.drag = ""
        self.editable = True
        self.part = False
        self.ready.connect(self.got)
        self.activity = self.barKey = None

    def load(self, p, total):
        self.total = self.span = max(1, total)
        self.left = self.pos = 0
        self.data = []
        self.path = str(p)

        def worker():
            try:
                data = waveform(p)
                self.ready.emit(str(p), data)
            except Exception:
                return

        threading.Thread(target=worker, daemon=True).start()
        self.update()

    def got(self, p, d):
        if p == self.path:
            self.data = d
            self.update()

    def x(self, ms):
        return int(12 + (self.width() - 24) * (ms - self.left) / self.span)

    def ms(self, x):
        return max(0, min(self.total, round(self.left + (x - 12) * self.span / (self.width() - 24))))

    def zoom(self, scale=1, center=None):
        c = self.pos if center is None else center
        if center is None and not self.left <= c <= self.left + self.span:
            c = self.left + self.span // 2
        self.span = min(self.total, max(2000, int(self.span * scale)))
        self.left = max(0, min(self.total - self.span, c - self.span // 2))
        self.update()
        self.viewChanged.emit()

    def fit(self):
        self.span = self.total
        self.left = 0
        if self.part:
            self.zoom(max(6000, (self.b - self.a) * 1.55) / self.span, (self.b + self.a) // 2)
        else:
            self.viewChanged.emit()
        self.update()

    def paintEvent(self, e):
        q = QPainter(self)
        q.setFont(font(12, mono=True))
        if self.height() < 100:
            q.scale(1, self.height() / 100)
        w = self.width()
        x1, x2 = self.x(self.a), self.x(self.b)
        q.setPen(Qt.NoPen)
        q.setBrush(QColor("#111219"))
        q.drawRoundedRect(12, 26, w - 24, 62, 6, 6)
        step = next(
            (
                v
                for v in (
                    200,
                    500,
                    1000,
                    2000,
                    5000,
                    10000,
                    15000,
                    30000,
                    60000,
                    120000,
                    300000,
                    600000,
                    900000,
                    1800000,
                    3600000,
                    7200000,
                    14400000,
                )
                if v >= self.span * 90 / w
            ),
            36000000,
        )
        for m in range(int(math.ceil(self.left / step)) * step, self.left + self.span + 1, step):
            x = self.x(m)
            q.setPen(QColor("#848799"))
            if x < w - 62:
                q.drawText(
                    x,
                    14,
                    tc(m) if m >= 3600000 else tc(m)[3:] + (f".{m % 1000 // 100}" if step < 1000 else ""),
                )
            q.setPen(QColor("#313341"))
            q.drawLine(x, 19, x, 25)
        q.save()
        q.setClipRect(12, 26, w - 24, 62)
        q.fillRect(x1, 26, x2 - x1, 62, QColor("#312946" if self.part else "#212332"))
        n = len(self.data)
        if n:
            # Resample only when the source or viewport changes, not on animation frames.
            key = (id(self.data), n, w, self.left, self.span, self.total, x1, x2)
            if key != self.barKey:
                self.barKey = key
                self.bars = ([], [])
                for px in range(13, w - 12, 3):
                    j = int(self.ms(px) * n / self.total)
                    k = int(self.ms(px + 3) * n / self.total)
                    chunk = self.data[j : max(j + 1, k)]
                    energy = float(np.mean(chunk * chunk)) if len(chunk) else 0
                    h = 1 + round(24 * min(1, energy**0.77))
                    self.bars[int(x1 <= px <= x2)].append(QLineF(px, 57 - h, px, 57 + h))
            for lines, shade in zip(self.bars, ("#505466", "#af99fa")):
                if lines:
                    q.setPen(QPen(QColor(shade), 1.8))
                    q.drawLines(lines)
            if self.activity and x2 > x1:
                motion, progress = self.activity
                head = x1 + (x2 - x1) * progress
                q.setClipRect(x1, 26, x2 - x1, 62, Qt.IntersectClip)
                q.fillRect(QRectF(x1, 26, head - x1, 62), QColor(*motion.color, 21))
                q.setCompositionMode(QPainter.CompositionMode_Plus)
                radius = 48 + 32 * motion.pulse
                grad = QLinearGradient(head - radius, 0, head + radius, 0)
                for pos, alpha in ((0, 0), (0.5, round(41 + 32 * motion.pulse)), (1, 0)):
                    grad.setColorAt(pos, QColor(*motion.color, alpha))
                q.fillRect(12, 26, w - 24, 62, grad)
        else:
            q.setPen(QColor("#777b90"))
            q.drawLine(12, 57, w - 12, 57)
        q.restore()
        if self.part:
            q.setPen(QPen(QColor("#bea8ff"), 2))
            q.drawLine(x1, 26, x2, 26)
            q.drawLine(x1, 88, x2, 88)
            for x in (x1 - 10, x2):
                if x < -10 or x > w:
                    continue
                q.fillRect(x, 25, 10, 64, QColor("#bea8ff"))
                q.fillRect(x + 4, 50, 2, 15, QColor("#382460"))
        x = self.x(self.pos)
        if 10 <= x <= w - 10:
            q.setPen(QPen(QColor("#ffffff"), 2))
            q.drawLine(x, 20, x, 96)
            q.setBrush(QColor("#ffffff"))
            q.drawPolygon(QPolygonF([QPointF(x - 4, 20), QPointF(x + 4, 20), QPointF(x, 26)]))
        q.end()

    def hit(self, x, y):
        if self.editable and self.part and y > self.height() * 0.23:
            if abs(x - self.x(self.a) + 5) < 8:
                return "a"
            if abs(x - self.x(self.b) - 5) < 8:
                return "b"
        return "pos"

    def mousePressEvent(self, e):
        self.drag = self.hit(e.position().x(), e.position().y())
        self.mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        self.drag = ""

    def mouseMoveEvent(self, e):
        x = e.position().x()
        v = self.ms(x)
        self.setCursor(
            Qt.SizeHorCursor if self.hit(x, e.position().y()) != "pos" else Qt.PointingHandCursor
        )
        if self.drag == "pos":
            self.seek.emit(v)
        elif self.drag == "a":
            self.cut.emit(max(0, min(self.b - 500, self.ms(x + 5))), self.b, 0)
        elif self.drag == "b":
            self.cut.emit(self.a, min(self.total, max(self.a + 500, self.ms(x - 5))), 1)

    def wheelEvent(self, e):
        anchor = self.ms(e.position().x())
        f = (anchor - self.left) / self.span
        self.zoom(0.7 if e.angleDelta().y() > 0 else 1 / 0.7, anchor)
        self.left = max(0, min(self.total - self.span, int(anchor - self.span * f)))
        self.update()
