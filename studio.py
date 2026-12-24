import os,sys,time,math,json,subprocess as sp,hashlib,threading
from pathlib import Path
from PySide6.QtWidgets import *
from PySide6.QtCore import Qt,QUrl,QProcess,QTimer,QLockFile,Signal,QSize,QRectF,QPointF,QTime,QRect,QSettings,QLineF
from PySide6.QtGui import QIcon,QPixmap,QPainter,QColor,QPen,QFont,QPolygonF,QShortcut,QKeySequence
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtMultimedia import QMediaPlayer,QAudioOutput,QVideoSink
import av, numpy as np,imageio_ffmpeg
import translator as llm
from settings_ui import Settings
from project_ui import ProjectHub,available
from project_service import VERSION
from compute_ui import RemoteRun
import remote_config
from motion import MotionCard, preference
from media_export import folders,project,current,NAMES,LABELS
from task_ui import Track,Estimate,PHASES
from export_ui import ExportSheet
from caption_layout import Layout
from ui_kit import Button, Segments, TitleRow, ResizeHandles, HoverHint, win_button, notify, setup_fonts, font, app_identity
from PySide6.QtCore import QProcessEnvironment, QTemporaryDir
root=Path(__file__).resolve().parent
os.chdir(root)
sample=root/'示例课件-英文原声.mp4'
if not sample.is_file():
    from make_sample import SAMPLE as sample
style="""
QWidget{color:#e9eaf2;background:transparent;font:14px 'Segoe UI Variable Text','MiSans','Noto Sans SC','Microsoft YaHei UI'}
QWidget#base{background:#101116}
QFrame#box{background:#1b1c24;border:1px solid #2a2b35;border-radius:15px}
QFrame#seg{background:#111219;border-radius:9px}
QLabel#text{color:#acafc1}
QLabel#title{font:20px 'Noto Sans SC Medium','MiSans'}
QLabel#purpose{color:#cdc0f6;font:14px 'MiSans','Noto Sans SC','Microsoft YaHei UI'}
QFrame#zoomStrip,QFrame#trimStrip{background:#12131b;border:1px solid #2b2c39;border-radius:11px}
QSlider#zoom::groove:horizontal{background:#424357;height:3px;border-radius:1px}
QSlider#zoom::sub-page:horizontal{background:#b7a0fe;border-radius:1px}
QSlider#zoom::handle:horizontal{background:#e5dcff;width:10px;margin:-4px 0;border-radius:5px}
QLabel#caption{font:15px 'Noto Sans SC Medium','MiSans'}
QLabel#mono{color:#c3c5d3;font:13px 'Cascadia Mono',Consolas}
QLabel#purple{color:#c3b1ff;font:13px 'Cascadia Mono',Consolas}
QLabel#rule{background:#30313b}
QPushButton#empty{color:#cec9e8;font-size:17px;border:1px dashed #544c76;background:#191927;border-radius:14px}
QPushButton#empty:hover{background:#242139}
QTimeEdit{font:13px 'Cascadia Mono',Consolas;padding:8px 3px;background:#111219;border:1px solid #343543;border-radius:7px;selection-background-color:#594990}
QTimeEdit:focus{border-color:#ae94fb}
QSlider::groove:horizontal{height:4px;background:#444653;border-radius:2px}
QSlider::sub-page:horizontal{background:#c3adff;border-radius:2px}
QSlider::handle:horizontal{background:#e7e0ff;width:10px;margin:-4px 0;border-radius:5px}
QToolTip{background:#353643;color:white;border:none;padding:5px}
QLabel#retry{color:#ffcc87;font:14px 'MiSans','Noto Sans SC'}
QLabel#file{color:#b4b5c7;font:14px 'Segoe UI Variable Text','MiSans'}
QLabel#sep{background:#393944}
QFrame#seg{background:transparent}
"""
paths={
'logo':'M2 10v4 M7 5v14 M12 8v8 M17 3v18 M22 10v4',
'play':'M7 4L20 12L7 20Z','pause':'M7 5h3v14H7z M14 5h3v14h-3z',
'back':'M11 6L5 12l6 6 M19 6l-6 6 6 6',
'next':'M5 6l6 6-6 6 M13 6l6 6-6 6',
'volume':'M3 9h4l5-4v14l-5-4H3z M16 8q4 4 0 8 M19 5q7 7 0 14',
'mute':'M3 9h4l5-4v14l-5-4H3z M16 9l6 6m-6 0l6-6',
'open':'M3 18V5h7l2 3h9v3 M3 19l3-8h16l-3 8z',
'add':'M12 4v16M4 12h16','minus':'M4 12h16',
'zoomIn':'M17 17l4 4M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0M7 10.5h7M10.5 7v7',
'zoomOut':'M17 17l4 4M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 0 1 15 0M7 10.5h7',
'srt':'M3 5h18v14H3zM6 12h3m3 0h6M6 15h7m3 0h2',
'export':'M4 14v6h16v-6M12 3v12M7 10l5 5 5-5',
'settings':'M4 6h7m4 0h5M4 12h2m4 0h10M4 18h10m4 0h2M11 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M6 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0 M14 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
'in':'M10 4H5v16h5 M20 12H9m5-5-5 5 5 5',
'out':'M14 4h5v16h-5M4 12h11m-5-5 5 5-5 5',
'fit':'M3 4v16m18-16v16M7 12h10m-3-3 3 3-3 3m-4-6-3 3 3 3',
'preview':'M3.5 5v14M20.5 5v14M9 6.5l8 5.5-8 5.5Z',
'expand':'M4 9V4h5M15 4h5v5M4 15v5h5m6 0h5v-5',
'clip':'M4 5h16v14H4z M10 9l5 3-5 3Z',
'loop':'M5 12V8a2 2 0 0 1 2-2h12l-3-3m0 6 3-3M19 12v4a2 2 0 0 1-2 2H5l3 3m0-6-3 3'}
def icon(k,col='#c7c8d9'):
    fill=col if k in ('play','pause') else 'none'
    svg=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24"><path stroke="{col}" fill="{fill}" stroke-linejoin="round" stroke-linecap="round" stroke-width="{2.6 if k=="logo" else 1.7}" d="{paths[k]}"/></svg>'
    pix=QPixmap(72,72);pix.fill(Qt.transparent);q=QPainter(pix);QSvgRenderer(svg.encode()).render(q);q.end();return QIcon(pix)
def row(parent,col=False,gap=10,pad=0):
    l=QVBoxLayout() if col else QHBoxLayout()
    l.setSpacing(gap);l.setContentsMargins(pad,pad,pad,pad)
    if isinstance(parent,QWidget):parent.setLayout(l)
    else:parent.addLayout(l)
    return l
def label(l,t,tag='text',stretch=0):
    w=QLabel(t);w.setTextFormat(Qt.PlainText);w.setObjectName(tag);l.addWidget(w,stretch)
    if stretch:w.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
    return w
def btn(l,t,fn,tag='',sym='',tip=''):
    b=Button(t,tag);b.setObjectName(tag);b.clicked.connect(fn);b.setCursor(Qt.PointingHandCursor);l.addWidget(b)
    if sym:b.setIcon(icon(sym));b.setIconSize(QSize(19,19))
    if tip:b.setToolTip(tip);b.setAccessibleName(tip)
    if tag=='transport':b.setIconSize(QSize(24,24));b.setProperty('forward',sym=='next')
    if tag=='tool':
        b.setProperty('symbol',sym);b.setIconSize(QSize(18,18))
    return b
def panel(l,stretch=0,pad=16):
    f=QFrame();f.setObjectName('box');l.addWidget(f,stretch);return row(f,True,12,pad)
