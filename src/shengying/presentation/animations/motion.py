"""Stage animation shared by the studio and its offline settings preview."""

import time
from math import cos, exp, pi, sin, tau

import numpy as np
from PySide6.QtCore import QByteArray, QDataStream, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import QWidget

from shengying.presentation.components.task import PHASES
from shengying.presentation.components.theme import font
from shengying.presentation.i18n import ui_text

EFFECTS = ("orb", "fluid")
EFFECT_KEY = "ui/effect"
STAGES = ("extract", "recognize", "translate", "voice", "align", "encode")
TINTS = np.array(
    [(119, 219, 255), (86, 236, 219), (186, 145, 255), (255, 157, 211), (134, 187, 255), (138, 239, 211)]
)
BASIS = np.eye(len(STAGES))


def preference(prefs):
    value = prefs.value(EFFECT_KEY, "fluid")
    return value if value in EFFECTS else "fluid"


def smooth(u):
    u = max(0.0, min(1.0, u))
    return u * u * (3 - 2 * u)


class Motion:
    """Interpolate from the current shape even if a stage gets interrupted."""

    def __init__(self, effect, stage):
        self.t = 1.7
        self.effect = effect
        self.orb = self.from_orb = float(effect == "orb")
        self.stage = stage
        self.weights = self.origin = BASIS[STAGES.index("encode" if stage == "copy" else stage)]
        self.transition = self.fade = 1.0
        self.advance(0.0)

    def set_stage(self, stage):
        if stage == self.stage:
            return
        self.stage = stage
        self.origin = self.weights
        self.transition = 0.0

    def set_effect(self, effect):
        if effect == self.effect:
            return
        self.from_orb = self.orb
        self.effect = effect
        self.fade = 0.0

    def advance(self, dt):
        self.t += dt
        self.transition = min(1.0, self.transition + dt / 0.94)
        self.fade = min(1.0, self.fade + dt / 0.42)
        target = BASIS[STAGES.index("encode" if self.stage == "copy" else self.stage)]
        self.weights = self.origin + (target - self.origin) * smooth(self.transition)
        self.orb = self.from_orb + ((self.effect == "orb") - self.from_orb) * smooth(self.fade)
        self.color = tuple(map(round, self.weights @ TINTS))
        t = self.t
        beat = t * 0.96 % 1.0
        syllable = (
            exp(-(((beat - 0.18) / 0.13) ** 2))
            + 0.72 * exp(-(((beat - 0.45) / 0.12) ** 2))
            + 0.58 * exp(-(((beat - 0.68) / 0.086) ** 2))
        )
        self.wave = 0.18 + 0.82 * (0.7 + 0.3 * sin(t * 3.7)) * min(1.0, syllable)
        self.thought = 0.5 + 0.5 * sin(t * 2.34 + sin(t * 1.2) * 1.8)
        self.pulse = float(
            self.weights
            @ [
                0.6 + 0.35 * sin(4 * t),
                0.5 + 0.5 * cos(t * 3),
                self.thought,
                self.wave,
                0.55 + 0.4 * cos(t * 3.5),
                0.5 + 0.5 * sin(t * 3),
            ]
        )


def polygon(points):
    # Qt reads all coordinates in one pass. No per-vertex Python objects.
    data = len(points).to_bytes(4, "little") + np.asarray(points, dtype="<f8").tobytes()
    stream = QDataStream(QByteArray(data))
    stream.setByteOrder(QDataStream.LittleEndian)
    result = QPolygonF()
    stream >> result
    return result


def color(rgb, alpha=1.0):
    return QColor(*rgb, max(0, min(255, round(255 * alpha))))


def tint(a, b, u):
    return tuple(round(x + (y - x) * u) for x, y in zip(a, b))


def glow(q, x, y, r, rgb, opacity):
    grad = QRadialGradient(QPointF(x, y), r)
    for stop, factor in ((0, 1), (0.46, 0.51), (1, 0)):
        grad.setColorAt(stop, color(rgb, opacity * factor))
    q.fillRect(QRectF(x - r, y - r, 2 * r, 2 * r), grad)


