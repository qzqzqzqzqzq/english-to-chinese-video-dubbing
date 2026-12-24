import queue
import sys
import threading

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtGui import QIcon, QIntValidator
from PySide6.QtWidgets import QApplication, QComboBox, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

import shengying.infrastructure.compute.config as remote_config
import shengying.infrastructure.translation.config as tr
from shengying.infrastructure.translation import service as api
from shengying.paths import ROOT
from shengying.presentation.animations.motion import EFFECT_KEY, EFFECTS, STAGES, MotionCard, preference
from shengying.presentation.components.buttons import Button, Segments
from shengying.presentation.components.chrome import app_identity
from shengying.presentation.components.sheets import PageStack, Sheet
from shengying.presentation.dialogs.compute import ComputePage
from shengying.presentation.dialogs.project import About
from shengying.presentation.i18n import ui_text


class Settings(Sheet):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.prefs = parent.prefs if hasattr(parent, "prefs") else QSettings("ShengYing", "Studio")
        self.initialEffect = preference(self.prefs)
        self.setFixedWidth(594)
        self.setWindowIcon(QIcon(str(ROOT / "assets/shengying.ico")))
        self.setStyleSheet(
            self.styleSheet()
            + """

        QLineEdit,QComboBox{font:14px 'Segoe UI Variable Text','MiSans','Noto Sans SC';border:1px solid #393946;background:#12131b;border-radius:7px;padding:8px;color:#eaeaf4}
        QComboBox QAbstractItemView{background:#252634;color:white;selection-background-color:#514477}
        QComboBox QLineEdit{border:none;padding:0}
        QLineEdit:focus,QComboBox:focus{border-color:#b8a5ff}
        QComboBox::drop-down{width:25px;border:0}
        QComboBox::down-arrow{image:url("DROPDOWN_ICON");width:14px;height:14px}
        QLineEdit:disabled,QComboBox:disabled{color:#9799ae}
        """.replace("DROPDOWN_ICON", (ROOT / "assets/dropdown.svg").as_posix())
        )
        try:
            c = tr.load()
        except tr.Error:
            c = tr.Config()
        self.v.setSpacing(11)
        self.title(ui_text("app.settings"))
        self.tabs = Segments(
            [
                ui_text("settings.translation"),
                ui_text("settings.effects"),
                ui_text("settings.compute"),
                ui_text("settings.about"),
            ],
            self.changePage,
        )
        self.tabs.setFixedWidth(374)
        header = self.v.itemAt(0).widget().layout()
        header.insertWidget(1, self.tabs)
        header.insertStretch(2, 1)
        self.pages = PageStack()
        self.v.addWidget(self.pages, 1)
        service = QWidget()
        form = QVBoxLayout(service)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(9)
        self.pages.addWidget(service)

        def text(t):
            l = QLabel(t)
            l.setWordWrap(True)
            l.setTextFormat(Qt.PlainText)
            form.addWidget(l)
            return l

        def row():
            h = QHBoxLayout()
            form.addLayout(h)
            return h

        def button(h, t, fn, role="normal"):
            b = Button(t, role)
            h.addWidget(b)
            b.clicked.connect(fn)
            return b

        self.drafts = tr.profiles()
        self.provider = c.provider
        self.providers = Segments(["OpenAI", "Anthropic", "Google Gemini"], self.switchProvider)
        self.providers.g.button(tr.PROVIDERS.index(self.provider)).setChecked(True)
        form.addWidget(self.providers)
        text("服务地址   ·   Base URL")
        self.url = QLineEdit(c.url)
        form.addWidget(self.url)
        text("密钥   ·   API Key")
        self.key = QLineEdit(c.key)
        self.key.setEchoMode(QLineEdit.Password)
        self.key.setPlaceholderText("保存时由当前 Windows 账户加密")
        h = row()
        h.addWidget(self.key, 1)
        self.eye = button(h, ui_text("settings.show"), self.reveal)
        text(ui_text("settings.model"))
        h = row()
        self.model = QComboBox()
        self.model.setEditable(True)
        self.model.setInsertPolicy(QComboBox.NoInsert)
        self.model.lineEdit().setPlaceholderText(ui_text("settings.input"))
        self.model.setEditText(c.model)
        self.model.setMinimumWidth(250)
        self.model.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        h.addWidget(self.model, 1)
        self.refresh = button(h, ui_text("settings.list"), lambda: self.send(True))
        h = row()
        h.addWidget(QLabel(ui_text("settings.api")), 12)
        h.addWidget(QLabel(ui_text("settings.effort")), 10)
        h.addWidget(QLabel(ui_text("settings.batch")), 10)
        h = row()
        self.api = QComboBox()
        h.addWidget(self.api, 12)
        self.effort = QComboBox()
        h.addWidget(self.effort, 10)
        self.batch_chars = QComboBox()
        self.batch_chars.setEditable(True)
        self.batch_chars.setInsertPolicy(QComboBox.NoInsert)
        self.batch_chars.setValidator(QIntValidator(1, 2147483647, self.batch_chars))
        self.batch_chars.addItems(["2000", "5000", "10000", "15000", "20000", "30000"])
        self.batch_chars.setToolTip("可直接输入上限。按原文字符计数，包含空格和标点，优先在句末换批。")
        self.batch_chars.setAccessibleName(ui_text("settings.batch"))
        h.addWidget(self.batch_chars, 10)
        self.status = text("")
        self.status.setMinimumHeight(42)
        self.status.setStyleSheet("color:#c3b9e7;background:#262438;padding:9px;border-radius:6px")
        self.setService(c)
        self.model.currentTextChanged.connect(lambda _: self.fillEfforts(self.effort.currentData()))
        self.originalConfig = self.config()
        self.setupMotion()
        self.compute = ComputePage()
        self.pages.addWidget(self.compute)
        self.about = About(self, getattr(parent, "hub", None))
        self.pages.addWidget(self.about)
        h = QHBoxLayout()
        self.v.addLayout(h)
        self.test = button(h, ui_text("settings.test"), lambda: self.send(False))
        self.cycleButton = button(h, ui_text("effects.pause"), self.toggleCycle)
        self.cycleButton.hide()
        h.addStretch()
        button(h, ui_text("action.cancel"), self.reject)
        self.save = button(h, ui_text("action.save"), self.commit, "save")
        self.save.setObjectName("save")
        self.q = queue.Queue()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.compute.busyChanged.connect(self.busy)

    def switchProvider(self, index):
        name = tr.PROVIDERS[index]
        if self.provider == name:
            return
        old = self.config()
        self.drafts[self.provider] = old
        self.provider = name
        self.setService(
            self.drafts.get(
                name,
                tr.Config(
                    url=tr.BASES[name],
                    api="responses" if name == "openai" else name,
                    batch_chars=old.batch_chars or tr.DEFAULT_BATCH_CHARS,
                ),
            )
        )

    def setService(self, c):
        self.api.clear()
        for kind in ("responses", "chat") if c.provider == "openai" else (c.api,):
            self.api.addItem(tr.FORMATS[kind], kind)
        self.api.setCurrentIndex(self.api.findData(c.api))
        self.api.setEnabled(self.api.count() > 1)
        self.url.setText(c.url)
        self.key.setEchoMode(QLineEdit.Password)
        self.eye.setText(ui_text("settings.show"))
        self.key.setText(c.key)
        self.model.clear()
        self.model.setEditText(c.model)
        self.fillEfforts(c.effort)
        preset = self.batch_chars.findText(str(c.batch_chars))
        self.batch_chars.setCurrentIndex(preset)
        if preset < 0:
            self.batch_chars.setEditText(str(c.batch_chars))
        self.status.setText("测试翻译会发送一句示例，按服务商标准计费。")

    def fillEfforts(self, selected):
        labels = dict(
            zip(
                tr.EFFORTS,
                [
                    ui_text("settings.default"),
                    ui_text("captions.off"),
                    ui_text("settings.minimal"),
                    ui_text("settings.low"),
                    ui_text("settings.medium"),
                    ui_text("settings.high"),
                    ui_text("settings.xhigh"),
                    ui_text("settings.max"),
                ],
            )
        )
        self.effort.clear()
        for val in tr.efforts(self.api.currentData(), self.model.currentText()):
            self.effort.addItem(labels[val] + ("  ·  " + val if val else ""), val)
        self.effort.setCurrentIndex(max(0, self.effort.findData(selected)))

    def setupMotion(self):
        page = QWidget()
        self.pages.addWidget(page)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(11)
        self.effects = Segments(
            [ui_text("effects.orb"), ui_text("effects.ribbon")],
            lambda i: self.preview.setEffect(EFFECTS[i]),
        )
        self.effects.g.button(EFFECTS.index(self.initialEffect)).setChecked(True)
        layout.addWidget(self.effects)
        self.preview = MotionCard(self.initialEffect, preview=True)
        layout.addWidget(self.preview, 1)
        self.stages = Segments(
            ["提取", "识别", "翻译", ui_text("player.audio"), "对齐", ui_text("action.export")],
            self.selectStage,
        )
        layout.addWidget(self.stages)
        self.cycle = QTimer(self)
        self.cycle.setInterval(4200)
        self.cycle.timeout.connect(self.nextStage)
        self.autoCycle = True
        self.showStage(2)

    def changePage(self, index):
        self.tabs.g.button(index).setChecked(True)
        self.pages.setCurrentIndex(index)
        self.test.setVisible(index == 0)
        self.cycleButton.setVisible(index == 1)
        self.syncCycle()

    def showStage(self, index):
        self.stages.g.button(index).setChecked(True)
        self.preview.setStage(STAGES[index])

    def nextStage(self):
        self.showStage((self.stages.g.checkedId() + 1) % len(STAGES))

    def selectStage(self, index):
        self.autoCycle = False
        self.syncCycle()
        self.showStage(index)

    def syncCycle(self):
        self.cycleButton.setText(ui_text("effects.pause") if self.autoCycle else ui_text("effects.cycle"))
        if self.autoCycle and self.preview.isVisible():
            self.cycle.start()
        else:
            self.cycle.stop()

    def toggleCycle(self):
        self.autoCycle = not self.autoCycle
        if self.autoCycle:
            self.nextStage()
        self.syncCycle()

    def showEvent(self, event):
        super().showEvent(event)
        self.syncCycle()

    def hideEvent(self, event):
        self.cycle.stop()
        self.compute.shutdown()
        super().hideEvent(event)

    def reveal(self):
        hidden = self.key.echoMode() == QLineEdit.Password
        self.key.setEchoMode(QLineEdit.Normal if hidden else QLineEdit.Password)
        self.eye.setText(ui_text("settings.hide") if hidden else ui_text("settings.show"))

    def config(self):
        value, valid = self.batch_chars.validator().locale().toInt(self.batch_chars.currentText().strip())
        return tr.Config(
            self.url.text().strip(),
            self.key.text().strip(),
            self.model.currentText().strip(),
            self.effort.currentData(),
            self.api.currentData(),
            value if valid else 0,
        )

    def pendingEdits(self):
        return (
            self.config() != self.originalConfig
            or self.compute.profile() != self.compute.original
            or EFFECTS[self.effects.g.checkedId()] != self.initialEffect
            or self.about.auto.isChecked() != self.prefs.value("updates/auto", True, type=bool)
        )

    def commit(self):
        if self.compute.running:
            return
        try:
            compute = self.compute.validate()
        except remote_config.RemoteError as exc:
            self.changePage(2)
            self.compute.status.setText(str(exc))
            return
        effect = EFFECTS[self.effects.g.checkedId()]
        config = self.config()
        # An appearance-only edit must work before the first service is configured.
        if config != self.originalConfig or (
            self.pages.currentIndex() == 0
            and effect == self.initialEffect
            and compute == self.compute.original
        ):
            try:
                config.save()
            except (tr.Error, OSError) as e:
                self.changePage(0)
                self.status.setText(str(e))
                return
        if compute != self.compute.original:
            try:
                compute.save()
            except (tr.Error, OSError, remote_config.RemoteError):
                self.changePage(2)
                self.compute.status.setText("无法保存算力配置，请检查 Windows 用户权限。")
                return
        if effect != self.initialEffect:
            self.prefs.setValue(EFFECT_KEY, effect)
        if self.about.auto.isChecked() != self.prefs.value("updates/auto", True, type=bool):
            self.prefs.setValue("updates/auto", self.about.auto.isChecked())
        self.prefs.sync()
        self.accept()

    def busy(self, b):
        self.tabs.setEnabled(not b)
        for w in [
            self.providers,
            self.url,
            self.key,
            self.model,
            self.effort,
            self.batch_chars,
            self.save,
            self.test,
            self.refresh,
        ]:
            w.setEnabled(not b)
        self.api.setEnabled(not b and self.api.count() > 1)

    def send(self, listing):
        c = self.config()
        try:
            c.validate(listing)
        except tr.Error as e:
            self.status.setText(str(e))
            return
        self.busy(True)
        self.status.setText("正在获取模型…" if listing else "正在测试翻译…")
        q = self.q

        def job():
            try:
                q.put(("models", api.models(c)) if listing else ("test", api.test(c)))
            except tr.Error as e:
                q.put(("error", str(e)))
            except Exception:
                q.put(("error", "请求失败，请检查服务地址和返回格式。"))

        threading.Thread(target=job, daemon=True).start()
        self.timer.start(100)

    def poll(self):
        if self.q.empty():
            return
        self.timer.stop()
        self.busy(False)
        kind, data = self.q.get()
        if kind == "models":
            old = self.model.currentText().strip()
            effort = self.effort.currentData()
            self.model.clear()
            self.model.addItems(data)
            self.model.setEditText(old)
            self.fillEfforts(effort)
            self.status.setText(f"已获取 {len(data)} 个模型，请选择支持文本翻译的模型。")
            if self.model.isVisible():
                self.model.showPopup()
        elif kind == "test":
            self.status.setText("连接成功，示例译文为「" + data[:75] + "」")
        else:
            self.status.setText(data)


def main() -> int:
    app_identity()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    return 0 if Settings().exec() else 1
