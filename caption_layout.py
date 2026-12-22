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
    # Centers and scales are percentages of the output canvas. Older projects
    # stored y relative to a bottom band; keep reading those coordinates.
    x: float = 50
    y: float = 90
    gap: int = 0
    video_x: float = 50
    video_y: float = 50
    video_scale: float = 100
    text_scale: float = 100
    custom: bool = False

    @classmethod
    def parse(cls, data):
        if not isinstance(data, dict):
            raise ValueError("字幕布局无效")
        x, y, gap = (data.get(k) for k in ("x", "y", "gap"))
        if not all(type(n) in (int, float) and math.isfinite(n) for n in (x, y, gap)):
            raise ValueError("字幕位置无效")
        if type(gap) is not int or (gap and not 8 <= gap <= 32):
            raise ValueError("字幕区域高度无效")
        vx,vy,vs,ts=(data.get(k,d) for k,d in (('video_x',50),('video_y',50),
                                              ('video_scale',100),('text_scale',100)))
        custom=data.get('custom',False)
        if type(custom) is not bool or not all(type(n) in (int,float) and math.isfinite(n)
                                              for n in (vx,vy,vs,ts)):
            raise ValueError("画面布局无效")
        low = 30 if gap else 4
        return cls(clamp(x,8,92),clamp(y,low,100-low),gap,clamp(vx,0,100),clamp(vy,0,100),
                   clamp(vs,25,200),clamp(ts,40,250),custom)

    def editable(self):
        if not self.gap:return self
        return Layout(self.x,100-self.gap+self.gap*self.y/100,video_scale=100-self.gap,
                      video_y=(100-self.gap)/2,custom=True)

    @classmethod
    def preset(cls, mode, place):
        margin = 10 if mode == 1 else 8
        return cls(y=margin if place else 100-margin)

    def geometry(self, width, height):
        # Keep output dimensions. Both sides of the padding land on chroma boundaries.
        w, h = width + width % 2, height + height % 2
        scale = (100-self.gap if self.gap else self.video_scale)/100
        vh = max(2,2*round(h*scale/2))
        vw = max(2,2*round(w*scale/2))
        left = 2*round((w*self.video_x/100-vw/2)/2)
        vtop = 0 if self.gap else 2*round((h*self.video_y/100-vh/2)/2)
        start = vh if self.gap else 0
        y = start + (h-start)*self.y/100
        # A sparse strip, not a full-resolution movie, holds the subtitle pixels.
        half = max(1,int(min(.15*min(w,h)*max(1,self.text_scale/100),y-start,h-y)))
        top = int((y-half)//2)*2
        return Geometry(w,h,left,vw,vh,top,2*half,vtop)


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

    def video_filter(self):
        video = f'pad={self.width}:{self.height}:0:0:black'
        w,h=self.video_width,self.video_height
        if (w,h)!=(self.width,self.height):
            # Reverse the small SAR adjustment made by scale when rounding to even pixels.
            video += (f',scale={w}:{h}:flags=lanczos,'
                      f'setsar=sar*{w*self.height}/{self.width*h}:max=65535')
        # Clip overflow before padding. FFmpeg pad alone cannot accept negative offsets.
        x,y=max(0,self.left),max(0,self.video_top)
        cw=min(self.width,self.left+w)-x
        ch=min(self.height,self.video_top+h)-y
        if (cw,ch)!=(w,h):
            video+=f',crop={cw}:{ch}:{x-self.left}:{y-self.video_top}'
        if (cw,ch)!=(self.width,self.height):
            video+=f',pad={self.width}:{self.height}:{x}:{y}:black'
        return video

    def filters(self):
        return (f'[0:v:0]{self.video_filter()}[picture];'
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
    size = max(5, round(unit*(.044 if bilingual else .049)*layout.text_scale/100))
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
            for path in _paths(row,px,max(1,width-2*stroke),english):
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