def dots(q, points, rgb, width, alpha):
    pen = QPen(color(rgb, alpha), width)
    pen.setCapStyle(Qt.SquareCap)
    q.setPen(pen)
    q.drawPoints(polygon(points))


def make_sphere():
    rng = np.random.default_rng(520)
    lat = np.linspace(-pi / 2, pi / 2, 69)
    count = np.rint(8 + 156 * np.cos(lat)).astype(int)
    a = np.repeat(lat, count)
    b = np.concatenate([tau * (np.arange(n) + 0.5 * (i % 2)) / n for i, n in enumerate(count)])
    a += rng.uniform(-0.006, 0.006, len(a))
    b += rng.uniform(-0.0045, 0.0045, len(a))
    return np.array([a, b, np.cos(a), rng.random(len(a)), rng.random(len(a))])


SPHERE = make_sphere()
DUST = np.random.default_rng(812).random((4, 730))
PALETTE = [(66, 135, 255), (51, 217, 255), (156, 145, 255), (241, 126, 255), (255, 195, 234)]


def sphere(q, w, h, m):
    t, wave, thought = m.t, m.wave, m.thought
    extract, hear, think, speak, align, merge = m.weights
    radius = min(h * 0.298, w * 0.295) * (
        1 + 0.026 * sin(t * 2.06) + 0.074 * speak * wave - 0.055 * think * thought
    )
    scale = min(1.55, max(0.48, radius / 104))
    glow(q, 0, 0, radius * 1.81, (81, 71, 235), 0.13)
    glow(q, -0.44 * radius, -0.22 * radius, radius, (15, 134, 239), 0.13)
    glow(q, 0.43 * radius, 0.32 * radius, 0.95 * radius, m.color, 0.11 + 0.1 * m.pulse)
    pitch = 0.22 * sin(t * 0.63) + 0.32 * think - 0.18 * align + 0.14
    roll = 0.23 * sin(t * 0.48) - 0.38 * think + 0.17 * extract
    turn = t * 0.39 + 0.38 * sin(t * 0.93) + think * (0.43 * sin(2.1 * t) + 0.27 * sin(1.2 * t))
    amplitude = 0.05 + 0.045 * think + 0.022 * extract - 0.033 * merge - 0.038 * align

    # Warp the same points on a rotating 3D shell, then project and shade by depth.
    base_radius = min(h * 0.298, w * 0.295)
    stride = 3 if base_radius < 42 else 2 if base_radius < 65 else 1
    lat, lon, c, rand, shine = SPHERE[:, ::stride]
    twist = lon + turn + 0.29 * np.sin(2 * lat + t * 0.98) + think * 0.69 * np.sin(3 * lat - t * 1.7)
    a = np.sin(3 * twist + 5 * lat + t * 1.75)
    b = np.cos(2 * twist - 7 * lat + t * 1.22)
    facet = np.sin(4 * lat - 2 * lon + t * 1.43)
    rad = (
        1
        + amplitude * (a * 0.74 + b * 0.52 + facet * 0.26) * c
        + 0.016 * (rand - 0.5)
        + speak * wave * 0.073 * np.sin(17 * lat - 6 * t + 2 * facet)
        + extract * 0.09 * np.sin(t * 3 + lat * 7)
    )
    band = lat + c * (
        (0.036 + 0.066 * think) * a
        + 0.023 * np.sin((lat + 0.2) * 15 + t * 3.3)
        - merge * 0.027 * np.sin(4 * lat + t)
    )
    norm = rad * np.cos(band)
    x, y, z = norm * np.cos(twist), rad * np.sin(band), norm * np.sin(twist)
    scan = hear * np.exp(-(((x - sin(t * 2.4)) * 7) ** 2))
    y += 0.115 * scan * np.sin(12 * lat + 9 * t) + 0.048 * speak * wave * np.cos(12 * x + 4 * t)
    y += (np.rint(y * 11) / 11 - y) * align * smooth(0.5 - 0.5 * cos(3 * t)) * 0.86
    y, z = y * cos(pitch) - z * sin(pitch), y * sin(pitch) + z * cos(pitch)
    k = 4.8 / (5.05 - z)
    x, y = (x * cos(roll) - y * sin(roll)) * k, (x * sin(roll) + y * cos(roll)) * k
    depth = np.clip(0.46 + 0.52 * z, 0, 1)
    hue = 0.45 + 0.23 * x + 0.2 * y + 0.16 * facet + 0.1 * np.sin(2 * lon + 3 * lat + t * 0.61)
    spec = (0.5 + 0.5 * np.sin(lat * 8 + twist * 2 - t * 2.2)) ** 6
    light = (
        (0.12 + 0.76 * depth) * (0.52 + 0.46 * shine + 0.44 * spec + 0.30 * abs(a))
        + 0.65 * scan
        + 0.21 * speak * wave
        + 0.18 * merge * np.exp(-((y * 9) ** 2))
    )
    group = np.clip(hue * 5, 0, 4).astype(int) * 5 + np.clip(light * 5, 0, 4).astype(int)
    points = np.column_stack((x, y)) * radius
    for i, base in enumerate(PALETTE):
        rgb = tint(base, m.color, 0.18)
        for j, alpha in enumerate((0.055, 0.17, 0.38, 0.65, 0.91)):
            subset = points[group == i * 5 + j]
            if len(subset):
                diameter = scale * (1.05 + 0.29 * j) * (1.1 if stride > 1 else 1)
                dots(q, subset, tint(rgb, (239, 248, 255), 0.34 if j == 4 else 0), diameter, alpha)

    phi, v, u, p = DUST
    angle = tau * phi + t * (0.16 + u * 0.24)
    r = radius * (
        1.02 + 0.5 * u * u + 0.22 * think * (1 - thought) + 0.35 * extract * (1 - (p + t * 0.28) % 1)
    )
    dust = np.column_stack(
        (np.cos(angle) * np.sqrt(1 - (2 * v - 1) ** 2) * r, ((2 * v - 1) * 0.89 + np.sin(angle) * 0.18) * r)
    )
    intensity = (0.08 + 0.65 * (0.5 + 0.5 * np.sin(p * 8 + t * 2.9)) ** 4) * (1 - u * 0.76)
    for i in range(4):
        dots(
            q,
            dust[(intensity * 5).astype(int) == i],
            (172, 199, 255),
            scale * (1.2 + i * 0.45),
            0.085 + i * 0.17,
        )
    for i in range(3):
        a = (t * 0.43 + i / 3) % 1
        alpha = (speak * 0.36 + 0.18 * think * thought**3 + merge * 0.22) * (1 - a) ** 2
        if alpha > 0.008:
            r = radius * (0.94 + 0.54 * a)
            q.setPen(QPen(color(m.color, alpha), 0.65 + 1.1 * (1 - a)))
            q.drawEllipse(QPointF(), r, r)
    for i in range(4):
        tilt = 0.27 * sin(0.58 * t + i * 4) + 0.16
        phi = roll + i * 1.15 + sin(0.65 * t + i) * 0.46
        angle = np.linspace(0, 3.4, 75) + t * (0.87 + i * 0.08) + i * 2.3
        r = (1.07 + i * 0.046) * radius
        x, y = r * np.cos(angle), r * np.sin(angle) * tilt
        orbit = polygon(np.column_stack((x * cos(phi) - y * sin(phi), x * sin(phi) + y * cos(phi))))
        grad = QLinearGradient(orbit.first(), orbit.last())
        for pos, alpha in ((0, 0), (0.75, 0.28), (1, 0.8)):
            grad.setColorAt(pos, color(m.color, alpha * (0.19 + 0.7 * think + 0.3 * merge)))
        q.setPen(QPen(QBrush(grad), 0.7))
        q.drawPolyline(orbit)
        pt = orbit.last()
        glow(q, pt.x(), pt.y(), 8 * scale, m.color, 0.57)
        q.setPen(QPen(QColor("#ecfaff"), scale * 2.6))
        q.drawPoint(pt)


