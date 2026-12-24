"""Phase timing and playback-style progress for the desktop studio."""

import math
import time
from collections import deque
from statistics import median

from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QWidget

from shengying.presentation.i18n import ui_text

PHASES = {
    "extract": ui_text("stage.extract"),
    "recognize": ui_text("stage.recognize"),
    "translate": ui_text("stage.translate"),
    "voice": ui_text("stage.voice"),
    "align": ui_text("stage.align"),
    "encode": ui_text("stage.encode"),
    "copy": ui_text("stage.copy"),
}


class Estimate:
    """Use completed work, not wall time spent asleep or awaiting a retry."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.stage = None
        self.finished = False
        self.deadline = None
        self.rates = deque(maxlen=16)
        self.last = None
        self.speed = None

    def record(self, stage, fraction, now):
        if self.stage != stage or (self.last and fraction < self.last[0]):
            self.reset()
            self.stage = stage
        self.finished = fraction >= 1
        if self.finished:
            self.deadline = None
            return
        if not self.last or fraction == 0:
            self.last = (fraction, now)
            return
        delta = fraction - self.last[0]
        seconds = now - self.last[1]
        if delta <= 0 or seconds < 1:
            return
        self.last = (fraction, now)
        rate = seconds / delta
        if len(self.rates) >= 3 and seconds > 120 and rate > 5 * median(self.rates):
            # Discard a single long gap (e.g. a closed laptop).
            self.deadline = None
            return
        self.rates.append(rate)
        trend = median(self.rates)
        self.speed = trend if self.speed is None else 0.75 * self.speed + 0.25 * trend
        if stage != "voice" or len(self.rates) >= 3:
            self.deadline = now + self.speed * (1 - fraction)

    def text(self, now):
        if self.finished or self.stage not in ("voice", "recognize", "translate", "align", "encode"):
            return ""
        if self.deadline is None:
            return "估算中…" if self.stage == "voice" else ""
        seconds = math.ceil(self.deadline - now)
        if seconds <= 0:
            return "更新估时…"
        label = {
            "voice": ui_text("player.audio"),
            "recognize": "识别",
            "translate": "翻译",
            "align": "对齐",
            "encode": ui_text("action.export"),
        }[self.stage]
        span = (
            f"{seconds // 60:02}:{seconds % 60:02}"
            if seconds < 3600
            else f"{seconds // 3600}:{seconds // 60 % 60:02}:{seconds % 60:02}"
        )
        return f"{label}约剩  {span}"


class Track(QWidget):
    """A moving reflection indicates activity without inventing progress."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(12)
        self.setMinimumWidth(106)
        self.setMaximumWidth(245)
        self.progress = self.origin = 0.0
        self.motion = None
        self.started = None
        self.duration = 0.0
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.setInterval(17)
        self.timer.timeout.connect(self.update)

    def displayed(self, now):
        if not self.duration:
            return self.progress
        f = max(0.0, min(1.0, (now - self.started) / self.duration))
        # Keep the leading edge within the range actually reported by the job.
        eased = f * f * (3 - 2 * f)
        return self.origin + (self.progress - self.origin) * eased

    def setValue(self, n, reset=False):
        n = max(0, min(100, n))
        if n == self.progress and not reset:
            return
        now = time.monotonic()
        if not self.timer.isActive() or n <= self.progress or n >= 100 or reset:
            self.duration = 0.0
            self.origin = n
        else:
            self.origin = self.displayed(now)
            interval = now - self.started if self.started is not None else 0.35
            self.duration = max(0.14, min(3.6, interval * 0.92))
        self.started = now
        self.progress = n
        self.setAccessibleName(f"进度 {int(self.progress)}%")
        self.update()

    def active(self, running):
        if running:
            self.timer.start()
        else:
            self.timer.stop()
            self.duration = 0.0
            self.started = None
        self.update()

    def paintEvent(self, event):
        q = QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        q.setPen(Qt.NoPen)
        w = self.width()
        q.setBrush(QColor("#363847"))
        q.drawRoundedRect(QRectF(0, 3, w, 6), 3, 3)
        active = self.timer.isActive()
        t = time.monotonic()
        end = w * self.displayed(t) / 100
        if end > 0:
            fill = QLinearGradient(0, 0, end if self.motion else w, 0)
            fill.setColorAt(0, QColor("#9b82ff"))
            if self.motion:
                fill.setColorAt(1, QColor(*self.motion.color))
            else:
                fill.setColorAt(0.65, QColor("#ccb0ff"))
                fill.setColorAt(1, QColor("#89d8f5"))
            q.setBrush(fill)
            q.drawRoundedRect(QRectF(0, 3, end, 6), 3, 3)
        if active:
            x = (w + 70) * (t % 2.8) / 2.8 - 35
            gleam = QLinearGradient(x - 34, 0, x + 34, 0)
            for pos, opacity in [(0, 0), (0.5, 80), (1, 0)]:
                gleam.setColorAt(pos, QColor(225, 220, 255, opacity))
            q.setBrush(gleam)
            q.drawRoundedRect(QRectF(0, 3, w, 6), 3, 3)
            cx = min(w - 4, max(4, end))
            pulse = self.motion.pulse if self.motion else (1 + math.sin(t * 3.6)) * 0.5
            rgb = self.motion.color if self.motion else (177, 145, 255)
            q.setBrush(QColor(*rgb, round(44 + 40 * pulse)))
            q.drawEllipse(QRectF(cx - 6, 0, 12, 12))
            q.setBrush(QColor(235, 226, 255, round(195 + 60 * pulse)))
            q.drawEllipse(QRectF(cx - 4, 2, 8, 8))
        q.end()
