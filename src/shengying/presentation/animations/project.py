"""Lightweight, locally drawn illustrations for project dialogs."""

from math import cos, pi, sin
from time import monotonic

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient
from PySide6.QtWidgets import QWidget

from shengying.presentation.components.buttons import Button


def gradient(x1, y1, x2, y2, *colors):
    g = QLinearGradient(x1, y1, x2, y2)
    for i, c in enumerate(colors):
        g.setColorAt(i / (len(colors) - 1), QColor(c))
    return g


def glow(p, x, y, r, color):
    g = QRadialGradient(x, y, r)
    g.setColorAt(0, QColor(color))
    g.setColorAt(1, Qt.transparent)
    p.fillRect(QRectF(x - r, y - r, 2 * r, 2 * r), g)


def sparkle(p, x, y, r, c):
    p.save()
    p.translate(x, y)
    p.scale(r * 0.8, r)
    shape = QPainterPath(QPointF(0, -1))
    shape.quadTo(0.07, -0.08, 1, 0)
    shape.quadTo(0.07, 0.08, 0, 1)
    shape.quadTo(-0.07, 0.08, -1, 0)
    shape.quadTo(-0.07, -0.08, 0, -1)
    p.fillPath(shape, QColor(c))
    p.restore()


def starPath(angle, depth=0):
    # Project two rings of rounded points sharing the same vertical rotation axis.
    points = []
    for i in range(10):
        a = i * pi / 5 - pi / 2
        r = 26 if i % 2 else 49
        x = r * cos(a)
        perspective = 275 / (275 + x * sin(angle) + depth * cos(angle))
        points.append(QPointF(x * cos(angle) - depth * sin(angle), r * sin(a)) * perspective)
    path = QPainterPath((points[0] + points[-1]) * 0.5)
    for i, q in enumerate(points):
        f = 0.14 if i % 2 else 0.21
        path.lineTo(q * (1 - f) + points[i - 1] * f)
        path.quadTo(q, q * (1 - f) + points[(i + 1) % 10] * f)
    path.closeSubpath()
    return path