RIBBONS = [
    ((45, 137, 255), (120, 101, 248), (229, 87, 241)),
    ((41, 221, 247), (91, 129, 255), (137, 103, 253)),
    ((119, 112, 255), (205, 111, 253), (253, 138, 197)),
    ((239, 89, 215), (89, 178, 249), (108, 221, 252)),
]


def silk(q, w, h, m):
    t, wave, thought = m.t, m.wave, m.thought
    extract, hear, think, speak, align, merge = m.weights
    H, W = min(h * 0.37, w * 0.266), min(w * 0.498, h * 1.31)
    time = 1.19 * t + 0.33 * sin(0.92 * t) + 0.14 * sin(2.41 * t)
    joined = 0.5 + 0.5 * sin(2.55 * t)
    opacity = 1 - m.orb
    q.setOpacity(opacity)
    glow(q, -W * 0.32, -H * 0.07, H * 1.15, (30, 91, 232), 0.15)
    glow(q, W * 0.22, H * 0.04, H * 1.15, m.color, 0.12 + 0.075 * m.pulse)
    n, count = (115, 21) if w > 430 else (83, 15)
    s = np.linspace(0, 1, n + 1)
    x = 2 * s - 1
    fall = np.sin(pi * s) ** 1.24
    gather = np.exp(-x * x * (1.3 + 2.4 * thought))
    u = np.sin(np.linspace(-pi / 2, pi / 2, count + 1))[:, None]
    xy = np.empty((count + 1, n + 1, 2))
    xy[:, :, 0] = x * W
    for i, (a, b, c) in enumerate(RIBBONS):
        direction = 1 if i % 2 else -1
        phase = time * (0.78 + i * 0.077) * direction + i * 1.36 + think * 0.37 * sin(time * 1.7)
        left, mid, right = tint(a, m.color, 0.11), tint(b, m.color, 0.2), tint(c, m.color, 0.15)
        ink = QLinearGradient(-W, 0, W, 0)
        for pos, rgb, alpha in (
            (0, left, 0),
            (0.12, left, 0.6),
            (0.26, left, 1),
            (0.51, mid, 1),
            (0.77, right, 1),
            (0.93, right, 0.57),
            (1, right, 0),
        ):
            ink.setColorAt(pos, color(rgb, alpha))
        y = (
            0.36 * np.sin(x * 4.8 + phase)
            + 0.22 * np.sin(7.6 * x - phase * 0.82 + i)
            + 0.12 * np.sin(x * 9.23 + phase * 0.56)
        )
        y += think * (0.17 * np.sin(2.1 * x + phase) * gather + 0.19 * np.sin(x * 11 + time) * thought)
        y += speak * wave * 0.36 * np.sin(x * 10.8 + time * 2) * np.cos(x * 2.7 + i * 0.6)
        y += hear * 0.21 * np.sin(28 * x - 1.6 * time) * np.exp(-(((x - sin(t * 2.4)) * 0.87) ** 2))
        y += extract * 0.15 * np.sin(13 * x + time * 2 * direction)
        y += (
            align
            * 0.92
            * (direction * 0.29 * np.sin(x * 6 + time) * (0.17 + 0.76 * joined) + 0.1 * (i - 1.5) - y)
        )
        y += (
            merge
            * 0.87
            * (0.22 * np.sin(6 * x + time) + 0.31 * np.sin(3 * x - time) * (0.5 + 0.5 * joined) - y)
        )
        spread = (
            0.115
            + 0.21 * np.cos(x * 3.47 - phase * 0.54)
            + 0.148 * np.cos(x * 5.1 + phase * 0.72 + i * 0.46)
        )
        spread *= 1 + 0.34 * think + 0.5 * speak * wave - 0.48 * align - 0.39 * merge
        ripple = 0.16 * np.sin(time * 0.66 + i * 0.54 + 4.2 * x)
        height = (
            y
            + spread * u
            + ripple * np.cos(u * pi * 0.5)
            + 0.034 * np.sin(7 * s + time + u * 4.3 + i * 1.32)
        )
        xy[:, :, 1] = np.tanh(height * H * fall / (h * 0.45)) * h * 0.432
        brush = QBrush(ink)
        q.setOpacity(0.045 * opacity)
        q.setPen(Qt.NoPen)
        q.setBrush(brush)
        q.drawPolygon(polygon(np.concatenate((xy[-1], xy[0, ::-1]))))
        q.setBrush(Qt.NoBrush)
        lines = [polygon(pts) for pts in xy]
        for k, line in enumerate(lines):
            edge = abs(u[k, 0]) ** 9
            q.setOpacity(opacity * (0.089 + 0.15 * edge + 0.049 * sin(3 * k / count + i + 0.3 * time)))
            q.setPen(QPen(brush, 0.63 + 0.28 * edge))
            q.drawPolyline(line)
        for line, width, alpha in (
            (lines[-1], 1.35, 0.56),
            (lines[-1], 3.6, 0.098),
            (lines[0], 0.78, 0.34),
        ):
            q.setOpacity(alpha * opacity)
            q.setPen(QPen(brush, width))
            q.drawPolyline(line)
        head = (t * 0.35 + 0.24 * i) % 1
        pos = head if direction == 1 else 1 - head
        px, py = xy[-1, int(pos * n)]
        gleam = QLinearGradient(px - W * 0.35, 0, px + W * 0.35, 0)
        for k in (0, 0.5, 1):
            gleam.setColorAt(k, color((218, 235, 255), 0.96 if k == 0.5 else 0))
        q.setOpacity(0.87 * sin(pos * pi) * opacity)
        q.setPen(QPen(QBrush(gleam), 1.25))
        q.drawPolyline(lines[-1])
        q.setOpacity(opacity)
        glow(q, px, py, H * 0.22, m.color, 0.41 * sin(pos * pi))
        k = np.arange(88)
        v = (k * 0.754877 + time * 0.104 * direction) % 1
        dust = xy[((np.sin(k * 8.2 + 0.51 * t) + 1) * count / 2).astype(int), (v * n).astype(int)]
        dust[:, 1] += H * 0.29 * np.sin(1.21 * t + 4.7 * k)
        alpha = (0.5 + 0.5 * np.sin(k * 4 + t * 1.62)) ** 3 * np.sin(v * pi)
        for j in range(3):
            dots(q, dust[(alpha * 3).astype(int) == j], m.color, 0.8 + j * 0.47, 0.06 + 0.22 * j)


