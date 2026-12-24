"""Render the same globally positioned subtitle layer for preview and MP4."""

import math
import re
from fractions import Fraction

import av
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QGuiApplication,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QTextLayout,
    QTextOption,
)

from shengying.domain.layout import Cue


def still_args(path, seconds):
    # FFmpeg applies the same display rotation as the final video encoder.
    return [
        "-nostdin",
        "-v",
        "error",
        "-ss",
        str(seconds),
        "-threads",
        "3",
        "-i",
        str(path),
        "-map",
        "0:v:0",
        "-frames:v",
        "1",
        "-an",
        "-vcodec",
        "bmp",
        "-f",
        "image2pipe",
        "pipe:1",
    ]


def read_cues(path):
    def ms(value):
        h, m, s, fraction = map(int, re.split(r"[:,.]", value))
        return ((h * 60 + m) * 60 + s) * 1000 + fraction

    result = []
    for block in re.split(r"\n\s*\n", path.read_text("utf-8-sig").strip()):
        rows = block.splitlines()
        if len(rows) < 3:
            continue
        start, end = map(ms, rows[1].split("-->"))
        text = tuple(s.strip() for s in rows[2:] if s.strip())
        if text and end > start:
            result.append(Cue(start, end, text))
    if not result:
        raise ValueError("没有可用于预览的字幕")
    return result


def _paths(text, size, width, english):
    font = QFont()
    font.setFamilies(
        ["Segoe UI", "Arial"]
        if english
        else ["Noto Sans SC Medium", "Microsoft YaHei UI", "Microsoft YaHei"]
    )
    font.setPixelSize(size)
    font.setHintingPreference(QFont.PreferNoHinting)
    # A slightly smaller single line is preferable to a lone word on a new line.
    advance = QFontMetricsF(font).horizontalAdvance(text)
    if width < advance < 1.12 * width:
        font.setPixelSize(max(1, int(size * width / advance)))
    elif advance > width:
        count = math.ceil(advance / width)
        width = min(width, advance / count + size * (1.65 if english else 1.1))
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    # QTextLine offsets refer to UTF-16 code units.
    encoded = text.encode("utf-16-le")
    layout.beginLayout()
    paths = []
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        a = line.textStart() * 2
        row = encoded[a : a + line.textLength() * 2].decode("utf-16-le").strip()
        path = QPainterPath()
        path.setFillRule(Qt.WindingFill)
        path.addText(QPointF(), font, row)
        if not path.isEmpty():
            paths.append(path)
    layout.endLayout()
    return paths


def render_caption(geo, layout, cue, bilingual):
    """Fit all lines as a group so even wrapped text stays within the chosen area."""
    w, h = geo.width, geo.strip_height
    layer = QImage(w, h, QImage.Format_ARGB32)
    layer.fill(Qt.transparent)
    x = w * layout.x / 100
    safe = min(x, w - x) * 2 - w * 0.06
    unit = min(geo.height, w * 0.80)
    size = max(5, round(unit * (0.044 if bilingual else 0.049) * layout.text_scale / 100))
    stroke = max(1.0, size * 0.072)
    spacing = 0.29 * size
    available = max(1, min(h - 3, h * 0.89))
    width = safe
    best = None
    # Reflow before downscaling. A tall stack of short lines wastes space in a narrow band.
    for _ in range(4):
        lines = []
        for index, row in enumerate(cue.text):
            english = bilingual and index > 0
            px = round(size * 0.81) if english else size
            for path in _paths(row, px, max(1, width - 2 * stroke), english):
                lines.append((path, path.boundingRect(), english))
        if not lines:
            return layer, QRectF()
        height = sum(box.height() for _, box, _ in lines) + spacing * (len(lines) - 1)
        widest = max(box.width() for _, box, _ in lines)
        fit = min(1.0, safe / (widest + stroke * 2), available / (height + stroke * 2))
        if not best or fit > best[0]:
            best = fit, lines, widest, height
        if fit >= 0.98 or len(lines) <= len(cue.text) or width * fit >= safe * 0.98:
            break
        width = math.sqrt(width * safe / fit)
    scale, lines, block_w, block_h = best
    with QPainter(layer) as p:
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(x, h / 2)
        p.scale(scale, scale)
        y = -block_h / 2
        for path, box, english in lines:
            shape = path.translated(-box.center().x(), y - box.top())
            p.strokePath(
                shape, QPen(QColor(0, 0, 0, 221), 2 * stroke, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
            )
            p.fillPath(shape, QColor("#cbe2fd" if english else "#ffffff"))
            y += box.height() + spacing
    bw, bh = (block_w + 2 * stroke) * scale, (block_h + 2 * stroke) * scale
    return layer, QRectF(x - bw / 2, geo.top + (h - bh) / 2, bw, bh)


def write_layer(path, cues, geo, layout, bilingual, progress):
    """One lossless frame per caption change, including empty frames during pauses."""
    # Use the Windows font database even in a windowless worker.
    _app = QGuiApplication.instance() or QGuiApplication(["caption-render"])
    with av.open(str(path), "w", format="matroska") as output:
        stream = output.add_stream("ffv1", rate=25)
        stream.width, stream.height = geo.width, geo.strip_height
        stream.pix_fmt = "bgra"
        stream.codec_context.thread_count = 2
        stream.time_base = stream.codec_context.time_base = Fraction(1, 1000)
        blank = np.zeros((geo.strip_height, geo.width, 4), np.uint8)

        def emit(t, array):
            frame = av.VideoFrame.from_ndarray(array, format="bgra")
            frame.pts, frame.time_base = t, Fraction(1, 1000)
            for packet in stream.encode(frame):
                output.mux(packet)

        if cues[0].start:
            emit(0, blank)
        for i, cue in enumerate(cues):
            layer, _ = render_caption(geo, layout, cue, bilingual)
            data = np.frombuffer(layer.constBits(), np.uint8).reshape(geo.strip_height, geo.width, 4)
            emit(cue.start, data)
            if i + 1 == len(cues) or cue.end < cues[i + 1].start:
                emit(cue.end, blank)
            if i % 25 == 0 or i + 1 == len(cues):
                progress(i + 1, len(cues))
        for packet in stream.encode():
            output.mux(packet)
