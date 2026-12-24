"""Release checks, in-app update confirmation and optional project support."""
import math
import queue
import threading
import time

from PySide6.QtCore import Qt, QObject, QTimer, Signal, QPointF, QRectF, QUrl, QSize
from shiboken6 import isValid
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF, QRadialGradient, QDesktopServices
from PySide6.QtWidgets import (QApplication, QWidget, QLabel, QHBoxLayout, QVBoxLayout,
                               QPlainTextEdit, QFrame)

import project_service as service
from compute_ui import Switch
from ui_kit import Button, Sheet, tween, run


def background(owner,work,done):
    """Use the GUI thread only for displaying the result."""
    result=queue.SimpleQueue()
    timer=QTimer(owner)
    def collect():
        try:value,error=result.get_nowait()
        except queue.Empty:return
        timer.stop()
        timer.deleteLater()
        done(value,error)
    def worker():
        try:result.put((work(),None))
        except service.ProjectError as exc:result.put((None,str(exc)))
        except Exception:result.put((None,'操作未完成，请稍后再试。'))
    timer.timeout.connect(collect)
    timer.start(80)
    threading.Thread(target=worker,daemon=True).start()


def label(text,color='#b9bbce',size=14):
    w=QLabel(text)
    w.setTextFormat(Qt.PlainText)
    w.setWordWrap(True)
    w.setStyleSheet(f'color:{color};font-size:{size}px')
    return w


def row(layout):
    line=QHBoxLayout()
    line.setSpacing(10)
    layout.addLayout(line)
    return line


def button(line,text,callback,kind='normal'):
    b=Button(text,kind)
    b.clicked.connect(callback)
    line.addWidget(b)
    return b


def open_page(url):
    return QDesktopServices.openUrl(QUrl(url))


def invite_due(prefs):
    if prefs.value('project/asked',False,type=bool):return False
    count=prefs.value('project/videos',0,type=int)+1
    prefs.setValue('project/videos',count)
    return count>=3


class StarArt(QWidget):
    def __init__(self):
        super().__init__()
        self.setFixedHeight(113)
        self.level=0.
        self.flash=tween(self,self.animate,650)

    def animate(self,value):
        self.level=value
        self.update()

    def paintEvent(self,event):
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            p.translate(self.width()/2,self.height()/2)
            t=self.level
            glow=QRadialGradient(0,0,56)
            glow.setColorAt(0,QColor(248,178,80,int(44+50*t)))
            glow.setColorAt(1,Qt.transparent)
            p.fillRect(QRectF(-102,-60,204,120),glow)
            for i in range(12):
                a=i*math.pi/6+.24
                d=42+12*(i%2)+16*t
                p.setPen(QPen(QColor('#c9b0ff' if i%2 else '#ffdc93'),1.9,Qt.SolidLine,Qt.RoundCap))
                pt=QPointF(1.54*d*math.cos(a),.8*d*math.sin(a))
                p.drawLine(pt,pt*(1.05+.17*math.sin(t*math.pi)))
            r=30+6*math.sin(t*math.pi)
            star=QPolygonF()
            for i in range(10):
                a=i*math.pi/5-math.pi/2
                star.append(QPointF(math.cos(a),math.sin(a))*r*(.53 if i%2 else 1))
            p.setPen(QPen(QColor('#ffe1a6'),3,Qt.SolidLine,Qt.RoundCap,Qt.RoundJoin))
            p.setBrush(QColor(255,199,92,round(40+215*t)))
            p.drawPolygon(star)


class Support(Sheet):
    def __init__(self,parent,account,starred):
        super().__init__(parent)
        self.setFixedWidth(484)
        self.title('支持声映')
        self.account=account
        self.art=StarArt()
        self.v.addWidget(self.art)
        self.head=label('喜欢这次的配音吗？','#f7f4ff',19)
        self.head.setAlignment(Qt.AlignCenter)
        self.v.addWidget(self.head)
        self.info=label('')
        self.info.setAlignment(Qt.AlignCenter)
        self.v.addWidget(self.info)
        link=label(service.REPO,'#aca2ca',12)
        link.setAlignment(Qt.AlignCenter)
        self.v.addWidget(link)
        line=row(self.v)
        line.addStretch()
        self.dismiss=button(line,'不用了',self.reject)
        self.go=button(line,'在 GitHub 上 Star',self.submit,'save')
        if starred:self.thanks()
        elif account:
            self.info.setText(f'点击后将使用 GitHub 账号 @{account} 为声映点亮一颗星。')
        else:self.web('如果声映帮你节省了时间，欢迎到 GitHub 给项目点一颗星。')

    def web(self,message):
        self.account=''
        self.info.setText(message)
        self.go.setText('打开 GitHub')
        self.go.setEnabled(True)

    def submit(self):
        if not self.account:
            if open_page(service.HOME):self.accept()
            else:self.info.setText('浏览器未能打开，请在 GitHub 搜索下方仓库。')
            return
        account=self.account
        self.go.setDisabled(True)
        self.go.setText('正在提交…')
        background(self,lambda:service.star_after_click(account),self.finishedStar)

    def finishedStar(self,ok,error):
        if ok:self.thanks()
        else:self.web('未能确认 Star 状态，可以前往 GitHub 查看。')

    def thanks(self):
        self.head.setText('已点亮，感谢支持')
        self.info.setText('你已为声映点过 Star。')
        self.go.hide()
        self.dismiss.setText('完成')
        run(self.art.flash,0.,1.)


