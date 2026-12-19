"""One layout for the whole export. Browsing cues only changes the preview."""
from dataclasses import replace

import imageio_ffmpeg
from PySide6.QtCore import Qt, QPointF, QRectF, QProcess, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QSlider, QWidget,
                               QSizePolicy)

from caption_layout import Layout, clamp, render_caption, still_args
from ui_kit import Button, Segments, Sheet, font


class CaptionCanvas(QWidget):
    moved = Signal(object)

    def __init__(self, bilingual):
        super().__init__()
        self.bilingual = bilingual
        self.frame = QImage()
        self.area = QRectF()
        self.handle = QRectF()
        self.drag = None
        self.hot = False
        self.message = '正在读取画面…'
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName('拖动字幕或用方向键微调整段位置')
        self.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Expanding)

    def setFrame(self, frame):
        self.frame = frame
        if frame.isNull():
            self.handle = QRectF()
            self.hot = False
            self.drag = None
            self.unsetCursor()
        self.refresh()

    def refresh(self):
        if not self.frame.isNull():
            self.geo = self.value.geometry(self.frame.width(),self.frame.height())
            self.layer,self.bounds = render_caption(self.geo,self.value,self.cue,self.bilingual)
        self.update()

    def paintEvent(self,event):
        with QPainter(self) as q:
            q.setRenderHints(QPainter.Antialiasing|QPainter.SmoothPixmapTransform)
            view = QRectF(self.rect()).adjusted(.5,.5,-.5,-.5)
            clip = QPainterPath()
            clip.addRoundedRect(view,11,11)
            q.setClipPath(clip)
            q.fillRect(view,QColor('#101119'))
            if self.frame.isNull():
                q.setPen(QColor('#bbb9ce'))
                q.setFont(font(14))
                q.drawText(view,Qt.AlignCenter,self.message)
                return
            g = self.geo
            ratio = min(view.width()/g.width,view.height()/g.height)
            area = QRectF(0,0,g.width*ratio,g.height*ratio)
            area.moveCenter(view.center())
            self.area = area
            q.save()
            q.translate(area.topLeft())
            q.scale(ratio,ratio)
            q.fillRect(QRectF(0,0,g.width,g.height),Qt.black)
            q.drawImage(QRectF(g.left,0,g.video_width,g.video_height),self.frame)
            q.drawImage(0,g.top,self.layer)
            self.handle = q.worldTransform().mapRect(self.bounds).adjusted(-8,-6,8,6)
            q.restore()
            if self.hot or self.drag:
                q.setClipRect(area,Qt.IntersectClip)
                q.setPen(QPen(QColor(202,181,255,210),1,Qt.DashLine))
                q.setBrush(QColor(171,130,255,20))
                q.drawRoundedRect(self.handle,6,6)
                if self.drag and self.value.x == 50:
                    q.drawLine(QPointF(area.center().x(),area.top()),QPointF(area.center().x(),area.bottom()))
            q.setPen(QPen(QColor('#424354'),1))
            q.setBrush(Qt.NoBrush)
            q.drawPath(clip)

    def mousePressEvent(self,event):
        pos = event.position()
        if event.button()==Qt.LeftButton and self.handle.contains(pos):
            self.drag = pos,self.value
            self.setCursor(Qt.ClosedHandCursor)
            self.setFocus()
            self.update()

    def moveAnchor(self, origin, dx, dy, snap=False):
        low = 30 if origin.gap else 4
        x = round(clamp(origin.x+dx,15,85),4)
        y = round(clamp(origin.y+dy,low,100-low),4)
        if snap and abs(50-x)<1.2:
            x = 50
        if snap and origin.gap and abs(50-y)<3:
            y = 50
        self.moved.emit(replace(origin,x=x,y=y))

    def mouseMoveEvent(self,event):
        if self.drag:
            pos,origin = self.drag
            delta = event.position()-pos
            self.moveAnchor(origin,100*delta.x()/self.area.width(),
                            100*delta.y()/(self.area.height()*(origin.gap/100 or 1)),True)
        else:
            self.hot = self.handle.contains(event.position())
            self.setCursor(Qt.OpenHandCursor if self.hot else Qt.ArrowCursor)
            self.update()

    def mouseReleaseEvent(self,event):
        self.drag = None
        self.mouseMoveEvent(event)

    def leaveEvent(self,event):
        self.hot = False
        self.update()

    def keyPressEvent(self,event):
        steps = {Qt.Key_Left:(-1,0),Qt.Key_Right:(1,0),Qt.Key_Up:(0,-1),Qt.Key_Down:(0,1)}
        if event.key() in steps and not self.frame.isNull():
            dx,dy = steps[event.key()]
            unit = 10 if event.modifiers() & Qt.ShiftModifier else 1
            self.moveAnchor(self.value,unit*100*dx/self.geo.width,
                            unit*100*dy/(self.geo.height*(self.value.gap/100 or 1)))
        else:
            super().keyPressEvent(event)


