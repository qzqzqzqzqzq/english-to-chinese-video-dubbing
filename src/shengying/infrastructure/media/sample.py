"""Build a local example from vector artwork and an installed Windows English voice."""

import math
import os
import subprocess
import tempfile
from pathlib import Path

import imageio_ffmpeg
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from shengying.paths import ROOT

SAMPLE = ROOT / ".dub" / "demo" / "Wave interference.mp4"
SCRIPT = [
    "What happens when two waves meet?",
    "At every point, we add their heights together.",
    "When both peaks line up, the new wave is twice as tall.",
    "Now move one wave by half a cycle.",
    "The peaks meet the valleys, and the waves cancel out.",
]


def draw_slide(filename):
    image = QImage(1600, 900, QImage.Format_RGB32)
    with QPainter(image) as p:
        p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
        bg = QLinearGradient(0, 0, 1600, 900)
        bg.setColorAt(0, QColor("#101938"))
        bg.setColorAt(1, QColor("#051421"))
        p.fillRect(image.rect(), bg)
        light = QRadialGradient(1170, 320, 820)
        light.setColorAt(0, QColor("#174161"))
        light.setColorAt(1, QColor(11, 26, 50, 0))
        p.fillRect(image.rect(), light)

        def label(x, y, text, size, color, weight=QFont.Normal):
            font = QFont("Segoe UI")
            font.setPixelSize(size)
            font.setWeight(weight)
            p.setFont(font)
            p.setPen(QColor(color))
            p.drawText(x, y, text)

        label(98, 103, "ACOUSTICS     /     02", 26, "#7ee6db", QFont.DemiBold)
        label(1416, 102, "02 / 05", 23, "#a5bad1")
        label(90, 342, "When waves", 82, "#eff5ff", QFont.DemiBold)
        label(90, 431, "meet", 82, "#eff5ff", QFont.DemiBold)
        label(99, 524, "The principle of superposition", 32, "#aec4dd")
        label(98, 627, "y  =  y₁  +  y₂", 42, "#7ee6db", QFont.Medium)
        p.setPen(QPen(QColor(185, 226, 255, 35), 1.6))
        for x in range(730, 1500, 77):
            p.drawLine(x, 185, x, 690)
        for y in range(196, 700, 60):
            p.drawLine(700, y, 1500, y)

        for i, color in enumerate(("#75e7db", "#bfadff", "#ffd18a")):
            mid = 256 + i * 180
            p.setPen(QPen(QColor(176, 214, 241, 110), 1.5))
            p.drawLine(700, mid, 1500, mid)
            path = QPainterPath()
            for x in range(690, 1511, 2):
                t = (x - 690) / 820
                envelope = math.sin(math.pi * t) ** 1.6
                a = 67 * math.sin(math.tau * 3.7 * t)
                b = 64 * math.sin(math.tau * 3.7 * t + 1.27)
                point = QPointF(x, mid - envelope * (a, b, a + b)[i])
                if x == 690:
                    path.moveTo(point)
                else:
                    path.lineTo(point)
            for width, alpha in ((22, 10), (12, 26), (6, 255)):
                ink = QColor(color)
                ink.setAlpha(alpha)
                p.setPen(QPen(ink, width, Qt.SolidLine, Qt.RoundCap))
                p.drawPath(path)
            label(622, mid + 9, ("y₁", "y₂", "y")[i], 34, color, QFont.Medium)
        fade = QLinearGradient(0, 690, 0, 900)
        fade.setColorAt(0, QColor(4, 9, 26, 0))
        fade.setColorAt(1, QColor(4, 9, 26, 200))
        p.fillRect(QRectF(0, 690, 1600, 210), fade)
    if not image.save(str(filename)):
        raise OSError(filename)


def sample_video():
    if SAMPLE.is_file():
        return SAMPLE
    _app = QGuiApplication.instance() or QGuiApplication([])
    SAMPLE.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=SAMPLE.parent) as folder:
        temp = Path(folder)
        draw_slide(temp / "slide.png")
        # SAPI runs locally. No recorded speaker, account or API credentials are needed.
        script = """
$ErrorActionPreference = 'Stop'
$voice = New-Object -ComObject SAPI.SpVoice
$english = $voice.GetVoices('Language=409')
if ($english.Count -eq 0) { throw 'Install a Windows English (US) speech voice first.' }
$voice.Voice = $english.Item(0)
$voice.Rate = 0
$stream = New-Object -ComObject SAPI.SpFileStream
$stream.Open($env:SAMPLE_WAV, 3, $false)
try {
    $voice.AudioOutputStream = $stream
    [void]$voice.Speak($env:SAMPLE_TEXT)
} finally { $stream.Close() }
"""
        speech = temp / "english.wav"
        subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
            env=dict(os.environ, SAMPLE_WAV=str(speech), SAMPLE_TEXT=" ".join(SCRIPT)),
            check=True,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        movie = temp / "example.mp4"
        subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(),
                "-v",
                "error",
                "-nostdin",
                "-loop",
                "1",
                "-framerate",
                "25",
                "-i",
                str(temp / "slide.png"),
                "-i",
                str(speech),
                "-af",
                "apad=whole_dur=25",
                "-shortest",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-tune",
                "stillimage",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-movflags",
                "+faststart",
                str(movie),
            ],
            check=True,
        )
        movie.rename(SAMPLE)
    return SAMPLE