class Action(Button):
    """Use the same hover and press curves as the rest of the workbench."""

    def __init__(self, text, symbol, kind="normal"):
        super().__init__(text, kind)
        self.symbol = symbol
        self.setProperty("gold", symbol == "star" and kind == "save")
        self.spin = QTimer(self, interval=30)
        self.spin.timeout.connect(self.update)

    def symbolWidth(self):
        return 18

    def busy(self, on):
        self.setDisabled(on)
        if on:
            self.spin.start()
        else:
            self.spin.stop()
        self.update()

    def drawSymbol(self, p, size, color):
        pen = QPen(color, 1.55, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        h = self.hover
        if self.spin.isActive():
            p.setOpacity(1.0)
            p.rotate(monotonic() * 360)
            p.drawArc(QRectF(-6, -6, 12, 12), 0, 16 * 265)
        elif self.symbol == "star":
            bounce = sin(pi * self.sweep) * h
            p.translate(0, -2 * bounce)
            p.rotate(13 * h - 28 * bounce)
            s = 0.19 + 0.025 * h
            p.scale(s, s)
            if not self.property("gold"):
                color = QColor("#ffd787")
                glow(p, 0, 0, 55, "#46ffac49")
            p.fillPath(starPath(0), color)
        elif self.symbol == "external":
            p.translate(1.6 * h, -1.6 * h)
            p.drawLine(QPointF(-5, 5), QPointF(5, -5))
            p.drawPolyline([QPointF(-4, -5), QPointF(5, -5), QPointF(5, 4)])
        elif self.symbol == "update":
            p.translate(0, -2 * h)
            p.drawLine(QPointF(0, -5), QPointF(0, 7))
            p.drawPolyline([QPointF(-5, 0), QPointF(0, -5), QPointF(5, 0)])
        else:
            p.rotate(100 * h)
            for _ in range(2):
                p.drawArc(QRectF(-6, -6, 12, 12), 20 * 16, 142 * 16)
                p.drawPolyline([QPointF(-6, -6), QPointF(-6, -1.8), QPointF(-2, -2)])
                p.rotate(180)


class Artwork(QWidget):
    """Let Qt paint only visible artwork. Child widgets hold accessible text."""

    def __init__(self, scene):
        super().__init__()
        self.scene = scene
        self.setFixedHeight({"brand": 145, "star": 178, "release": 150}[scene])
        self.timer = QTimer(self, interval=30)
        self.timer.timeout.connect(self.update)
        self.start = monotonic()
        self.burst = None
        self.action = None

    def showEvent(self, event):
        self.start = monotonic()
        self.timer.start()

    def hideEvent(self, event):
        self.timer.stop()

    def celebrate(self):
        self.burst = monotonic()
        self.update()

    def paintEvent(self, event):
        t = monotonic() - self.start
        w, h = self.width(), self.height()
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            clip = QPainterPath()
            brand = self.scene == "brand"
            clip.addRoundedRect(
                QRectF(0, 0, w, h if brand else h + 20), 15 if brand else 18, 15 if brand else 18
            )
            p.setClipPath(clip)
            if brand:
                p.fillRect(self.rect(), gradient(0, 0, w, h, "#302748", "#222542", "#191932"))
                glow(p, w - 98, 45, 145, "#58463fc8")
                self.waves(p, w, h, t)
            elif self.scene == "release":
                p.fillRect(self.rect(), gradient(0, 0, 0, h, "#30294d", "#242438", "#1c1e28"))
                p.translate(w - 122, 73)
                self.release(p, t)
            else:
                p.fillRect(self.rect(), gradient(0, 0, 0, h, "#272336", "#1c1e28"))
                p.translate(w / 2, 94)
                self.star(p, t)

    def waves(self, p, w, h, t):
        # Two slowly drifting fans of curves fade out before reaching the logo.
        p.setBrush(Qt.NoBrush)
        p.translate(0, (h - 134) / 2)
        for j in range(2):
            c = ("#8d7cff", "#83caff") if j else ("#ed9aff", "#b79aff")
            for i in range(18):
                k = i / 17
                bend = sin(t * 1.45 + k * 2.6 + j * pi)
                a = QPainterPath(QPointF(w - 295, 79 + 20 * k))
                y = 67 + 14 * bend
                slope = 26 + 24 * bend + 12 * k
                a.cubicTo(w - 192, 126 - 118 * k + 13 * bend, w - 191, y + slope, w - 133, y)
                a.cubicTo(w - 75, y - slope, w - 57, 151 - 35 * k + 48 * bend, w + 18, 32 + 43 * k)
                p.setOpacity(0.36 + 0.43 * k)
                p.setPen(QPen(gradient(w - 285, 0, w, 0, "#00000000", c[0], c[1]), 0.9))
                p.drawPath(a)
                if i % 6 == 1:
                    u = (0.24 * t + i * 0.26 + j * 0.35) % 1
                    pt = a.pointAtPercent(u)
                    p.setOpacity(sin(u * pi) ** 2)
                    glow(p, pt.x(), pt.y(), 7, "#d6dcdeff")
                    p.setPen(QPen(QColor("#f9f5ff"), 2.4, Qt.SolidLine, Qt.RoundCap))
                    p.drawPoint(pt)

    def release(self, p, t):
        glow(p, 0, -6, 82, "#80544add")
        for i in range(32):
            x = sin(i * 37) * 93
            y = 65 - (i * 54 + t * (12 + i % 7)) % 130
            p.setOpacity((1 - abs(y / 65)) * 0.8)
            sparkle(p, x, y, 1.5 + 2 * (i % 3), "#c9c4ff")
        p.setOpacity(1.0)
        p.setBrush(Qt.NoBrush)
        for i in range(3):
            p.setPen(QPen(QColor(147, 154, 255, 95 - i * 26), 0.85))
            p.drawEllipse(QPointF(0, 37), 45 + i * 14, 11 + i * 4)
        # Three translucent chevrons rise as a single, staggered stack.
        for i in range(3):
            y = 18 - i * 15 + 4 * sin(t * 2.4 - i * 0.68)
            p.save()
            p.translate(0, y)
            path = QPainterPath()
            path.moveTo(-37, 0)
            path.lineTo(-4, -23)
            path.quadTo(0, -26, 4, -23)
            path.lineTo(37, 0)
            path.quadTo(40, 2, 37, 4)
            path.lineTo(24, 12)
            path.lineTo(0, -2)
            path.lineTo(-24, 12)
            path.lineTo(-37, 4)
            path.quadTo(-40, 2, -37, 0)
            p.setPen(QPen(QColor("#9ea1ff"), 1.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(gradient(-31, 0, 31, 0, "#7968eb", "#513ac0", "#7765ee"))
            p.drawPath(path.translated(0, 5))
            p.setPen(QPen(QColor("#e5dfff"), 1.1))
            p.setBrush(gradient(-35, -19, 34, 5, "#ffefff", "#c8b2ff", "#8dafff"))
            p.drawPath(path)
            p.restore()
        glow(p, -19, -26, 18, "#abffffff")
        sparkle(p, -19, -26, 7 + 3 * sin(t * 2.6), "#ffffff")

    def star(self, p, t):
        burst = min(1.0, (monotonic() - self.burst) / 1.1) if self.burst is not None else 1.0
        pulse = sin(pi * burst)
        h = self.action.hover if self.action else 0.0
        glow(p, 0, -4, 87, "#59352a78")
        glow(p, 0, -6, 86, "#6bfc9d41")
        # A pair of inclined orbits. Trails and satellites sit behind the star.
        for i in range(2):
            p.save()
            p.rotate((-15 if i else 12) + 4 * sin(t + i))
            r = 116 - 22 * i
            y = 26 + i * 8
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(gradient(-r, 0, r, 0, "#345f56aa", "#b5f5c88f", "#61587acc"), 0.85))
            p.drawEllipse(QPointF(0, 0), r, y)
            a = t * (1.12 if i else -0.91) + 0.55 + i * 3
            p.setPen(Qt.NoPen)
            for j in range(14):
                k = a + j * 0.024 * (1 if not i else -1)
                point = QPointF(r * cos(k), y * sin(k))
                s = 2.1 - j * 0.14
                p.setBrush(QColor(255, 220, 161, 255 - j * 18))
                p.drawEllipse(point, s, s)
                if j == 0:
                    glow(p, point.x(), point.y(), 11, "#bcffe59c")
            p.restore()
        for i in range(28):
            x = sin(i * 1.65 + 0.2) * (73 + i * 3)
            y = 53 * sin(i * 31.6) + 6 * cos(t + i)
            c = ("#fff3c3", "#cebcff", "#ffca7a")[i % 3]
            p.setOpacity(0.64 + 0.36 * sin(t * 2.5 + i * 13))
            sparkle(p, x, y, (7 if i % 5 == 0 else 2.8) + 1.4 * sin(t * 2 + i), c)
        if burst < 1:
            for i in range(32):
                a = 2 * pi * i / 32 + burst * 0.28
                r = 30 + (118 + 26 * sin(i * 7)) * (1 - (1 - burst) ** 3)
                p.setOpacity(1 - burst)
                sparkle(
                    p,
                    r * cos(a),
                    r * 0.51 * sin(a),
                    pulse * (4 + i % 7),
                    ("#fff3c3", "#cbbaff", "#ffbf68")[i % 3],
                )
        p.setOpacity(1.0)
        p.translate(0, 4 * sin(2.45 * t) - 4 * h)
        p.rotate(-7 + 7 * sin(t * 1.85) + 12 * h + 72 * (1 - (1 - burst) ** 4))
        zoom = 1 + 0.12 * h + 0.21 * pulse
        p.scale(zoom, zoom)
        angle = 0.45 * sin(t * 1.9 + 0.27) + 0.13
        p.setPen(Qt.NoPen)
        p.setBrush(gradient(-20, -35, 19, 48, "#ffe29f", "#ed913a", "#ad4b15"))
        for z in range(11, 0, -2):
            p.drawPath(starPath(angle, z))
        face = starPath(angle)
        p.setPen(QPen(QColor("#fff0ae"), 1.45))
        p.setBrush(gradient(-12, -40, 10, 50, "#fffad7", "#ffdf80", "#ff9b25", "#ffc672"))
        p.drawPath(face)
        p.scale(0.86, 0.86)
        p.setPen(QPen(QColor("#ffe692"), 1.25))
        p.setBrush(gradient(-24, -32, 25, 41, "#fff0ac", "#ffcc52", "#ff9524"))
        p.drawPath(face)
        p.save()
        p.setClipPath(face, Qt.IntersectClip)
        x = 80 * sin(1.8 * t)
        p.fillRect(
            QRectF(-55, -55, 110, 110),
            gradient(x - 27, -30, x + 27, 0, "#00ffffff", "#99ffffec", "#00ffffff"),
        )
        p.restore()
        sparkle(p, -22, -14, 6 + 3 * sin(t * 3), "#ffffec")