def signals(q, w, h, m):
    extract, hear, think, speak, align, merge = m.weights
    r, t = min(h * 0.298, w * 0.295), m.t
    gain = (0.68 + 0.23 * m.orb) * (extract + hear + speak + align + 0.17 * merge + 0.05 * think)
    for sign in (-1, 1):
        for i in range(1, 50, 1 if w > 480 else 2):
            u = i / 50
            x = sign * u * w * 0.5
            env = sin(u * pi) * smooth((abs(x) / r - 0.52) / 0.39)
            if env <= 0:
                continue
            head = (t * 0.71) % 1
            pulse = (
                exp(-(((u - 1 + head) * 7) ** 2)) * (extract + hear) + exp(-(((u - head) * 6) ** 2)) * speak
            )
            amp = (
                0.04
                + 0.3 * abs(sin(29 * u + t * 5 + sign) * cos(17 * u - t * 4.3))
                + (0.5 + 0.18 * sin(43 * u + 0.2 * t)) * pulse
                + 0.44 * m.wave * speak
            )
            bar = (0.06 + 0.58 * abs(sin(i * 3.56 + cos(i * 9) + t * 2.7))) * r * 0.39 * env * amp
            length = (1 - align) * bar + align * r * 0.068 * (0.45 + 0.5 * cos(u * 48 + t)) * env
            ink = color(m.color, gain * env * (0.53 + 0.62 * pulse))
            q.fillRect(QRectF(x, -length, max(0.9, w / 485), 2 * length + 1), ink)
    if hear > 0.01:
        x = sin(t * 2.4) * r
        grad = QLinearGradient(x, -r, x, r)
        for v in (0, 0.5, 1):
            grad.setColorAt(v, color(m.color, 0.65 * hear if v == 0.5 else 0))
        q.fillRect(QRectF(x, -r, 1.35, 2 * r), grad)
        glow(q, x, 0, r * 0.54, m.color, 0.23 * hear)


