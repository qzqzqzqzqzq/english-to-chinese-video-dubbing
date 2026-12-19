"""Render the same globally positioned subtitle layer for preview and MP4."""
from dataclasses import dataclass
from fractions import Fraction
import math
import re

import av
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QFont, QFontMetricsF, QGuiApplication, QImage, QPainter,
                           QPainterPath, QPen, QTextLayout, QTextOption)


def still_args(path, seconds):
    # FFmpeg applies the same display rotation as the final video encoder.
    return ['-nostdin','-v','error','-ss',str(seconds),'-threads','3','-i',str(path),
            '-map','0:v:0','-frames:v','1','-an','-vcodec','bmp','-f','image2pipe','pipe:1']


def clamp(value, low, high):
    return max(low, min(high, value))


@dataclass(frozen=True)
class Layout:
    # x is a percentage of the canvas. y is relative to the active subtitle area.
    x: float = 50
    y: float = 90
    gap: int = 0

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict):
            raise ValueError("字幕布局无效")
        x, y, gap = (data.get(k) for k in ("x", "y", "gap"))
        if not all(type(n) in (int, float) and math.isfinite(n) for n in (x, y, gap)):
            raise ValueError("字幕位置无效")
        if type(gap) is not int or (gap and not 8 <= gap <= 32):
            raise ValueError("字幕区域高度无效")
        low = 30 if gap else 4
        return cls(clamp(x, 15, 85), clamp(y, low, 100-low), gap)

    @classmethod
    def preset(cls, mode, place):
        margin = 10 if mode == 1 else 8
        return cls(y=margin if place else 100-margin)

    def geometry(self, width, height):
        # Keep output dimensions. Both sides of the padding land on chroma boundaries.
        w, h = width + width % 2, height + height % 2
        vh = max(2, 2*round(h*(100-self.gap)/200))
        vw = min(w, max(2, 2*round(w*vh/(2*h))))
        left = ((w-vw)//4)*2
        start = vh if self.gap else 0
        y = start + (h-start)*self.y/100
        # A sparse strip, not a full-resolution movie, holds the subtitle pixels.
        half = max(1, int(min(.15*min(w,h), y-start, h-y)))
        top = int((y-half)//2)*2
        return Geometry(w, h, left, vw, vh, top, 2*half)


@dataclass(frozen=True)
class Geometry:
    width: int
    height: int
    left: int
    video_width: int
    video_height: int
    top: int
    strip_height: int

    def filters(self):
        video = f'pad={self.width}:{self.height}:0:0:black'
        if self.video_height != self.height:
            # Reverse the small SAR adjustment made by scale when rounding to even pixels.
            video += (f',scale={self.video_width}:{self.video_height}:flags=lanczos,'
                      f'pad={self.width}:{self.height}:{self.left}:0:black,'
                      f'setsar=sar*{self.video_width*self.height}/{self.width*self.video_height}:max=65535')
        return (f'[0:v:0]{video}[picture];'
                f'[picture][2:v:0]overlay=x=0:y={self.top}:eof_action=repeat:format=yuv420[out]')


@dataclass(frozen=True)
class Cue:
    start: int
    end: int
    text: tuple

    @property
    def middle(self):
        return (self.start+self.end)//2

    @property
    def score(self):
        return sum(2 if ord(c)>127 else 1 for row in self.text for c in row)


def read_cues(path):
    def ms(value):
        h, m, s, fraction = map(int, re.split(r'[:,.]', value))
        return ((h*60+m)*60+s)*1000+fraction

    result = []
    for block in re.split(r'\n\s*\n', path.read_text('utf-8-sig').strip()):
        rows = block.splitlines()
        if len(rows) < 3:
            continue
        start, end = map(ms, rows[1].split('-->'))
        text = tuple(s.strip() for s in rows[2:] if s.strip())
        if text and end>start:
            result.append(Cue(start,end,text))
    if not result:
        raise ValueError("没有可用于预览的字幕")
    return result


def _paths(text, size, width, english):
    font = QFont()
    font.setFamilies(['Segoe UI', 'Arial'] if english else
                     ['Noto Sans SC Medium', 'Microsoft YaHei UI', 'Microsoft YaHei'])
    font.setPixelSize(size)
    font.setHintingPreference(QFont.PreferNoHinting)
    # A slightly smaller single line is preferable to a lone word on a new line.
    advance = QFontMetricsF(font).horizontalAdvance(text)
    if width < advance < 1.12*width:
        font.setPixelSize(max(1,int(size*width/advance)))
    elif advance > width:
        count = math.ceil(advance/width)
        width = min(width, advance/count + size*(1.65 if english else 1.1))
    layout = QTextLayout(text, font)
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    # QTextLine offsets refer to UTF-16 code units.
    encoded = text.encode('utf-16-le')
    layout.beginLayout()
    paths = []
    while True:
        line = layout.createLine()
        if not line.isValid():
            break
        line.setLineWidth(width)
        a = line.textStart()*2
        row = encoded[a:a+line.textLength()*2].decode('utf-16-le').strip()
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
    x = w*layout.x/100
    safe = min(x,w-x)*2 - w*.06
    unit = min(geo.height, w*.80)
    size = max(10, round(unit*(.044 if bilingual else .049)))
    stroke = max(1.,size*.072)
    spacing = .29*size
    available = max(1,min(h-3,h*.89))
    width = safe
    best = None
    # Reflow before downscaling. A tall stack of short lines wastes space in a narrow band.
    for _ in range(4):
        lines = []
        for index, row in enumerate(cue.text):
            english = bilingual and index>0
            px = round(size*.81) if english else size
            for path in _paths(row,px,width-2*stroke,english):
                lines.append((path,path.boundingRect(),english))
        if not lines:
            return layer, QRectF()
        height = sum(box.height() for _,box,_ in lines)+spacing*(len(lines)-1)
        widest = max(box.width() for _,box,_ in lines)
        fit = min(1.,safe/(widest+stroke*2),available/(height+stroke*2))
        if not best or fit>best[0]:
            best = fit,lines,widest,height
        if fit>=.98 or len(lines)<=len(cue.text) or width*fit>=safe*.98:
            break
        width = math.sqrt(width*safe/fit)
    scale,lines,block_w,block_h = best
    with QPainter(layer) as p:
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(x,h/2)
        p.scale(scale,scale)
        y = -block_h/2
        for path,box,english in lines:
            shape = path.translated(-box.center().x(),y-box.top())
            if not layout.gap:
                p.strokePath(shape,QPen(QColor(0,0,0,221),2*stroke,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
            p.fillPath(shape,QColor('#cbe2fd' if english else '#ffffff'))
            y += box.height()+spacing
    bw,bh = (block_w+2*stroke)*scale,(block_h+2*stroke)*scale
    return layer,QRectF(x-bw/2,geo.top+(h-bh)/2,bw,bh)


def write_layer(path, cues, geo, layout, bilingual, progress):
    """One lossless frame per caption change, including empty frames during pauses."""
    # Use the Windows font database even in a windowless worker.
    app = QGuiApplication.instance() or QGuiApplication(['caption-render'])
    with av.open(str(path),'w',format='matroska') as output:
        stream = output.add_stream('ffv1', rate=25)
        stream.width,stream.height = geo.width,geo.strip_height
        stream.pix_fmt = 'bgra'
        stream.codec_context.thread_count = 2
        stream.time_base = stream.codec_context.time_base = Fraction(1,1000)
        blank = np.zeros((geo.strip_height,geo.width,4),np.uint8)

        def emit(t, array):
            frame = av.VideoFrame.from_ndarray(array,format='bgra')
            frame.pts,frame.time_base = t,Fraction(1,1000)
            for packet in stream.encode(frame):
                output.mux(packet)

        if cues[0].start:
            emit(0,blank)
        for i,cue in enumerate(cues):
            layer,_ = render_caption(geo,layout,cue,bilingual)
            data = np.frombuffer(layer.constBits(),np.uint8).reshape(geo.strip_height,geo.width,4)
            emit(cue.start,data)
            if i+1==len(cues) or cue.end<cues[i+1].start:
                emit(cue.end,blank)
            if i%25==0 or i+1==len(cues):
                progress(i+1,len(cues))
        for packet in stream.encode():
            output.mux(packet)
