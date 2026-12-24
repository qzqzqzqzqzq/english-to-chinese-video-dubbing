import sys,threading,queue
from PySide6.QtCore import Qt,QTimer,QSettings
from PySide6.QtWidgets import (QApplication,QWidget,QStackedWidget,QVBoxLayout,QHBoxLayout,QLineEdit,QLabel,QComboBox)
import translator as tr
import remote_config
from compute_ui import ComputePage
from project_ui import About
from ui_kit import Sheet,Button,Segments,app_identity
from motion import MotionCard, STAGES, EFFECT_KEY, EFFECTS, preference
from PySide6.QtGui import QIcon,QIntValidator
from pathlib import Path
class Settings(Sheet):
    def __init__(self,parent=None):
        super().__init__(parent)
        self.prefs=parent.prefs if hasattr(parent,'prefs') else QSettings('ShengYing','Video')
        self.initialEffect=preference(self.prefs)
        self.setFixedWidth(594)
        self.setWindowIcon(QIcon(str(Path(__file__).resolve().parent/"assets/shengying.ico")))
        self.setStyleSheet(self.styleSheet()+"""

        QLineEdit,QComboBox{font:14px 'Segoe UI Variable Text','MiSans','Noto Sans SC';border:1px solid #393946;background:#12131b;border-radius:7px;padding:8px;color:#eaeaf4}
        QComboBox QAbstractItemView{background:#252634;color:white;selection-background-color:#514477}
        QComboBox QLineEdit{border:none;padding:0}
        QLineEdit:focus,QComboBox:focus{border-color:#b8a5ff}
        QComboBox::drop-down{width:25px;border:0}
        QComboBox::down-arrow{image:url(assets/dropdown.svg);width:14px;height:14px}
        QLineEdit:disabled,QComboBox:disabled{color:#9799ae}
        """)
        try:c=tr.load()
        except tr.Error:c=tr.Config()
        self.v.setSpacing(11);self.title("设置")
        self.tabs=Segments(['翻译服务','动效','算力','关于'],self.changePage)
        self.tabs.setFixedWidth(374)
        header=self.v.itemAt(0).widget().layout()
        header.insertWidget(1,self.tabs)
        header.insertStretch(2,1)
        self.pages=QStackedWidget()
        self.v.addWidget(self.pages,1)
        service=QWidget()
        form=QVBoxLayout(service);form.setContentsMargins(0,0,0,0);form.setSpacing(9)
        self.pages.addWidget(service)
        def text(t):
            l=QLabel(t);l.setWordWrap(True);l.setTextFormat(Qt.PlainText);form.addWidget(l);return l
        def row():
            h=QHBoxLayout();form.addLayout(h);return h
        def button(h,t,fn):
            b=Button(t,"save" if t=="保存配置" else "normal");h.addWidget(b);b.clicked.connect(fn);return b
        self.drafts=tr.profiles()
        self.provider=c.provider
        self.providers=Segments(['OpenAI','Anthropic','Google Gemini'],self.switchProvider)
        self.providers.g.button(tr.PROVIDERS.index(self.provider)).setChecked(True)
        form.addWidget(self.providers)
        text('服务地址   ·   Base URL')
        self.url=QLineEdit(c.url);form.addWidget(self.url)
        text('密钥   ·   API Key')
        self.key=QLineEdit(c.key);self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText('保存时由当前 Windows 账户加密')
        h=row();h.addWidget(self.key,1)
        self.eye=button(h,'显示',self.reveal)
        text('模型名称')
        h=row();self.model=QComboBox();self.model.setEditable(True);self.model.setInsertPolicy(QComboBox.NoInsert)
        self.model.lineEdit().setPlaceholderText('获取列表或手动输入模型 ID');self.model.setEditText(c.model)
        self.model.setMinimumWidth(250);self.model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        h.addWidget(self.model,1);self.refresh=button(h,'获取模型',lambda:self.send(True))
        h=row();h.addWidget(QLabel('接口类型'),12);h.addWidget(QLabel('思考强度'),10);h.addWidget(QLabel('每批原文字符数'),10)
        h=row();self.api=QComboBox();h.addWidget(self.api,12)
        self.effort=QComboBox()
        h.addWidget(self.effort,10)
        self.batch_chars=QComboBox()
        self.batch_chars.setEditable(True)
        self.batch_chars.setInsertPolicy(QComboBox.NoInsert)
        self.batch_chars.setValidator(QIntValidator(1,2147483647,self.batch_chars))
        self.batch_chars.addItems(['2000','5000','10000','15000','20000','30000'])
        self.batch_chars.setToolTip('可直接输入上限。按原文字符计数，包含空格和标点，优先在句末换批。')
        self.batch_chars.setAccessibleName('每批原文字符数')
        h.addWidget(self.batch_chars,10)
        self.status=text('')
        self.status.setMinimumHeight(42);self.status.setStyleSheet('color:#c3b9e7;background:#262438;padding:9px;border-radius:6px')
        self.setService(c)
        self.model.currentTextChanged.connect(lambda _:self.fillEfforts(self.effort.currentData()))
        self.originalConfig=self.config()
        self.setupMotion()
        self.compute=ComputePage()
        self.pages.addWidget(self.compute)
        self.about=About(self,getattr(parent,'hub',None))
        self.pages.addWidget(self.about)
        h=QHBoxLayout();self.v.addLayout(h)
        self.test=button(h,'测试翻译',lambda:self.send(False))
        self.cycleButton=button(h,'暂停轮播',self.toggleCycle)
        self.cycleButton.hide()
        h.addStretch()
        button(h,'取消',self.reject);self.save=button(h,'保存配置',self.commit);self.save.setObjectName('save')
        self.q=queue.Queue();self.timer=QTimer(self);self.timer.timeout.connect(self.poll)
        self.compute.busyChanged.connect(self.busy)
    def switchProvider(self,index):
        name=tr.PROVIDERS[index]
        if self.provider==name:return
        old=self.config()
        self.drafts[self.provider]=old
        self.provider=name
        self.setService(self.drafts.get(name,tr.Config(url=tr.BASES[name],
                        api='responses' if name=='openai' else name,
                        batch_chars=old.batch_chars or tr.DEFAULT_BATCH_CHARS)))

    def setService(self,c):
        self.api.clear()
        for kind in (('responses','chat') if c.provider=='openai' else (c.api,)):
            self.api.addItem(tr.FORMATS[kind],kind)
        self.api.setCurrentIndex(self.api.findData(c.api))
        self.api.setEnabled(self.api.count()>1)
        self.url.setText(c.url)
        self.key.setEchoMode(QLineEdit.Password)
        self.eye.setText('显示')
        self.key.setText(c.key)
        self.model.clear()
        self.model.setEditText(c.model)
        self.fillEfforts(c.effort)
        preset=self.batch_chars.findText(str(c.batch_chars))
        self.batch_chars.setCurrentIndex(preset)
        if preset<0:self.batch_chars.setEditText(str(c.batch_chars))
        self.status.setText('测试翻译会发送一句示例，按服务商标准计费。')

    def fillEfforts(self,selected):
        labels=dict(zip(tr.EFFORTS,['模型默认','关闭','最少','低','中','高','极高','最大']))
        self.effort.clear()
        for val in tr.efforts(self.api.currentData(),self.model.currentText()):
            self.effort.addItem(labels[val]+('  ·  '+val if val else ''),val)
        self.effort.setCurrentIndex(max(0,self.effort.findData(selected)))
    def setupMotion(self):
        page=QWidget()
        self.pages.addWidget(page)
        layout=QVBoxLayout(page);layout.setContentsMargins(0,0,0,0);layout.setSpacing(11)
        self.effects=Segments(['粒子光球','流体光带'],lambda i:self.preview.setEffect(EFFECTS[i]))
        self.effects.g.button(EFFECTS.index(self.initialEffect)).setChecked(True)
        layout.addWidget(self.effects)
        self.preview=MotionCard(self.initialEffect,preview=True)
        layout.addWidget(self.preview,1)
        self.stages=Segments(['提取','识别','翻译','配音','对齐','导出'],self.selectStage)
        layout.addWidget(self.stages)
        self.cycle=QTimer(self);self.cycle.setInterval(4200)
        self.cycle.timeout.connect(self.nextStage)
        self.autoCycle=True
        self.showStage(2)

    def changePage(self,index):
        self.tabs.g.button(index).setChecked(True)
        self.pages.setCurrentIndex(index)
        self.test.setVisible(index==0)
        self.cycleButton.setVisible(index==1)
        self.syncCycle()

    def showStage(self,index):
        self.stages.g.button(index).setChecked(True)
        self.preview.setStage(STAGES[index])

    def nextStage(self):
        self.showStage((self.stages.g.checkedId()+1)%len(STAGES))

    def selectStage(self,index):
        self.autoCycle=False
        self.syncCycle()
        self.showStage(index)

    def syncCycle(self):
        self.cycleButton.setText('暂停轮播' if self.autoCycle else '自动轮播')
        if self.autoCycle and self.preview.isVisible():self.cycle.start()
        else:self.cycle.stop()

    def toggleCycle(self):
        self.autoCycle=not self.autoCycle
        if self.autoCycle:self.nextStage()
        self.syncCycle()

    def showEvent(self,event):
        super().showEvent(event)
        self.syncCycle()

    def hideEvent(self,event):
        self.cycle.stop()
        self.compute.shutdown()
        super().hideEvent(event)

    def reveal(self):
        hidden=self.key.echoMode()==QLineEdit.Password
        self.key.setEchoMode(QLineEdit.Normal if hidden else QLineEdit.Password)
        self.eye.setText('隐藏' if hidden else '显示')
    def config(self):
        value,valid=self.batch_chars.validator().locale().toInt(self.batch_chars.currentText().strip())
        return tr.Config(self.url.text().strip(),self.key.text().strip(),self.model.currentText().strip(),self.effort.currentData(),self.api.currentData(),value if valid else 0)
    def pendingEdits(self):
        return (self.config()!=self.originalConfig or self.compute.profile()!=self.compute.original
                or EFFECTS[self.effects.g.checkedId()]!=self.initialEffect
                or self.about.auto.isChecked()!=self.prefs.value('updates/auto',True,type=bool))
    def commit(self):
        if self.compute.running:return
        try:
            compute=self.compute.validate()
        except remote_config.RemoteError as exc:
            self.changePage(2)
            self.compute.status.setText(str(exc))
            return
        effect=EFFECTS[self.effects.g.checkedId()]
        config=self.config()
        # An appearance-only edit must work before the first service is configured.
        if config!=self.originalConfig or (self.pages.currentIndex()==0 and effect==self.initialEffect and compute==self.compute.original):
            try:config.save()
            except (tr.Error,OSError) as e:
                self.changePage(0)
                self.status.setText(str(e))
                return
        if compute!=self.compute.original:
            try:compute.save()
            except (tr.Error,OSError,remote_config.RemoteError):
                self.changePage(2)
                self.compute.status.setText('无法保存算力配置，请检查 Windows 用户权限。')
                return
        if effect!=self.initialEffect:
            self.prefs.setValue(EFFECT_KEY,effect)
        if self.about.auto.isChecked()!=self.prefs.value('updates/auto',True,type=bool):
            self.prefs.setValue('updates/auto',self.about.auto.isChecked())
        self.prefs.sync()
        self.accept()
    def busy(self,b):
        self.tabs.setEnabled(not b)
        for w in [self.providers,self.url,self.key,self.model,self.effort,self.batch_chars,self.save,self.test,self.refresh]:w.setEnabled(not b)
        self.api.setEnabled(not b and self.api.count()>1)
    def send(self,listing):
        c=self.config()
        try:c.validate(listing)
        except tr.Error as e:self.status.setText(str(e));return
        self.busy(True);self.status.setText('正在获取模型…' if listing else '正在测试翻译…')
        q=self.q
        def job():
            try:q.put(('models',tr.models(c)) if listing else ('test',tr.test(c)))
            except tr.Error as e:q.put(('error',str(e)))
            except Exception:q.put(('error','请求失败，请检查服务地址和返回格式。'))
        threading.Thread(target=job,daemon=True).start();self.timer.start(100)
    def poll(self):
        if self.q.empty():return
        self.timer.stop();self.busy(False)
        kind,data=self.q.get()
        if kind=='models':
            old=self.model.currentText().strip()
            effort=self.effort.currentData()
            self.model.clear();self.model.addItems(data)
            self.model.setEditText(old)
            self.fillEfforts(effort)
            self.status.setText(f'已获取 {len(data)} 个模型，请选择支持文本翻译的模型。')
            if self.model.isVisible():self.model.showPopup()
        elif kind=='test':self.status.setText('连接成功，示例译文为「'+data[:75]+'」')
        else:self.status.setText(data)
if __name__=='__main__':
    app_identity()
    app=QApplication(sys.argv);app.setStyle('Fusion')
    sys.exit(0 if Settings().exec() else 1)
