"""Compact export sheet, with one selection per file type."""
from pathlib import Path
from dataclasses import asdict
from PySide6.QtCore import Qt,QRectF,QPointF
from PySide6.QtGui import QPainter,QColor,QPen
from PySide6.QtWidgets import QCheckBox,QHBoxLayout,QLabel,QFileDialog
from ui_kit import Sheet,Button,Segments,font,mix,tween,run,notify
from caption_layout import Layout,read_cues
from caption_ui import CaptionSheet


class ExportChoice(QCheckBox):
    def __init__(self,title,format_name,icon,detail=''):
        super().__init__(title)
        self.format_name=format_name
        self.symbol=icon
        self.detail=detail
        self.setAccessibleName(title+' '+format_name+' '+detail)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedHeight(74 if detail else 54)
        self.level=0.
        self.animation=tween(self,self.shift)
        self.toggled.connect(lambda on:run(self.animation,self.level,float(on)))

    def shift(self,value):
        self.level=value
        self.update()

    def hitButton(self,pos):
        return self.rect().contains(pos)

    def paintEvent(self,event):
        q=QPainter(self)
        q.setRenderHint(QPainter.Antialiasing)
        q.setRenderHint(QPainter.SmoothPixmapTransform)
        hot=self.underMouse() or self.hasFocus()
        q.setBrush(mix('#2e3140' if hot else '#232530','#352d50',self.level))
        q.setPen(QPen(mix('#77758c' if hot else '#373948','#b69cff',self.level),1.1))
        q.drawRoundedRect(QRectF(self.rect()).adjusted(1,1,-1,-1),11,11)
        center=self.height()//2
        self.symbol.paint(q,46,center-10,20,20)
        x,y=16,center-8
        q.setBrush(mix('#181a24','#c7b1ff',self.level))
        q.setPen(QPen(mix('#686b80','#c7b1ff',self.level),1))
        q.drawRoundedRect(QRectF(x,y,16,16),5,5)
        if self.isChecked():
            q.setPen(QPen(QColor('#2b1c4c'),1.9,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
            q.drawPolyline([QPointF(x+4,y+8),QPointF(x+7,y+11),QPointF(x+12,y+5)])
        q.setFont(font(15,True));q.setPen(QColor('#f0eefb'))
        baseline=30 if self.detail else center+5
        q.drawText(77,baseline,self.text())
        end=77+q.fontMetrics().horizontalAdvance(self.text())
        q.setFont(font(12,mono=True));q.setPen(QColor('#bcb4db'))
        q.drawText(end+10,baseline,self.format_name)
        if self.detail:
            q.setFont(font(13));q.setPen(QColor('#bdb8cf'))
            q.drawText(77,52,self.detail)
        q.end()


class ExportSheet(Sheet):
    def __init__(self,parent,directory,mode,place,icon,layout=None):
        super().__init__(parent)
        self.setFixedWidth(512)
        self.title('导出')
        self.v.setSpacing(8)
        self.mode,self.place=mode,place
        self.captionLayout=layout
        self.video=ExportChoice('合成视频','MP4',icon('clip','#cdbbff'),self.description())
        videoRow=QHBoxLayout(self.video)
        videoRow.setContentsMargins(0,0,10,0)
        videoRow.addStretch()
        self.layoutButton=Button('字幕布局')
        self.layoutButton.setFixedHeight(34)
        self.layoutButton.setToolTip('预览字幕位置，或在画面下方留空')
        self.layoutButton.clicked.connect(self.editLayout)
        videoRow.addWidget(self.layoutButton)
        self.v.addWidget(self.video)
        separate=QLabel('单独导出')
        separate.setStyleSheet('color:#c3c5d5;font-size:13px;margin-top:6px;margin-bottom:1px')
        self.v.addWidget(separate)
        self.audio=ExportChoice('配音音频','WAV',icon('logo','#cdbbff'))
        self.subs=ExportChoice('字幕','SRT',icon('srt','#cdbbff'))
        self.v.addWidget(self.audio);self.v.addWidget(self.subs)
        switch=QHBoxLayout(self.subs);switch.setContentsMargins(0,0,9,0);switch.addStretch()
        self.language=Segments(['中文','双语'],lambda _:self.subs.setChecked(True))
        self.language.setFixedWidth(142);switch.addWidget(self.language)
        location=QHBoxLayout();location.setSpacing(8);location.setContentsMargins(1,6,1,6);self.v.addLayout(location)
        location.addWidget(QLabel('保存到'))
        self.path=QLabel()
        self.path.setTextFormat(Qt.PlainText)
        self.path.setStyleSheet('color:#b8bbcf;font-size:13px')
        location.addWidget(self.path,1)
        self.change=Button('更改');self.change.setFixedHeight(32)
        self.change.clicked.connect(self.browse);location.addWidget(self.change)
        self.setDirectory(directory)
        actions=QHBoxLayout();actions.setSpacing(9);self.v.addLayout(actions)
        actions.addStretch()
        cancel=Button('取消');cancel.setFixedHeight(40);cancel.clicked.connect(self.reject);actions.addWidget(cancel)
        self.ok=Button('导出','save');self.ok.setMinimumWidth(100);self.ok.clicked.connect(self.accept)
        self.ok.setDefault(True);actions.addWidget(self.ok)
        for choice in (self.video,self.audio,self.subs):
            choice.toggled.connect(self.updateSelection)
        self.video.setChecked(True)

    def description(self):
        text='中文配音  ·  '+['中文字幕','双语字幕','无字幕'][self.mode]
        if self.mode==2:return text
        if self.captionLayout and self.captionLayout!=Layout.preset(self.mode,self.place):
            gap=self.captionLayout.gap
            return text+('  ·  留空 '+str(gap)+'%' if gap else '  ·  自定义')
        return text+'  ·  '+['底部','顶部'][self.place]

    def editLayout(self):
        studio=self.parentWidget()
        try:
            cues=read_cues(studio.projectDir/('双语.srt' if self.mode else '中文.srt'))
        except (OSError,ValueError):
            notify(self,'无法预览字幕','请检查当前项目的字幕文件。')
            return
        start=studio.wave.a
        dlg=CaptionSheet(self,studio.src,cues,start,studio.absolute()-start,
                         self.mode,self.place,self.captionLayout,studio.wave.part)
        if dlg.exec():
            # Explicitly applying the preview also applies its renderer at preset coordinates.
            self.captionLayout=dlg.value
            self.video.detail=self.description()
            self.video.setAccessibleName('合成视频 MP4 '+self.video.detail)
            self.video.update()
        dlg.deleteLater()

    def layoutOptions(self):
        if self.video.isChecked() and self.mode!=2 and self.captionLayout:
            return asdict(self.captionLayout)
        return None

    def setDirectory(self,path):
        self.directory=Path(path)
        self.path.setToolTip(str(self.directory))
        self.path.setText(self.path.fontMetrics().elidedText(str(self.directory),Qt.ElideMiddle,272))

    def browse(self):
        path=QFileDialog.getExistingDirectory(self,'导出到',str(self.directory))
        if path:self.setDirectory(path)

    def items(self):
        items=[]
        if self.video.isChecked():items.append('video')
        if self.audio.isChecked():items.append('audio')
        if self.subs.isChecked():items.append(['zh','both'][self.language.g.checkedId()])
        return items

    def updateSelection(self):
        self.layoutButton.setVisible(self.video.isChecked() and self.mode!=2)
        count=len(self.items())
        self.ok.setEnabled(bool(count))
        self.ok.setText(f'导出 {count} 项' if count>1 else '导出')