def support(parent,prefs,state,automatic=False):
    account,starred=state
    prefs.setValue('project/asked',True)
    prefs.sync()
    if starred and automatic:return
    dlg=Support(parent,account,starred)
    dlg.exec()
    dlg.deleteLater()


def available(prefs):
    tag=prefs.value('updates/latest','')
    if not tag or tag==prefs.value('updates/skip',''):return None
    try:
        item=service.Release(tag,prefs.value('updates/notes',''))
        if item.newer:return item
    except service.ProjectError:
        pass
    return None


class ProjectHub(QObject):
    changed=Signal()
    def __init__(self,studio):
        super().__init__(studio)
        self.studio=studio
        self.checking=False
        self.asking=False
        self.restart=False
        self.clock=QTimer(self,interval=3600000)
        self.clock.timeout.connect(self.autoCheck)

    @property
    def prefs(self):
        return self.studio.prefs

    def start(self):
        self.clock.start()
        QTimer.singleShot(2300,self.autoCheck)

    def autoCheck(self):
        if not self.prefs.value('updates/auto',True,type=bool):return
        self.changed.emit()
        elapsed=time.time()-self.prefs.value('updates/attempt',0.,type=float)
        if 0<=elapsed<86400 or self.studio.busy:return
        self.check()

    def check(self,callback=None):
        if self.checking:
            if callback:callback(None,'正在检查更新，请稍后再试。')
            return
        self.checking=True
        self.prefs.setValue('updates/attempt',time.time())
        def checked(item,error):
            self.checking=False
            if not error:
                self.prefs.setValue('updates/latest',item.tag if item else '')
                self.prefs.setValue('updates/notes',item.notes if item else '')
                self.changed.emit()
            if callback:callback(item,error)
        background(self,service.latest,checked)

    def showUpdate(self,parent,item):
        if not item or self.studio.busy:return
        dlg=ReleaseSheet(parent,item)
        if parent is not self.studio and parent.pendingEdits():
            dlg.status.setText('请先保存刚才修改的设置，再更新并重启。')
            dlg.install.setEnabled(False)
        if dlg.exec():
            self.restart=True
            if parent is not self.studio:parent.reject()
            self.studio.close()
        elif dlg.skipped:
            self.prefs.setValue('updates/skip',item.tag)
            self.changed.emit()
        dlg.deleteLater()

    def exported(self):
        if self.asking or not invite_due(self.prefs):return
        self.asking=True
        def checked(state,error):
            self.asking=False
            w=self.studio
            if not state or self.prefs.value('project/asked',False,type=bool):return
            if not w.isVisible() or w.busy or w.isMinimized() or QApplication.activeModalWidget():return
            support(w,self.prefs,state,automatic=True)
        background(self,service.star_status,checked)


class ReleaseSheet(Sheet):
    def __init__(self,parent,item):
        super().__init__(parent)
        self.item=item
        self.skipped=False
        self.installing=False
        self.setFixedWidth(525)
        self.title('发现新版本')
        self.v.addWidget(label('声映    v'+service.VERSION+'    →    '+item.tag,'#c7b5ff',18))
        self.notes=QPlainTextEdit()
        self.notes.setReadOnly(True)
        self.notes.setPlainText(item.notes or '在 GitHub 查看此版本的变化。')
        self.notes.setFixedHeight(143)
        self.notes.setStyleSheet('background:#151620;border:0;border-radius:10px;color:#e0e0ef;padding:9px')
        self.v.addWidget(self.notes)
        git=(service.ROOT/'.git').exists() and service.executable('git')
        self.status=label('更新后会重新打开工作台。' if git else '在 GitHub 发布页下载新版本。')
        self.v.addWidget(self.status)
        line=row(self.v)
        self.skip=button(line,'跳过此版',self.skipVersion)
        line.addStretch()
        self.link=button(line,'发布页 ↗',lambda:open_page(item.page))
        self.install=button(line,'更新并重启',self.confirm,'save')
        self.install.setVisible(bool(git))
        if not git:self.link.kind='save'

    def skipVersion(self):
        self.skipped=True
        self.reject()

    def reject(self):
        if not self.installing:super().reject()

    def confirm(self):
        self.installing=True
        self.install.setDisabled(True)
        self.skip.setDisabled(True)
        self.status.setText('正在核对发布版本并下载更新…')
        item=self.item
        def update():
            latest=service.latest()
            if not latest or latest.tag!=item.tag:
                raise service.ProjectError('发布版本有变化，请重新检查更新。')
            service.install_release(item)
        background(self,update,self.complete)

    def complete(self,_,error):
        self.installing=False
        if error:
            self.status.setText(error)
            self.skip.setEnabled(True)
            self.install.setEnabled(True)
            self.adjustSize()
        else:self.accept()


