"""Canvas geometry shared by preview and export, in percentages and pixels."""

import math
from dataclasses import dataclass


def clamp(value, low, high):
    return max(low, min(high, value))


@dataclass(frozen=True)
class Layout:
    # Centers and scales are percentages of the output canvas.
    x: float = 50
    y: float = 90
    video_x: float = 50
    video_y: float = 50
    video_scale: float = 100
    text_scale: float = 100
    custom: bool = False

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict):
            raise ValueError("字幕布局无效")
        fields = {"x", "y", "video_x", "video_y", "video_scale", "text_scale", "custom"}
        if set(data) != fields or type(data["custom"]) is not bool:
            raise ValueError("字幕布局字段无效")
        for key in fields - {"custom"}:
            value = data[key]
            if type(value) not in (int, float) or not math.isfinite(value):
                raise ValueError("画面布局无效")
        return cls(
            clamp(data["x"], 8, 92),
            clamp(data["y"], 4, 96),
            clamp(data["video_x"], 0, 100),
            clamp(data["video_y"], 0, 100),
            clamp(data["video_scale"], 25, 200),
            clamp(data["text_scale"], 40, 250),
            data["custom"],
        )

    @classmethod
    def preset(cls, mode, place):
        margin = 10 if mode == 1 else 8
        return cls(y=margin if place else 100 - margin)

    def geometry(self, width, height):
        # Keep output dimensions. Both sides of the padding land on chroma boundaries.
        w, h = width + width % 2, height + height % 2
        scale = self.video_scale / 100
        vh = max(2, 2 * round(h * scale / 2))
        vw = max(2, 2 * round(w * scale / 2))
        left = 2 * round((w * self.video_x / 100 - vw / 2) / 2)
        vtop = 2 * round((h * self.video_y / 100 - vh / 2) / 2)
        y = h * self.y / 100
        # A sparse strip, not a full-resolution movie, holds the subtitle pixels.
        half = max(1, int(min(0.15 * min(w, h) * max(1, self.text_scale / 100), y, h - y)))
        top = int((y - half) // 2) * 2
        return Geometry(w, h, left, vw, vh, top, 2 * half, vtop)


@dataclass(frozen=True)
class Geometry:
    width: int
    height: int
    left: int
    video_width: int
    video_height: int
    top: int
    strip_height: int
    video_top: int = 0


@dataclass(frozen=True)
class Cue:
    start: int
    end: int
    text: tuple

    @property
    def middle(self):
        return (self.start + self.end) // 2

    @property
    def score(self):
        return sum(2 if ord(c) > 127 else 1 for row in self.text for c in row)