class CaptionSheet(Sheet):
    def __init__(self,parent,source,cues,start,position,mode,place,layout,part):
        super().__init__(parent)
        self.source,self.cues,self.start = source,cues,start
        self.preset = Layout.preset(mode,place)
        self.current = min(range(len(cues)),key=lambda i:
                           max(0,cues[i].start-position,position-cues[i].end))
        self.longest = max(range(len(cues)),key=lambda i:cues[i].score)
        self.modes = [self.preset,Layout(y=50,gap=17 if mode else 11)]
        self.value = layout or self.preset
        self.modes[int(bool(self.value.gap))] = self.value
        self.title('字幕布局')
        self.v.setSpacing(10)
        self.setStyleSheet(self.styleSheet()+"""
            QSlider::groove:horizontal {background:#424353;height:4px;border-radius:2px}
            QSlider::sub-page:horizontal {background:#b99efa;border-radius:2px}
            QSlider::handle:horizontal {background:#eee8ff;width:13px;margin:-5px 0;border-radius:6px}
            QSlider::handle:horizontal:hover {background:#c2aaff}
            QLabel#muted {color:#aeb0c6;font-size:13px}
        """)
        self.styleSwitch = Segments(['画面内','底部留空'],self.switch)
        self.styleSwitch.setFixedWidth(244)
        header = self.v.itemAt(0).widget().layout()
        header.insertWidget(1,self.styleSwitch)
        header.insertStretch(2,1)
        self.canvas = CaptionCanvas(mode==1)
        self.canvas.moved.connect(self.applyValue)
        self.v.addWidget(self.canvas,1)

        def row():
            layout = QHBoxLayout()
            layout.setSpacing(12)
            self.v.addLayout(layout)
            return layout

        def slider(name):
            widget = QSlider(Qt.Horizontal)
            widget.setAccessibleName(name)
            widget.setCursor(Qt.PointingHandCursor)
            return widget

        tools = row()
        self.time = QLabel()
        self.time.setStyleSheet("font:13px 'Cascadia Mono',Consolas;color:#dad6ef")
        tools.addWidget(self.time)
        self.seek = slider('浏览字幕')
        self.seek.setRange(0,len(cues)-1)
        self.seek.setEnabled(len(cues)>1)
        self.seek.setValue(self.current)
        tools.addWidget(self.seek,1)
        self.long = Button('预览长句')
        self.long.setFixedHeight(32)
        self.long.clicked.connect(self.toggleLong)
        tools.addWidget(self.long)
        self.long.setEnabled(len(cues)>1)
        self.seek.valueChanged.connect(self.select)
        controls = row()
        self.name = QLabel()
        controls.addWidget(self.name)
        self.adjust = slider('位置')
        self.adjust.valueChanged.connect(self.adjusted)
        controls.addWidget(self.adjust,1)
        self.amount = QLabel()
        self.amount.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
        self.amount.setFixedWidth(50)
        self.amount.setStyleSheet("font:13px 'Cascadia Mono',Consolas;color:#d0bcff")
        controls.addWidget(self.amount)
        self.center = Button('水平居中')
        self.center.setFixedHeight(32)
        self.center.clicked.connect(lambda:self.applyValue(replace(self.value,x=50)))
        controls.addWidget(self.center)

        actions = row()
        self.reset = Button('恢复默认')
        self.reset.clicked.connect(self.restore)
        actions.addWidget(self.reset)
        hint = QLabel('拖动字幕调整位置')
        hint.setObjectName('muted')
        actions.addWidget(hint)
        actions.addStretch()
        cancel = Button('取消')
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.apply = Button('应用到选段' if part else '应用到全片','save')
        self.apply.setEnabled(False)
        self.apply.clicked.connect(self.accept)
        actions.addWidget(self.apply)
        screen = (parent.screen() if parent else QApplication.primaryScreen()).availableGeometry()
        height = min(732,screen.height()-16)
        self.setFixedSize(min(898,screen.width()-16,max(650,round((height-285)*16/9)+94)),height)

        self.fetch = QProcess(self)
        self.fetch.finished.connect(self.loaded)
        self.fetch.errorOccurred.connect(self.failed)
        self.delay = QTimer(self)
        self.delay.setSingleShot(True)
        self.delay.timeout.connect(self.readFrame)
        self.requested = None
        self.returnIndex = self.current
        self.canvas.cue = cues[self.current]
        self.applyValue(self.value)
        self.select(self.current)

    def applyValue(self,value):
        self.value = value
        band = bool(value.gap)
        self.modes[int(band)] = value
        self.styleSwitch.g.button(int(band)).setChecked(True)
        self.canvas.value = value
        self.canvas.refresh()
        self.adjust.blockSignals(True)
        self.adjust.setRange(*((8,32) if band else (40,960)))
        self.adjust.setValue(value.gap if band else round(value.y*10))
        self.adjust.blockSignals(False)
        self.name.setText('留空高度' if band else '距画面顶部')
        self.adjust.setAccessibleName(self.name.text())
        self.amount.setText(f'{value.gap}%' if band else f'{value.y:.1f}%')
        self.center.setEnabled(value.x!=50)

    def switch(self,index):
        self.applyValue(self.modes[index])

    def adjusted(self,n):
        self.applyValue(replace(self.value,gap=n) if self.value.gap else replace(self.value,y=n/10))

    def restore(self):
        self.applyValue(self.preset)

    def toggleLong(self):
        if self.seek.value()!=self.longest:
            self.returnIndex = self.seek.value()
            self.seek.setValue(self.longest)
        else:
            self.seek.setValue(self.returnIndex if self.returnIndex!=self.longest else (self.longest+1)%len(self.cues))

    def select(self,index):
        cue = self.cues[index]
        self.canvas.cue = cue
        self.canvas.refresh()
        self.long.setText('返回原句' if index==self.longest and self.returnIndex!=self.longest else '预览长句')
        self.long.setEnabled(index!=self.longest or self.returnIndex!=self.longest)
        seconds = (self.start+cue.middle)//1000
        self.time.setText(f'{seconds//3600:02}:{seconds//60%60:02}:{seconds%60:02}')
        self.seek.setToolTip(f'第 {index+1} 句，共 {len(self.cues)} 句')
        self.delay.start(80 if self.requested is not None else 0)

    def readFrame(self):
        if self.fetch.state()!=QProcess.NotRunning:
            return
        self.requested = self.seek.value()
        t = (self.start+self.cues[self.requested].middle)/1000
        self.fetch.start(imageio_ffmpeg.get_ffmpeg_exe(),still_args(self.source,t))

    def loaded(self,code,status):
        frame = QImage.fromData(self.fetch.readAllStandardOutput())
        self.fetch.readAllStandardError()
        if not self.isVisible():return
        if self.requested!=self.seek.value():
            self.delay.start(0)
            return
        if code or frame.isNull():
            self.failed()
            return
        self.canvas.setFrame(frame)
        self.apply.setEnabled(True)

    def failed(self,*_):
        self.canvas.message = '无法读取这一帧，请换一句预览'
        self.canvas.setFrame(QImage())
        self.apply.setEnabled(False)

    def hideEvent(self,event):
        self.delay.stop()
        if self.fetch.state()!=QProcess.NotRunning:
            self.fetch.kill()
            self.fetch.waitForFinished(1000)
        super().hideEvent(event)