def tabs(l,names,fn):
    f=Segments(names,fn);l.addWidget(f);return f.g
def tc(ms,frac=False):
    s=max(0,int(ms))//1000
    return f'{s//3600:02}:{s//60%60:02}:{s%60:02}'+(f'.{int(ms)%1000:03}' if frac else '')
class Wave(QWidget):
    seek=Signal(int);cut=Signal(int,int,int);ready=Signal(str,object);viewChanged=Signal()
    def __init__(self):
        super().__init__();self.setFixedHeight(100);self.setMouseTracking(True)
        self.pos=self.a=self.left=0;self.total=self.span=self.b=1;self.data=[];self.drag='';self.editable=True;self.part=False
        self.ready.connect(self.got)
        self.activity=self.barKey=None
    def load(self,p,total):
        self.total=self.span=max(1,total);self.left=self.pos=0;self.data=[];self.path=str(p)
        def worker():
            try:
                token=hashlib.sha256(str((p,p.stat().st_mtime_ns,p.stat().st_size)).encode()).hexdigest()[:18]
                cache=root/'.dub'/('wave-'+token+'.npy')
                if cache.exists():data=np.load(cache,allow_pickle=False)
                else:
                    proc=sp.Popen([imageio_ffmpeg.get_ffmpeg_exe(),'-v','error','-i',str(p),'-map','0:a:0','-ac','1','-ar','8000','-f','s16le','-'],stdout=sp.PIPE,creationflags=sp.CREATE_NO_WINDOW)
                    parts=[]
                    while True:
                        z=proc.stdout.read(160000)
                        if not z:break
                        x=np.frombuffer(z,'<i2').astype('f')
                        x=np.pad(x,(0,(-len(x))%160))
                        parts.append(np.max(abs(x.reshape(-1,160)),1))
                    if proc.wait() or not parts:return
                    data=np.concatenate(parts);data=np.sqrt(np.clip(data/max(1,np.percentile(data,99)),0,1))
                    np.save(cache,data)
                self.ready.emit(str(p),data)
            except Exception:return
        threading.Thread(target=worker,daemon=True).start();self.update()
    def got(self,p,d):
        if p==self.path:self.data=d;self.update()
    def x(self,ms):return int(12+(self.width()-24)*(ms-self.left)/self.span)
    def ms(self,x):return max(0,min(self.total,round(self.left+(x-12)*self.span/(self.width()-24))))
    def zoom(self,scale=1,center=None):
        c=self.pos if center is None else center
        if center is None and not self.left<=c<=self.left+self.span:c=self.left+self.span//2
        self.span=min(self.total,max(2000,int(self.span*scale)))
        self.left=max(0,min(self.total-self.span,c-self.span//2));self.update();self.viewChanged.emit()
    def fit(self):
        self.span=self.total;self.left=0
        if self.part:self.zoom(max(6000,(self.b-self.a)*1.55)/self.span,(self.b+self.a)//2)
        else:self.viewChanged.emit()
        self.update()
    def paintEvent(self,e):
        q=QPainter(self);q.setFont(font(12,mono=True))
        if self.height()<100:q.scale(1,self.height()/100)
        w=self.width();x1,x2=self.x(self.a),self.x(self.b)
        q.setPen(Qt.NoPen);q.setBrush(QColor('#111219'));q.drawRoundedRect(12,26,w-24,62,6,6)
        step=next((v for v in (200,500,1000,2000,5000,10000,15000,30000,60000,120000,300000,600000,900000,1800000,3600000,7200000,14400000) if v>=self.span*90/w),36000000)
        for m in range(int(math.ceil(self.left/step))*step,self.left+self.span+1,step):
            x=self.x(m);q.setPen(QColor('#848799'))
            if x<w-62:q.drawText(x,14,tc(m) if m>=3600000 else tc(m)[3:]+(f'.{m%1000//100}' if step<1000 else ''))
            q.setPen(QColor('#313341'));q.drawLine(x,19,x,25)
        q.save();q.setClipRect(12,26,w-24,62)
        q.fillRect(x1,26,x2-x1,62,QColor('#312946' if self.part else '#212332'))
        n=len(self.data)
        if n:
            # Resample only when the source or viewport changes, not on animation frames.
            key=(id(self.data),n,w,self.left,self.span,self.total,x1,x2)
            if key!=self.barKey:
                self.barKey=key
                self.bars=([],[])
                for px in range(13,w-12,3):
                    j=int(self.ms(px)*n/self.total);k=int(self.ms(px+3)*n/self.total)
                    chunk=self.data[j:max(j+1,k)]
                    energy=float(np.mean(chunk*chunk)) if len(chunk) else 0
                    h=1+round(24*min(1,energy**.77))
                    self.bars[int(x1<=px<=x2)].append(QLineF(px,57-h,px,57+h))
            for lines,shade in zip(self.bars,('#505466','#af99fa')):
                if lines:
                    q.setPen(QPen(QColor(shade),1.8));q.drawLines(lines)
            if self.activity and x2>x1:
                motion,progress=self.activity
                head=x1+(x2-x1)*progress
                q.setClipRect(x1,26,x2-x1,62,Qt.IntersectClip)
                q.fillRect(QRectF(x1,26,head-x1,62),QColor(*motion.color,21))
                q.setCompositionMode(QPainter.CompositionMode_Plus)
                radius=48+32*motion.pulse
                grad=QLinearGradient(head-radius,0,head+radius,0)
                for pos,alpha in ((0,0),(.5,round(41+32*motion.pulse)),(1,0)):
                    grad.setColorAt(pos,QColor(*motion.color,alpha))
                q.fillRect(12,26,w-24,62,grad)
        else:
            q.setPen(QColor('#777b90'));q.drawLine(12,57,w-12,57)
        q.restore()
        if self.part:
            q.setPen(QPen(QColor('#bea8ff'),2))
            q.drawLine(x1,26,x2,26);q.drawLine(x1,88,x2,88)
            for x in (x1-10,x2):
                if x<-10 or x>w:continue
                q.fillRect(x,25,10,64,QColor('#bea8ff'));q.fillRect(x+4,50,2,15,QColor('#382460'))
        x=self.x(self.pos)
        if 10<=x<=w-10:
            q.setPen(QPen(QColor('#ffffff'),2));q.drawLine(x,20,x,96)
            q.setBrush(QColor('#ffffff'));q.drawPolygon(QPolygonF([QPointF(x-4,20),QPointF(x+4,20),QPointF(x,26)]))
        q.end()
    def hit(self,x,y):
        if self.editable and self.part and y>self.height()*.23:
            if abs(x-self.x(self.a)+5)<8:return 'a'
            if abs(x-self.x(self.b)-5)<8:return 'b'
        return 'pos'
    def mousePressEvent(self,e):
        self.drag=self.hit(e.position().x(),e.position().y());self.mouseMoveEvent(e)
    def mouseReleaseEvent(self,e):self.drag=''
    def mouseMoveEvent(self,e):
        x=e.position().x();v=self.ms(x);self.setCursor(Qt.SizeHorCursor if self.hit(x,e.position().y())!='pos' else Qt.PointingHandCursor)
        if self.drag=='pos':self.seek.emit(v)
        elif self.drag=='a':self.cut.emit(max(0,min(self.b-500,self.ms(x+5))),self.b,0)
        elif self.drag=='b':self.cut.emit(self.a,min(self.total,max(self.a+500,self.ms(x-5))),1)
    def wheelEvent(self,e):
        anchor=self.ms(e.position().x());f=(anchor-self.left)/self.span
        self.zoom(.7 if e.angleDelta().y()>0 else 1/.7,anchor)
        self.left=max(0,min(self.total-self.span,int(anchor-self.span*f)));self.update()

class Screen(QWidget):
    clicked=Signal()
    expand=Signal()
    def mousePressEvent(self,e):
        if e.button()==Qt.LeftButton:self.tap.start(200)
    def mouseDoubleClickEvent(self,e):
        self.tap.stop();self.expand.emit()
    def __init__(self):
        super().__init__()
        self.sink=QVideoSink(self)
        self.sink.videoFrameChanged.connect(self.receive)
        self.frame=None
        self.tap=QTimer(self);self.tap.setSingleShot(True);self.tap.timeout.connect(self.clicked.emit)
        self.setCursor(Qt.PointingHandCursor)
        self.glow=None;self.last=0
    def videoSink(self):return self.sink
    def receive(self,frame):
        if frame.isValid():
            self.frame=frame.toImage()
            if time.monotonic()-self.last>.45 or self.glow is None:
                self.glow=self.frame.scaled(9,6,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
                self.last=time.monotonic()
            self.update()
    def paintEvent(self,event):
        p=QPainter(self)
        from PySide6.QtGui import QPainterPath
        p.setRenderHint(QPainter.Antialiasing)
        path=QPainterPath();path.addRoundedRect(QRectF(self.rect()),14,14);p.setClipPath(path)
        p.fillRect(self.rect(),QColor('#11131b'))
        if self.glow is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.setOpacity(.34);p.drawImage(self.rect(),self.glow);p.setOpacity(1)
        if self.frame and not self.frame.isNull():
            size=self.frame.size().scaled(self.size(),Qt.KeepAspectRatio)
            rect=self.rect();rect.setSize(size);rect.moveCenter(self.rect().center())
            p.setRenderHint(QPainter.SmoothPixmapTransform)
            p.drawImage(rect,self.frame)
        p.end()
from PySide6.QtGui import QImage,QLinearGradient,QRadialGradient

class Studio(QWidget):
    def __init__(self):
        super().__init__();setup_fonts();self.setObjectName('base');self.setWindowTitle('声映 · 视频翻译配音')
        self.setWindowFlags(Qt.Window|Qt.FramelessWindowHint|Qt.WindowSystemMenuHint|Qt.WindowMinMaxButtonsHint|Qt.WindowCloseButtonHint)
        screen=QApplication.primaryScreen().availableGeometry()
        self.resize(min(1230,screen.width()-48),min(810,screen.height()-38));self.setMinimumSize(910,616);self.setAcceptDrops(True)
        self.src=self.result=self.dest=None;self.busy=False;self.buffer=b'';self.pending=None;self.full=False
        self.projectDir=None;self.tag=None;self.estimate=Estimate();self.action='generate'
        self.remoteRunning=False;self.disconnected=False;self.remotePending=False
        self.compute=None;self.powerMessage=''
        self.assetTimer=QTimer(self);self.assetTimer.setSingleShot(True);self.assetTimer.setInterval(90)
        self.assetTimer.timeout.connect(self.refreshAssets)
        self.offset=self.length=self.startms=0;self.stopAt=None;self.dirty=False
        self.prefs=QSettings('ShengYing','Video')
        self.hub=ProjectHub(self)
        self.setWindowIcon(QIcon(str(root/'assets/shengying.ico')))
        main=row(self,True,13);main.setContentsMargins(21,8,21,16)
        self.titlebar=TitleRow(self);main.addWidget(self.titlebar)
        head=row(self.titlebar,False,10);brand=label(head,'')
        brand.setPixmap(self.windowIcon().pixmap(QSize(32,32),self.devicePixelRatioF()))
        label(head,'声映','title');label(head,'视频翻译配音','purpose');head.addSpacing(4)
        label(head,'','sep').setFixedSize(1,18);head.addSpacing(4)
        self.filename=label(head,'视频配音','file',1)
        for title in self.titlebar.findChildren(QLabel):title.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.newVersion=btn(head,'有更新',lambda:self.hub.showUpdate(self,available(self.prefs)),'save')
        self.newVersion.hide()
        self.hub.changed.connect(self.updateBadge)
        self.open=btn(head,'',self.reveal,'icon','open','输出文件夹');self.open.setEnabled(False)
        self.settings=btn(head,'设置',self.configure,'','settings','翻译服务、动效与算力')
        self.add=btn(head,'导入视频',self.choose,'','add')
        head.addSpacing(5);label(head,'','sep').setFixedSize(1,19)
        chrome=row(head,False,4)
        win_button(chrome,'min','最小化',self.showMinimized)
        self.maximize=win_button(chrome,'max','最大化',self.titlebar.zoom)
        win_button(chrome,'close','关闭',self.close)
        mid=row(main,False,18);left=row(mid,True,8);mid.setStretch(0,1)
        self.stack=QStackedWidget();self.stack.setMinimumHeight(180)
        self.stack.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Expanding)
        self.empty=btn_dummy=QPushButton('＋   拖入视频或点此导入');btn_dummy.setObjectName('empty');btn_dummy.clicked.connect(self.choose)
        self.video=Screen();self.video.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Ignored)
        self.stack.addWidget(self.empty);self.stack.addWidget(self.video);left.addWidget(self.stack,1)
        self.player=QMediaPlayer(self);self.audio=QAudioOutput(self);self.player.setAudioOutput(self.audio);self.player.setVideoSink(self.video.sink)
        self.video.clicked.connect(self.toggle);self.video.expand.connect(self.theatre)
        self.player.mediaStatusChanged.connect(lambda s:QTimer.singleShot(0,lambda:self.loaded(s)))
        self.player.positionChanged.connect(self.position)
        self.player.errorOccurred.connect(lambda e,t:self.status(0,'播放器  ·  '+t[:60]) if not self.busy else None)
        self.dubPlayer=QMediaPlayer(self);self.dubOutput=QAudioOutput(self)
        self.dubPlayer.setAudioOutput(self.dubOutput)
        self.player.playbackStateChanged.connect(self.syncAudio)
        ctrl=row(left,False,0)
        lead=QWidget();lead.setFixedWidth(176);ctrl.addWidget(lead);lead=row(lead,False,5)
        self.clock=label(lead,'00:00:00','mono');self.totalTime=label(lead,' /  00:00:00','text');lead.addStretch()
        ctrl.addStretch(1)
        transport=row(ctrl,False,13)
        self.back=btn(transport,'',lambda:self.skip(-5000),'transport','back','后退 5 秒   ←')
        self.play=btn(transport,'',self.toggle,'play','','播放 / 暂停   Space');self.play.setIconSize(QSize(20,20));self.play.setFixedSize(44,44)
        self.player.playbackStateChanged.connect(self.playIcon);self.playIcon()
        self.forward=btn(transport,'',lambda:self.skip(5000),'transport','next','前进 5 秒   →')
        ctrl.addStretch(1)
        trail=QWidget();trail.setFixedWidth(176);ctrl.addWidget(trail);trail=row(trail,False,9);trail.addStretch()
        self.mute=btn(trail,'',self.silence,'icon','volume','静音   M')
        self.volume=QSlider(Qt.Horizontal);self.volume.setFixedWidth(72);self.volume.setRange(0,100);self.volume.setValue(78);self.audio.setVolume(.78)
        self.volume.valueChanged.connect(self.changeVolume);trail.addWidget(self.volume)
        btn(trail,'',self.theatre,'icon','expand','沉浸预览   F')
        self.right=panel(mid,0,17);r=self.right;r.setSpacing(11);self.side=r.parentWidget();self.side.setFixedWidth(296)
        lang=row(r);label(lang,'英语','caption');label(lang,'→','purple');label(lang,'普通话','caption',1)
        self.res=label(lang,'','text')
        self.sig=MotionCard(preference(self.prefs));r.addWidget(self.sig,1)
        self.sig.frameChanged.connect(self.syncMotion)
        self.editor=QWidget();r.addWidget(self.editor)
        opts=row(self.editor,True,11)
        label(opts,'处理范围','caption')
        self.scope=tabs(opts,['完整视频','所选片段'],self.mode)
        self.rangeBox=QWidget();opts.addWidget(self.rangeBox);rr=row(self.rangeBox,False,5)
        self.edits=[]
        for i in range(2):
            if i:label(rr,'–')
            w=QTimeEdit();w.setDisplayFormat('HH:mm:ss.zzz');w.setButtonSymbols(QAbstractSpinBox.NoButtons);w.setAlignment(Qt.AlignCenter)
            w.setKeyboardTracking(False);w.timeChanged.connect(lambda t,i=i:self.typed(i,t));rr.addWidget(w,1);self.edits.append(w)
        self.rangeBox.hide()
        label(opts,'画面字幕','caption')
        self.subs=tabs(opts,['中文','双语','关闭'],lambda i:self.align.parent().setVisible(i!=2))
        loc=row(opts);self.place=label(loc,'位置','text',1)
        self.align=tabs(loc,['底部','顶部'],lambda i:None);self.align.parent().setFixedWidth(148)
        self.subs.idClicked.connect(lambda i:self.place.setVisible(i!=2))
        self.summary=QWidget();r.addWidget(self.summary);self.summary.hide()
        summary=row(self.summary,True,9)
        for title,field in [('处理范围','scopeNote'),('画面字幕','subsNote')]:
            line=row(summary);label(line,title,'text',1)
            setattr(self,field,label(line,'','caption'))
        self.spacer=r.count();r.addStretch()
        line=row(r);self.savedLabel=label(line,'配音时长');line.addStretch();self.duration=label(line,'00:00:00','purple')
        self.go=btn(r,'生成配音',self.start,'primary');self.go.setIcon(icon('logo','#291e48'));self.go.setEnabled(False)
        tl=panel(main,0,12);tl.setSpacing(6)
        top=row(tl,False,5)
        self.compare=tabs(top,['原片','成片'],lambda i:self.switch(bool(i)))
        self.before=self.compare.button(0);self.after=self.compare.button(1)
        self.compare.parent().setFixedWidth(148);self.after.setEnabled(False)
        top.addSpacing(7)
        self.trimTools=QFrame();self.trimTools.setObjectName('trimStrip')
        top.addWidget(self.trimTools);trim=row(self.trimTools,False,2,3)
        self.cutIn=btn(trim,'',lambda:self.mark(0),'tool','in','将播放头设为起点   I')
        self.cutOut=btn(trim,'',lambda:self.mark(1),'tool','out','将播放头设为终点   O')
        divider=label(trim,'','sep');divider.setFixedSize(1,16)
        self.preview=btn(trim,'',self.playRange,'tool','preview','预览选段   R')
        self.preview.setIcon(icon('preview','#c6b2ff'))
        top.addSpacing(8)
        self.hint=label(top,'','mono',1)
        strip=QFrame();strip.setObjectName('zoomStrip');top.addWidget(strip)
        zoom=row(strip,False,3,3)
        self.fitView=btn(zoom,'',lambda:self.wave.fit(),'tool','fit','显示完整时间轴')
        self.zoomRule=label(zoom,'','sep');self.zoomRule.setFixedSize(1,16)
        self.zoomOut=btn(zoom,'',lambda:self.wave.zoom(1.8),'tool','zoomOut','缩小时间轴')
        self.zoomSlider=QSlider(Qt.Horizontal);self.zoomSlider.setObjectName('zoom')
        self.zoomSlider.setRange(0,1000);self.zoomSlider.setFixedWidth(78)
        self.zoomSlider.setToolTip('拖动缩放时间轴')
        self.zoomSlider.setAccessibleName('时间轴缩放');zoom.addWidget(self.zoomSlider)
        self.zoomSlider.valueChanged.connect(self.zoomTo)
        self.zoomIn=btn(zoom,'',lambda:self.wave.zoom(.55),'tool','zoomIn','放大时间轴')
        self.wave=Wave();tl.addWidget(self.wave);self.wave.seek.connect(self.seek);self.wave.cut.connect(self.cut)
        self.wave.viewChanged.connect(self.syncZoom)
        self.wave.setToolTip('点击跳转，拖动定位，滚轮缩放')
        self.footer=QWidget();main.addWidget(self.footer)
        footer=row(self.footer,False,13);self.state=label(footer,'','text',3)
        self.retry=btn(footer,'立即重试',self.retryNow,'inline')
        self.retry.hide();self.waiting=None;self.retryFolder=None
        self.eta=label(footer,'');self.eta.setStyleSheet('color:#c9bcff')
        self.elapsed=label(footer,'')
        self.bar=Track();footer.addWidget(self.bar,1)
        self.pct=label(footer,'','purple');self.pct.setFixedWidth(44);self.pct.setAlignment(Qt.AlignRight|Qt.AlignVCenter)
        self.footer.hide();self.timer=QTimer(self);self.timer.timeout.connect(self.tick);self.timer.setInterval(500)
        for key,fn in [('Space',self.toggle),('M',self.silence),('F',self.theatre),('Escape',lambda:self.theatre() if self.full else None),('I',lambda:self.mark(0)),('O',lambda:self.mark(1)),('R',self.playRange),('Left',lambda:self.skip(-5000)),('Right',lambda:self.skip(5000)),('Ctrl+O',self.choose),('Tab',self.compareSwitch)]:
            if key=='Tab':key='Ctrl+Tab'
            shortcut=QShortcut(QKeySequence(key),self);shortcut.activated.connect(fn)
        self.before.setToolTip('查看原片，听原声   Ctrl+Tab')
        self.after.setToolTip('查看已保存的配音或成片   Ctrl+Tab')
        self.scope.button(0).setToolTip('处理整部视频')
        self.scope.button(1).setToolTip('只处理时间轴上选中的片段')
        self.hoverHint=HoverHint(self)
        for control in [*self.findChildren(Button),self.zoomSlider]:
            control.installEventFilter(self.hoverHint)
        self.handles=ResizeHandles(self)
        self.refreshCompute();self.refresh_model();self.sync()
    def resizeEvent(self,event):
        if hasattr(self,'footer'):
            self.hoverHint.dismiss()
            self.arrange()
        super().resizeEvent(event)
    def arrange(self):
        # Leave room for both selection time fields and the two-line player controls.
        space=self.height()-(37 if not self.footer.isHidden() else 0)-(43 if self.wave.part else 0)
        self.sig.setVisible(self.busy or space>=717)
        if self.busy:
            self.sig.setMinimumHeight(105)
            self.sig.setMaximumHeight(345)
        else:self.sig.setFixedHeight(68 if space<758 else 91)
        gap=4 if space<637 else (7 if space<758 else 11)
        self.editor.layout().setSpacing(gap)
        self.right.setSpacing(gap)
        self.wave.setFixedHeight(83 if space<590 else 100)
        self.layout().setSpacing(7 if space<720 else 13)
        self.hint.setText(f'{tc(self.wave.a,True)}  –  {tc(self.wave.b,True)}' if self.wave.part else '')
        if self.src:
            self.filename.setText(self.filename.fontMetrics().elidedText(self.src.name,Qt.ElideMiddle,max(90,self.width()-747)))
    def zoomTo(self,level):
        w=self.wave
        if w.total>2000:
            span=w.total*(2000/w.total)**(level/1000)
            w.zoom(span/w.span)
    def syncZoom(self):
        w=self.wave
        level=round(1000*math.log(w.total/w.span)/math.log(w.total/2000)) if w.total>2000 else 0
        self.zoomSlider.blockSignals(True);self.zoomSlider.setValue(level);self.zoomSlider.blockSignals(False)
        self.zoomSlider.setEnabled(w.total>2000)
        self.zoomOut.setEnabled(w.span<w.total)
        self.zoomIn.setEnabled(w.span>2000)
        self.fitView.setVisible(w.part or w.span<w.total)
        self.zoomRule.setVisible(w.part or w.span<w.total)
        tip='完整显示选段' if w.part else '显示完整时间轴'
        self.fitView.setToolTip(tip);self.fitView.setAccessibleName(tip)
    def paintEvent(self,event):
        p=QPainter(self);p.fillRect(self.rect(),QColor('#101116'))
        g=QRadialGradient(QPointF(self.width()*.09,0),self.width()*.72)
        g.setColorAt(0,QColor(75,57,119,62));g.setColorAt(1,QColor(31,31,40,0));p.fillRect(self.rect(),g);p.end()
    def tick(self):
        now=time.monotonic()
        self.elapsed.setText('已用  '+tc((now-self.t)*1000))
        self.eta.setText('' if self.waiting else self.estimate.text(now))
        if self.waiting:
            title,deadline,_=self.waiting
            seconds=max(0,math.ceil(deadline-now))
            self.state.setText(title+('   ·   '+tc(seconds*1000)[3:]+' 后重试' if seconds else '   ·   正在重试…'))
            self.retry.setEnabled(seconds>0)
    def resetRetry(self):
        self.waiting=None;self.retry.hide();self.state.setStyleSheet('')
    def retryEvent(self,data):
        self.resetRetry()
        self.sig.setStage('translate',f"{data['done']} / {data['total']} 段",data['state']=='waiting')
        self.syncMotion()
        done,total,attempt=data['done'],data['total'],data['attempt']
        progress=self.bar.progress
        if data['state']=='waiting':
            self.estimate.reset();self.bar.active(False)
            text=f"翻译服务 {data['reason']}   ·   第 {attempt} 次请求失败   ·   {done}/{total}"
            self.status(progress,text)
            self.waiting=(text,time.monotonic()+data['delay'],data['token'])
            self.retry.show();self.state.setStyleSheet('color:#ffd096')
            self.state.setToolTip(text+'  上次请求 '+time.strftime('%H:%M:%S'))
            self.tick()
        elif data['state']=='request':
            self.bar.active(True)
            if 'end' in data:
                span=f"{done+1}–{data['end']}" if data['end']>done+1 else str(done+1)
                text=f"正在翻译第 {span} 段 / 共 {total} 段   ·   {data['chars']:,} 字符"
                if attempt>1:text+=f'   ·   第 {attempt} 次请求'
            else:
                text=f'翻译中   ·   第 {attempt} 次请求   ·   {done}/{total}'
            self.status(progress,text)
    def retryNow(self):
        if not self.waiting or not self.retryFolder or not self.busy:return
        try:
            flag=Path(self.retryFolder.path())/'retry'
            flag.write_text(self.waiting[2],encoding='ascii')
        except OSError:
            self.state.setText('无法提前重试，倒计时结束后将继续');return
        self.waiting=None;self.retry.hide();self.state.setText('正在重新连接翻译服务…')

    def playIcon(self,*_):
        self.play.setIcon(icon('pause' if self.player.isPlaying() else 'play','#201933'))
    def silence(self):
        if self.volume.value()==0:self.volume.setValue(65);return
        self.audio.setMuted(not self.audio.isMuted());self.dubOutput.setMuted(self.audio.isMuted());self.mute.setIcon(icon('mute' if self.audio.isMuted() else 'volume'))
    def changeVolume(self,v):
        self.audio.setVolume(0 if self.audioPreview() else v/100);self.audio.setMuted(v==0)
        self.dubOutput.setVolume(v/100);self.dubOutput.setMuted(v==0);self.mute.setIcon(icon('volume' if v else 'mute'))
    def theatre(self):
        self.full=not self.full;self.side.setVisible(not self.full)
        if self.full:self.wasMax=self.isMaximized();self.showFullScreen()
        elif self.wasMax:self.showMaximized()
        else:self.showNormal()
    def audioPreview(self):
        return self.after.isChecked() and self.result and self.result.suffix.lower()=='.wav'
    def videoOffset(self):
        return self.offset if self.after.isChecked() and not self.audioPreview() else 0
    def absolute(self):return self.player.position()+self.videoOffset()
    def syncAudio(self,*_):
        if not self.audioPreview() or self.pending is not None or not self.player.isPlaying():
            if self.dubPlayer.isPlaying():self.dubPlayer.pause()
            return
        pos=self.player.position()-self.offset
        if 0<=pos<self.length:
            self.dubPlayer.setPosition(pos);self.dubPlayer.play()
    def skip(self,step):
        if self.src:self.seek(self.absolute()+step)
    def position(self,ms):
        if self.pending is not None:return
        w=self.wave
        v=ms+self.videoOffset()
        if self.audioPreview():
            pos=v-self.offset
            if pos>=self.length:
                self.player.pause();self.dubPlayer.pause()
            elif pos>=0 and abs(pos-self.dubPlayer.position())>170:
                self.dubPlayer.setPosition(pos)
        if self.stopAt is not None and v>=self.stopAt:
            self.stopAt=None;self.player.pause()
        w.pos=v
        if not w.drag and (v<w.left or v>w.left+w.span):w.zoom(1,v)
        w.update();self.clock.setText(tc(v))
    def seek(self,v):
        if not self.src:return
        v=max(0,min(v,self.wave.total));self.stopAt=None
        if self.after.isChecked() and not self.offset<=v<self.offset+self.length:
            self.switch(False,v);return
        if self.pending is not None:self.pending=(v,self.pending[1]);return
        self.player.setPosition(v-self.videoOffset());self.position(v-self.videoOffset())
        if self.audioPreview():self.dubPlayer.setPosition(v-self.offset)
    def toggle(self):
        self.stopAt=None
        if self.player.isPlaying():self.player.pause()
        elif self.src:
            if self.audioPreview() and self.absolute()>=self.offset+self.length-10:self.seek(self.offset)
            self.player.play()
        else:self.choose()
    def playRange(self):
        if not self.src:return
        w=self.wave
        if self.after.isChecked() and not(self.offset<=w.a and w.b<=self.offset+self.length):self.switch(False,w.a)
        self.seek(w.a);self.stopAt=w.b
        if self.pending is not None:self.pending=(w.a,True)
        else:self.player.play()
    def mark(self,index):
        if not self.src or self.busy:return
        w=self.wave;v=self.absolute()
        if index==0:self.cut(min(v,max(0,w.total-500)),w.b if w.part and w.b>=v+500 else w.total,0)
        else:self.cut(w.a if w.part and w.a<=v-500 else 0,max(500,v),1)
    def typed(self,i,t):
        if self.busy or not self.wave.part:return
        v=t.msecsSinceStartOfDay();w=self.wave
        if i==0:self.cut(min(v,w.b-500),w.b,0)
        else:self.cut(w.a,max(w.a+500,v),1)
    def mode(self,i):
        if not self.src:self.scope.button(0).setChecked(True);return
        w=self.wave
        if not i:
            if w.part:self.savedRange=(w.a,w.b)
            w.part=False;w.a=0;w.b=w.total;w.fit()
        else:
            w.part=True
            if self.savedRange:w.a,w.b=self.savedRange
            else:
                w.a=min(self.absolute(),max(0,w.total-20000));w.b=min(w.total,w.a+20000)
            w.fit()
        self.sync()
    def cut(self,a,b,edge):
        if not self.src or self.busy:return
        w=self.wave;w.part=True;w.a=max(0,a);w.b=min(w.total,b)
        self.scope.button(1).setChecked(True);self.sync()
        self.player.pause();self.seek(w.a if edge==0 else max(w.a,w.b-1))
        if not w.drag and (w.a<w.left or w.b>w.left+w.span):w.fit()
    def sync(self):
        w=self.wave
        self.rangeBox.setVisible(w.part)
        self.trimTools.setVisible(w.part);self.syncZoom();self.arrange()
        for ed,v in zip(self.edits,[w.a,w.b]):
            ed.blockSignals(True);ed.setTime(QTime.fromMSecsSinceStartOfDay(min(86399999,v)));ed.blockSignals(False)
        self.duration.setText(tc(w.b-w.a,True) if self.src else '—')
        self.totalTime.setText(' /  '+tc(w.total))
        self.preview.setEnabled(bool(self.src))
        w.update()
        if self.src and not self.busy:self.assetTimer.start()
    def status(self,n,t):
        if self.footer.isHidden():
            self.footer.show();self.arrange()
        self.state.setText(t);self.state.setToolTip(t)
        self.bar.setValue(n);self.pct.setText(f'{int(n)}%')
    def step(self,data):
        stage=data['stage']
        self.sig.setStage(stage,data['detail'])
        text=PHASES[stage]
        if data['detail']:text+='   ·   '+data['detail']
        self.estimate.record(stage,data['fraction'],time.monotonic())
        self.status(max(self.bar.progress,min(99,data['pct'])),text)
        self.tick()
    def choose(self):
        if self.busy:return
        p=QFileDialog.getOpenFileName(self,'导入视频',str(root),'视频 (*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.ts);;全部文件 (*)')[0]
        if p:self.load(Path(p))
    def dragEnterEvent(self,e):
        if not self.busy and e.mimeData().hasUrls():e.acceptProposedAction()
    def dropEvent(self,e):
        if not self.busy:self.load(Path(e.mimeData().urls()[0].toLocalFile()))
    def load(self,p,restore=True):
        try:
            with av.open(str(p)) as c:
                if not c.streams.video or not c.streams.audio:raise ValueError()
                v=c.streams.video[0];self.res.setText(f'{v.width} × {v.height}')
                total=round(float(v.duration*v.time_base)*1000 if v.duration else c.duration/1000)
                if total<500:raise ValueError()
        except Exception:
            notify(self,'无法导入','请选择含有音轨的视频。');return
        self.dubPlayer.stop();self.dubPlayer.setSource(QUrl());self.player.stop()
        self.src=p.resolve();self.projectDir=self.result=self.dest=None;self.offset=0;self.length=0;self.stopAt=None
        self.savedRange=None;self.footer.hide();self.elapsed.clear()
        self.wave.load(self.src,total);self.wave.part=False;self.scope.button(0).setChecked(True);self.mode(0)
        self.after.setEnabled(False);self.go.setEnabled(True);self.open.setEnabled(False)
        self.filename.setToolTip(self.src.name)
        key=self.key()
        record=self.prefs.value(key,'') if restore else ''
        pending=self.prefs.value('remote/'+key,'') if restore else ''
        if record:
            try:
                start,end,mode,path,*savedPlace=json.loads(record)
                if not Path(path).is_file() and path.endswith('.mp4'):
                    path=str(Path(path).with_name('中文.wav'))
                if Path(path).is_file() and 0<=start<end<=total:
                    self.result=Path(path);self.offset=start;self.length=end-start;self.subs.button(mode).setChecked(True)
                    self.place.setVisible(mode!=2);self.align.parent().setVisible(mode!=2);self.align.button(savedPlace[0] if savedPlace else int('_顶部' in path)).setChecked(True)
                    if start or end<total:self.savedRange=(start,end);self.scope.button(1).setChecked(True);self.mode(1)
            except Exception:pass
        if pending and self.compute and self.compute.mode!='local':
            try:
                a,b,part=json.loads(pending)
                if 0<=a<b<=total:
                    self.scope.button(int(part)).setChecked(True)
                    self.mode(int(part))
                    if part:self.cut(a,b,0)
            except (ValueError,TypeError):pass
        if self.src==sample and self.src.parent==root and not self.result:
            files=list((root/'视频输出').glob('示例课件*/中文配音_中文字幕.mp4'))
            if files:self.result=files[0];self.length=total
        if self.result:self.dest=self.result.parent;self.open.setEnabled(True);self.after.setEnabled(True)
        self.refreshAssets()
        self.switch(False,self.wave.a);self.prefs.setValue('last',str(self.src))
    def key(self):
        return 'file/'+hashlib.sha256(str((self.src,self.src.stat().st_mtime_ns)).encode()).hexdigest()[:18]
    def compareSwitch(self):
        if self.after.isEnabled():self.switch(not self.after.isChecked())
    def switch(self,done,v=None):
        if not self.src or (done and not self.result):return
        playing=self.player.isPlaying()
        if v is None:v=self.wave.pos
        if done and not self.offset<=v<self.offset+self.length:v=self.offset
        self.stopAt=None;self.compare.button(int(done)).setChecked(True)
        self.stack.setCurrentIndex(1)
        self.pending=(v,playing);self.video.frame=None;self.video.glow=None;self.video.update()
        self.dubPlayer.stop()
        if self.audioPreview():
            self.dubOutput.setVolume(self.volume.value()/100);self.dubOutput.setMuted(self.audio.isMuted())
            self.dubPlayer.setSource(QUrl.fromLocalFile(str(self.result)))
            self.audio.setVolume(0)
        else:
            self.dubPlayer.setSource(QUrl())
            self.audio.setVolume(self.volume.value()/100)
        url=QUrl.fromLocalFile(str(self.result if done and not self.audioPreview() else self.src))
        if self.player.source()==url:self.loaded(QMediaPlayer.LoadedMedia)
        else:self.player.setSource(url)
    def loaded(self,s):
        if s not in (QMediaPlayer.LoadedMedia,QMediaPlayer.BufferedMedia) or self.pending is None:return
        v,playing=self.pending;self.pending=None
        ms=max(0,v-self.videoOffset())
        self.player.play()
        if not playing:self.player.pause()
        self.player.setPosition(ms);self.position(ms);self.syncAudio()
        if not playing:QTimer.singleShot(240,self.ensureFrame)
    def ensureFrame(self):
        if self.player.isPlaying() or self.pending or self.video.frame is not None:return
        ms=self.player.position()
        try:
            with av.open(self.player.source().toLocalFile()) as c:
                st=c.streams.video[0];c.seek(int(ms/1000/st.time_base),stream=st)
                for frame in c.decode(st):
                    if frame.time>=ms/1000-.03:break
                arr=frame.to_ndarray(format='rgb24')
                self.video.frame=QImage(arr.data,frame.width,frame.height,arr.strides[0],QImage.Format_RGB888).copy()
                self.video.glow=self.video.frame.scaled(9,6,Qt.IgnoreAspectRatio,Qt.SmoothTransformation)
                self.video.update()
        except Exception:pass
    def reveal(self):
        if self.dest and self.dest.exists():os.startfile(self.dest)
    def refresh_model(self):
        try:
            c=llm.load();self.tag=c.tag()
            self.settings.setToolTip('翻译服务、动效与算力   ·   '+c.model+'  ·  '+(c.effort or '默认'));return True
        except llm.Error:
            self.tag=None;return False

    def scopeArgs(self):
        return self.wave.a/1000,(self.wave.b-self.wave.a)/1000 if self.wave.part else 0.

    def refreshCompute(self):
        try:self.compute=remote_config.load()
        except remote_config.RemoteError:self.compute=None
        self.settings.setText('设置' if not self.compute or self.compute.mode=='local'
                              else self.compute.label+'  ·  设置')

    def updateBadge(self):
        item=available(self.prefs)
        self.newVersion.setVisible(bool(item and not self.busy and self.prefs.value('updates/auto',True,type=bool)))
        if item:self.newVersion.setToolTip('查看声映 '+item.tag+' 的更新内容')

    def refreshAssets(self):
        self.assetTimer.stop()
        if not self.src or self.busy:return
        try:
            dest=project(folders(self.src,*self.scopeArgs()),self.tag)
        except OSError:
            dest=None
        ready=current(dest,NAMES)
        self.remotePending=bool(self.compute and self.compute.mode!='local' and not ready and dest and
                                (dest/'remote.pending').exists())
        self.projectDir=dest if ready else None
        self.go.setText('导出' if ready else '继续远程配音' if self.remotePending else
                        '远程配音' if self.compute and self.compute.mode!='local' else '生成配音')
        self.go.setProperty('motion','export' if ready else 'voice')
        self.go.setIcon(icon('export' if ready else 'logo','#291e48'))
        self.go.setToolTip('导出视频、音频或字幕' if ready else '自动保存配音与字幕')
        self.savedLabel.setText('配音已保存' if ready else '配音时长')
        self.savedLabel.setStyleSheet('color:#a9dccb' if ready else '')
        if ready:
            self.dest=dest;self.open.setEnabled(True)
            if not self.result or self.offset!=self.wave.a or self.length!=self.wave.b-self.wave.a:
                if self.after.isChecked():self.switch(False,self.wave.a)
                self.result=dest/'中文.wav';self.offset=self.wave.a;self.length=self.wave.b-self.wave.a
                self.after.setEnabled(True)
        self.after.setText('配音' if self.result and self.result.suffix.lower()=='.wav' else '成片')

    def configure(self):
        self.player.pause()
        dlg=Settings(self)
        if self.busy:
            dlg.tabs.g.button(0).setEnabled(False)
            dlg.tabs.g.button(2).setEnabled(False)
            dlg.tabs.g.button(3).setEnabled(False)
            dlg.changePage(1)
        self.sig.obscured=True;self.sig.syncTimer()
        try:ok=dlg.exec()
        finally:
            self.sig.obscured=False;self.sig.syncTimer()
            dlg.deleteLater()
        if ok:
            self.sig.setEffect(preference(self.prefs))
            self.refreshCompute()
            self.updateBadge()
        valid=self.refresh_model();self.refreshAssets()
        return ok and valid

    def syncMotion(self):
        if self.busy and not self.sig.waiting:
            m=self.sig.motion
            self.wave.activity=(m,self.bar.displayed(time.monotonic())/100)
            self.bar.motion=m
        else:
            self.wave.activity=None
            self.bar.motion=None
        self.wave.update()

    def controls(self,busy):
        self.busy=busy;self.wave.editable=not busy
        self.updateBadge()
        for b in [self.add,self.cutIn,self.cutOut,*self.edits,*self.scope.buttons(),*self.subs.buttons(),*self.align.buttons()]:b.setEnabled(not busy)
        self.go.kind='stop' if busy else 'primary'
        self.bar.active(busy)
        self.editor.setVisible(not busy);self.summary.setVisible(busy)
        self.right.setStretch(self.spacer,0 if busy else 1)
        if busy:
            self.go.setText('停止处理');self.go.setIcon(QIcon());self.go.setToolTip('停止任务，保留已经生成的配音')
            self.scopeNote.setText(self.scope.checkedButton().text())
            subtitle=self.subs.checkedButton().text()
            if self.subs.checkedId()!=2:subtitle+='  ·  '+self.align.checkedButton().text()
            layout=getattr(self,'options',{}).get('layout')
            if layout:
                label='自定义' if layout.get('custom') or layout.get('gap') else '字幕位置'
                subtitle=self.subs.checkedButton().text()+'  ·  '+label
            self.subsNote.setText(subtitle)
            self.sig.setEffect(preference(self.prefs))
        else:self.refreshAssets()
        self.sig.setActive(busy,'encode' if self.action=='export' else 'extract')
        self.syncMotion()
        self.arrange()

    def captionKey(self):
        return (f'caption/{self.key()}/{self.wave.a}-{self.wave.b}/'
                f'{self.subs.checkedId()}-{self.align.checkedId()}')

    def savedLayout(self):
        try:return Layout.parse(json.loads(self.prefs.value(self.captionKey(),'')))
        except (ValueError,TypeError,OverflowError):return None

    def detachRemote(self):
        self.disconnected=True
        self.cancel=True
        self.proc.kill()
        self.proc.waitForFinished(2500)

    def remoteChoice(self,closing=False):
        from ui_kit import Sheet
        dlg=Sheet(self)
        dlg.setFixedWidth(516)
        dlg.title('远程配音仍在运行')
        text='断开后由服务器继续配音。重新打开相同视频和选段，即可同步结果。'
        if self.options.get('power'):text+=' 断开会取消本次自动关机。'
        note=QLabel(text);note.setWordWrap(True);dlg.v.addWidget(note)
        line=row(dlg.v)
        btn(line,'返回',dlg.reject)
        line.addStretch()
        btn(line,'停止远程任务',lambda:dlg.done(2),'danger')
        btn(line,'断开并退出' if closing else '仅断开连接',dlg.accept,'save')
        answer=dlg.exec()
        dlg.deleteLater()
        if not self.busy or not self.remoteRunning:return not self.busy
        if answer==1:
            self.detachRemote()
            return not self.busy
        if answer==2:
            (Path(self.retryFolder.path())/'stop').touch()
            self.status(self.bar.progress,'正在请求远程停止…')
        return False

    def start(self):
        if self.busy:
            if self.remoteRunning:
                self.remoteChoice()
                return
            if notify(self,'停止当前任务？','已完成的片段会保留，下次可从这里继续。','停止并保留进度') and self.busy:
                self.cancel=True
                pid=self.proc.processId()
                if pid:sp.run(['taskkill','/T','/F','/PID',str(pid)],creationflags=sp.CREATE_NO_WINDOW,capture_output=True)
            return
        if not self.src:return
        self.player.pause()
        wasReady=self.projectDir is not None
        self.refreshAssets()
        if wasReady and not self.projectDir:
            self.status(0,'素材已变动，请重新生成配音')
            return
        if not self.projectDir and not self.refresh_model() and not self.configure():return
        self.refreshAssets()
        authorization=None
        if self.projectDir:
            default=self.prefs.value('exportFolder',str(root/'导出'))
            dlg=ExportSheet(self,default,self.subs.checkedId(),self.align.checkedId(),icon,self.savedLayout())
            accepted=dlg.exec()
            items=dlg.items();directory=str(dlg.directory)
            layout=dlg.layoutOptions()
            dlg.deleteLater()
            if not accepted or not items:return
            options=dict(action='export',project=self.projectDir.name,items=items,directory=directory)
            if layout:options['layout']=layout
        else:
            options=dict(action='generate')
            if not self.compute:
                notify(self,'需要重新连接','请在设置的算力页检查设备配置。')
                return
            if self.compute.mode!='local':
                dlg=RemoteRun(self,self.compute,self.remotePending)
                accepted=dlg.exec()
                authorization=dlg.authorization() if accepted else None
                dlg.deleteLater()
                if not accepted:return
                options.update(remote=self.compute.fingerprint,power=bool(authorization))
        self.launch(options,authorization)

    def launch(self,options,authorization=None):
        self.retryFolder=QTemporaryDir()
        if options.get('remote'):
            if not self.retryFolder.isValid():
                notify(self,'无法启动','请检查本机临时目录权限。')
                return
            if authorization:
                try:remote_config.secure_write(Path(self.retryFolder.path())/'power.dpapi',authorization)
                except (llm.Error,OSError):
                    notify(self,'无法启动','无法加密本次关机授权。')
                    return
        self.remoteRunning=False;self.disconnected=False;self.powerMessage=''
        self.translationError=False
        self.action=options['action'];self.options=options
        self.startms=self.wave.a;self.endms=self.wave.b
        if self.after.isChecked():self.switch(False,self.startms)
        self.controls(True);self.cancel=False;self.err='';self.buffer=b'';self.saved={};self.staged=[]
        self.after.setEnabled(False);self.open.setEnabled(False)
        self.resetRetry();self.estimate.reset();self.t=time.monotonic();self.timer.start()
        self.status(0,'准备配音' if self.action=='generate' else '准备导出');self.tick()
        self.proc=QProcess(self);self.proc.setProcessChannelMode(QProcess.MergedChannels)
        env=QProcessEnvironment.systemEnvironment()
        if self.retryFolder.isValid():env.insert('SHENGYING_RETRY_DIR',self.retryFolder.path())
        self.proc.setProcessEnvironment(env)
        self.proc.readyReadStandardOutput.connect(self.read);self.proc.finished.connect(self.finish)
        self.proc.errorOccurred.connect(lambda e:self.finish(1) if e==QProcess.FailedToStart else None)
        logfile='导出记录.log' if self.action=='export' else '视频处理.log'
        self.log=(root/logfile).open('w',encoding='utf8',buffering=1)
        self.proc.start(str(root/'.dub/venv/Scripts/python.exe'),['-X','utf8','-u',str(root/'video_job.py'),str(self.src),
            *map(str,self.scopeArgs()),['zh','both','off'][self.subs.checkedId()],['bottom','top'][self.align.checkedId()],
            json.dumps(options,ensure_ascii=False)])

    def read(self):
        self.buffer+=bytes(self.proc.readAllStandardOutput())
        while b'\n' in self.buffer:
            raw,self.buffer=self.buffer.split(b'\n',1);t=raw.decode('utf8','replace').strip()
            print(time.strftime('%H:%M:%S'),t,file=self.log)
            try:
                if t.startswith('RETRY '):self.retryEvent(json.loads(t[6:]))
                elif t.startswith('STEP '):self.step(json.loads(t[5:]))
                elif t.startswith('REMOTE '):
                    self.remoteRunning=t=='REMOTE running'
                    if self.remoteRunning:
                        self.prefs.setValue('remote/'+self.key(),json.dumps([self.startms,self.endms,self.wave.part]))
                        self.prefs.sync()
                        self.go.setText('管理远程任务')
                        self.go.setToolTip('断开连接或停止远程配音')
                    else:
                        self.go.setText('停止处理')
                        if t=='REMOTE stopped':self.cancel=True
                elif t.startswith('POWER '):self.powerMessage=t[6:]
                elif t.startswith('DEST '):self.dest=Path(t[5:]);self.open.setEnabled(True)
                elif t.startswith('STAGING '):self.staged.append(Path(t[8:]))
                elif t.startswith('SAVED '):self.saved={k:Path(v) for k,v in json.loads(t[6:]).items()}
                elif t.startswith('TRANSLATION_ERROR '):
                    self.err=t.split(' ',1)[1]
                    self.translationError=True
                elif t.startswith('ERROR '):self.err=t[6:]
            except (ValueError,TypeError,KeyError):pass

    def finish(self,code,*_):
        if not self.busy:return
        self.read();self.log.close();self.timer.stop();self.resetRetry();self.retryFolder=None
        self.estimate.reset();self.tick()
        self.controls(False);self.proc.deleteLater()
        self.after.setEnabled(bool(self.result))
        if self.action=='export':
            directory=Path(self.options['directory']).resolve()
            for tmp in self.staged:
                if tmp.parent==directory and tmp.name.startswith('.shengying-'):
                    try:tmp.unlink(missing_ok=True)
                    except OSError:pass
        generated=self.action=='generate'
        self.remoteRunning=False
        success=(current(self.saved.get('generate'),NAMES) if generated else
                 set(self.saved)==set(self.options['items']) and all(f.is_file() for f in self.saved.values()))
        if self.cancel:
            self.status(0,'已断开 · 远程任务继续运行' if self.disconnected else '已停止')
        elif code or not success:
            if getattr(self,'translationError',False):
                from ui_kit import Notice
                title='翻译失败'
                self.status(self.bar.progress,title)
                dlg=Notice(self,title,self.err,'翻译设置')
                dlg.keep.setText('关闭')
                dlg.ok.kind='save'
                accepted=dlg.exec()
                dlg.deleteLater()
                if accepted:self.configure()
                return
            title='配音失败' if generated else '导出失败'
            self.status(0,title);notify(self,title,self.err or '请查看'+Path(self.log.name).name)
        else:
            if 'video' in self.saved:
                if 'layout' in self.options:
                    self.prefs.setValue(self.captionKey(),json.dumps(self.options['layout']))
                else:self.prefs.remove(self.captionKey())
            if generated or 'video' in self.saved:
                self.result=self.saved['generate']/'中文.wav' if generated else self.saved['video']
                self.offset=self.startms;self.length=self.endms-self.startms
                self.prefs.setValue(self.key(),json.dumps([self.startms,self.endms,self.subs.checkedId(),str(self.result),self.align.checkedId()]))
                self.after.setText('配音' if generated else '成片')
                self.after.setEnabled(True);self.player.pause();self.switch(True,self.offset)
            if generated:
                self.prefs.remove('remote/'+self.key())
                self.dest=self.saved['generate']
                text='配音与字幕已保存'
                if self.powerMessage:text+=' · '+self.powerMessage
            else:
                self.dest=next(iter(self.saved.values())).parent
                self.prefs.setValue('exportFolder',str(self.dest))
                text='已导出   ·   '+'、'.join(LABELS[k] for k in self.saved)
            self.open.setEnabled(True)
            self.status(100,text)
            if 'video' in self.saved:self.hub.exported()
    def closeEvent(self,e):
        if self.busy and self.remoteRunning:
            if not self.remoteChoice(True):
                e.ignore()
                return
        if self.busy:e.ignore();notify(self,'正在导出' if self.action=='export' else '正在配音','请先停止任务或最小化窗口。')
        else:self.dubPlayer.stop();self.player.stop()
if __name__=='__main__':
    app_identity()
    app=QApplication(sys.argv);app.setStyle('Fusion');app.setStyleSheet(style)
    app.setApplicationVersion(VERSION)
    lock=QLockFile(str(root/'.dub/video.lock'))
    if not lock.tryLock(0):notify(None,'声映','工作台已打开。');sys.exit()
    w=Studio();w.show()
    p=Path(sys.argv[1]) if len(sys.argv)>1 else Path(w.prefs.value('last',str(sample)))
    if p.is_file():w.load(p)
    w.hub.start()
    result=app.exec()
    if w.hub.restart:
        w.prefs.sync()
        lock.unlock()
        args=['-X','utf8',str(root/'studio.py')]
        if w.src:args.append(str(w.src))
        if not QProcess.startDetached(sys.executable,args,str(root))[0]:
            notify(None,'更新已安装','请重新打开工作台。')
    sys.exit(result)