class About(QWidget):
    def __init__(self,settings,hub):
        super().__init__()
        self.hub=hub
        self.prefs=settings.prefs
        layout=QVBoxLayout(self)
        layout.setContentsMargins(0,5,0,6)
        layout.setSpacing(12)
        card=QFrame()
        card.setObjectName('brand')
        card.setStyleSheet('QFrame#brand{border-radius:14px;background:qlineargradient('
                          'x1:0,y1:0,x2:1,y2:0,stop:0 #322750,stop:1 #1d2c48)}')
        header=QHBoxLayout(card)
        header.setContentsMargins(22,20,22,20)
        header.setSpacing(15)
        logo=QLabel()
        logo.setPixmap(settings.windowIcon().pixmap(QSize(54,54),self.devicePixelRatioF()))
        header.addWidget(logo)
        stack=QVBoxLayout()
        header.addLayout(stack,1)
        stack.addWidget(label('声映','#f7f4ff',22))
        stack.addWidget(label('英文视频转中文配音','#cfc6ef',13))
        self.version=label('v'+service.VERSION,'#d4c5ff',16)
        header.addWidget(self.version)
        layout.addWidget(card)
        layout.addSpacing(4)
        line=row(layout)
        line.addWidget(label('版本更新','#eeecf8',16),1)
        self.view=button(line,'查看更新',self.viewRelease)
        self.check=button(line,'检查更新',self.manual,'save')
        self.auto=Switch('启动时自动检查更新')
        self.auto.setChecked(self.prefs.value('updates/auto',True,type=bool))
        self.auto.moveThumb(float(self.auto.isChecked()))
        layout.addWidget(self.auto)
        self.info=label('每天最多检查一次，有新版时在工作台顶部提示。')
        layout.addWidget(self.info)
        layout.addStretch()
        line=row(layout)
        line.addWidget(label('开源项目','#eeecf8',16),1)
        button(line,'GitHub ↗',lambda:open_page(service.HOME))
        self.star=button(line,'支持声映',self.openSupport)
        layout.addWidget(label(service.REPO,'#aaa9c4',13))
        if hub:hub.changed.connect(self.sync)
        self.sync()

    def sync(self):
        item=available(self.prefs)
        self.view.setVisible(bool(item and self.hub))
        if item and self.hub:
            self.info.setText('新版本 '+item.tag+' 可用。')
        else:
            self.info.setText('每天最多检查一次，有新版时在工作台顶部提示。')

    def viewRelease(self):
        self.hub.showUpdate(self.window(),available(self.prefs))

    def manual(self):
        self.check.setDisabled(True)
        self.view.setDisabled(True)
        self.info.setText('正在检查 GitHub 发布版本…')
        def checked(item,error):
            if not isValid(self):return
            self.view.setEnabled(True)
            self.check.setEnabled(True)
            if not self.isVisible():return
            if error:self.info.setText(error)
            elif not item:self.info.setText('GitHub 暂无正式发布版本。')
            elif not item.newer:self.info.setText('当前已是最新版本。')
            elif self.hub:
                self.info.setText('发现新版本 '+item.tag)
                self.hub.showUpdate(self.window(),item)
            else:
                self.info.setText('发现新版本 '+item.tag+'，请从工作台检查并安装。')
        if self.hub:self.hub.check(checked)
        else:background(self,service.latest,checked)

    def openSupport(self):
        self.star.setDisabled(True)
        self.star.setText('正在检查…')
        def checked(state,error):
            self.star.setEnabled(True)
            self.star.setText('支持声映')
            if self.isVisible():support(self.window(),self.prefs,state or ('',None))
        background(self,service.star_status,checked)