def render(w, h, scale, m):
    # A small offscreen raster keeps both modes independent of the inference GPU.
    image = QImage(round(w * scale), round(h * scale), QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    with QPainter(image) as q:
        q.scale(scale, scale)
        q.setRenderHint(QPainter.Antialiasing)
        q.setCompositionMode(QPainter.CompositionMode_Plus)
        u, v, p, f = DUST[:, :156]
        xy = np.column_stack(
            (((u + m.t * 0.005 * (p - 0.5)) % 1) * w, v * h * 0.9 + np.sin(p * 9 + m.t * 0.52) * h * 0.04)
        )
        brightness = (
            (0.2 + 0.8 * (0.5 + 0.5 * np.sin(m.t * 1.6 + p * 26)) ** 3) * np.sin(u * pi) * np.sin(v * pi)
        )
        for i in range(3):
            dots(q, xy[(brightness * 3).astype(int) == i], m.color, 0.8 + i * 0.35, 0.1 + i * 0.22)
        q.translate(w * 0.5, h * 0.44)
        signals(q, w, h, m)
        if m.orb > 0:
            q.setOpacity(m.orb)
            sphere(q, w, h, m)
            q.setOpacity(1)
        if m.orb < 1:
            silk(q, w, h, m)
    return image


class MotionCard(QWidget):
    frameChanged = Signal()

    def __init__(self, effect, preview=False):
        super().__init__()
        self.preview = preview
        self.active = preview
        self.waiting = False
        self.obscured = False
        self.previous = None
        self.motion = Motion(effect, "translate")
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.animate)
        self.last = time.monotonic()
        self.cached = None
        self.title = PHASES[self.motion.stage]
        self.detail = ""
        self.setMinimumHeight(130 if preview else 68)

    def setActive(self, active, initial="extract"):
        self.active = active
        self.waiting = False
        self.motion = Motion(self.motion.effect, initial if active else "translate")
        self.previous = None
        self.setStage(initial if active else "translate")
        self.syncTimer()

    def setStage(self, stage, detail="", waiting=False):
        if stage != self.motion.stage and not (waiting or self.waiting):
            if self.previous is None or self.motion.transition > 0.15:
                self.previous = (self.title, self.detail)
        elif self.waiting != waiting:
            self.previous = None
        self.motion.set_stage(stage)
        self.title = ui_text("stage.wait") if waiting else PHASES[stage]
        self.detail = detail.split("·")[0].strip() if "/" in detail and not waiting else ""
        self.setAccessibleName(self.title if self.active else ui_text("source.voice"))
        if self.waiting != waiting:
            self.waiting = waiting
            self.syncTimer()
        self.update()

    def setEffect(self, effect):
        if not self.active or not self.isVisible():
            self.motion = Motion(effect, self.motion.stage)
        else:
            self.motion.set_effect(effect)
        self.cached = None
        self.update()

    def syncTimer(self):
        if self.active and not self.obscured and self.isVisible() and not self.window().isMinimized():
            self.last = time.monotonic()
            self.timer.start(100 if self.waiting else 33)
        else:
            self.timer.stop()

    def showEvent(self, event):
        super().showEvent(event)
        self.syncTimer()

    def hideEvent(self, event):
        self.timer.stop()
        super().hideEvent(event)

    def animate(self):
        now = time.monotonic()
        dt = min(0.15, now - self.last)
        self.last = now
        self.motion.advance(dt * (0.16 if self.waiting else 1.0))
        if self.motion.transition >= 0.5:
            self.previous = None
        self.update()
        self.frameChanged.emit()

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        m = self.motion
        scale = min(1.75, max(1.25, self.devicePixelRatioF()))
        with QPainter(self) as q:
            q.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
            rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
            path = QPainterPath()
            path.addRoundedRect(rect, 12, 12)
            q.setClipPath(path)
            q.fillRect(rect, QColor("#0c0e1c"))
            glow(q, w * 0.5, h * 0.46, min(w * 0.8, h * 0.85), (60, 55, 118), 0.16)
            if self.active:
                area = QRectF(0, 0, w, h)
                if not self.preview and h < 192:
                    area = QRectF(0, -4, w, h - 10)
                art = render(area.width(), area.height(), scale, m)
            else:
                area = QRectF(w * 0.34, -h * 0.12, w * 0.72, h * 1.39)
                key = (w, h, m.effect, scale)
                if self.cached is None or self.cached[0] != key:
                    self.cached = (key, render(area.width(), area.height(), scale, m))
                art = self.cached[1]
            q.setCompositionMode(QPainter.CompositionMode_Plus)
            glowmap = art.scaled(
                max(8, round(area.width() / 8)),
                max(8, round(area.height() / 8)),
                Qt.IgnoreAspectRatio,
                Qt.SmoothTransformation,
            )
            q.setOpacity(0.42 if self.waiting else 0.67)
            q.drawImage(area, glowmap)
            q.setOpacity(0.58 if self.waiting else 1.0)
            q.drawImage(area, art)
            q.setOpacity(1)
            q.setCompositionMode(QPainter.CompositionMode_SourceOver)
            if not self.active:
                shade = QLinearGradient(0, 0, w * 0.68, 0)
                shade.setColorAt(0, QColor("#29243e"))
                shade.setColorAt(0.48, QColor(41, 36, 62, 234))
                shade.setColorAt(1, QColor(41, 36, 62, 0))
                q.fillRect(rect, shade)
                q.setPen(QColor("#f1eeff"))
                q.setFont(font(16, True))
                q.drawText(15, h // 2 - 3, ui_text("source.voice"))
                q.setPen(QColor("#c0b6dc"))
                q.setFont(font(13))
                q.drawText(16, h // 2 + 20, "Qwen3-TTS")
            else:
                if self.previous:
                    # Make room for the incoming label without superimposing glyphs.
                    progress = m.transition * 2
                    q.setOpacity(1 - smooth(progress / 0.46))
                    self.caption(q, w, h, *self.previous, -5 * progress)
                    q.setOpacity(smooth((progress - 0.32) / 0.68))
                    self.caption(q, w, h, self.title, self.detail, 6 * (1 - progress))
                    q.setOpacity(1)
                else:
                    self.caption(q, w, h, self.title, self.detail, 0)
            q.setPen(QPen(color(m.color, 0.23), 1))
            q.drawPath(path)

    def caption(self, q, w, h, title, detail, dy):
        y = h - min(30, max(18, h * 0.11)) + dy
        q.setFont(font(15 if self.preview else 14, True))
        tw = q.fontMetrics().horizontalAdvance(title)
        titleFont = q.font()
        q.setFont(font(12, mono=True))
        dw = q.fontMetrics().horizontalAdvance(detail)
        if dw + tw + 38 > w:
            dw = 0
        x = (w - tw - (dw + 22 if dw else 0)) / 2
        if dw:
            q.setPen(QColor("#49465f"))
            q.drawLine(QPointF(x + tw + 11, y - 7), QPointF(x + tw + 11, y + 7))
            q.setPen(QColor("#bfc2dc"))
            q.drawText(QRectF(x + tw + 22, y - 12, dw + 1, 24), Qt.AlignCenter, detail)
        q.setFont(titleFont)
        q.setPen(QColor("#ffca84" if self.waiting else "#eeecff"))
        q.drawText(QRectF(x, y - 12, tw + 1, 24), Qt.AlignCenter, title)
