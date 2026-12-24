"""Compute settings, animated device illustration and single-use job controls."""

import math
import queue
import threading
import time
from dataclasses import replace

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

import shengying.infrastructure.compute.config as config
import shengying.infrastructure.compute.ssh as remote_voice
from shengying.presentation.components.buttons import Button, Segments
from shengying.presentation.components.sheets import PageStack, Sheet
from shengying.presentation.components.switch import Switch
from shengying.presentation.components.theme import font, run, tween
from shengying.presentation.i18n import ui_text


def caption(text, secondary=False):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    if secondary:
        label.setStyleSheet("color:#aaaec5;font-size:13px")
    return label


def row(layout):
    line = QHBoxLayout()
    line.setSpacing(8)
    layout.addLayout(line)
    return line


class DeviceArt(QWidget):
    """Isometric compute tiles and flowing paths respond to connection state."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(126)
        self.timer = QTimer(self, interval=33)
        self.timer.timeout.connect(self.update)
        self.mode = "local"
        self.device = ""
        self.memory = 0
        self.running = False
        self.scale = 1.0
        self.pulse = tween(self, self.grow, 390)
        self.setAccessibleName("配音算力")

    def grow(self, value):
        self.scale = value
        self.update()

    def showEvent(self, e):
        self.timer.start()
        run(self.pulse, 0.3, 1.0)

    def hideEvent(self, e):
        self.timer.stop()

    def change(self, mode, device="", memory=0, running=False):
        if (mode, device, running) != (self.mode, self.device, self.running) and self.isVisible():
            run(self.pulse, 0.1, 1.0)
        self.mode, self.device, self.memory, self.running = mode, device, memory, running
        self.update()

    def paintEvent(self, e):
        t = time.monotonic()
        w, h = self.width(), self.height()
        local = self.mode == "local"
        ok = bool(self.device) and not self.running
        accent = QColor("#87efd8" if ok else "#c6b6ff")
        with QPainter(self) as p:
            p.setRenderHint(QPainter.Antialiasing)
            box = QPainterPath()
            box.addRoundedRect(QRectF(0.5, 0.5, w - 1, h - 1), 15, 15)
            p.setClipPath(box)
            bg = QLinearGradient(0, h, w, 0)
            bg.setColorAt(0, QColor("#24213c"))
            bg.setColorAt(0.58, QColor("#1c2038"))
            bg.setColorAt(1, QColor("#132a3a" if ok else "#2c2752"))
            p.fillPath(box, bg)

            def glow(x, y, r, c):
                g = QRadialGradient(QPointF(x, y), r)
                g.setColorAt(0, QColor(c))
                g.setColorAt(1, Qt.transparent)
                p.setPen(Qt.NoPen)
                p.setBrush(g)
                p.drawEllipse(QPointF(x, y), r, r)

            x = w - 91
            glow(x, 61, 122, "#5139aeac" if ok else "#615038d1")
            for a in range(28):
                for b in range(11):
                    xx = w - 11 - a * 10
                    p.setPen(
                        QColor(
                            180,
                            203,
                            255,
                            int((35 + 18 * math.sin(0.48 * a + 0.33 * b + t)) * min(1, (28 - a) / 9)),
                        )
                    )
                    p.drawPoint(xx, 14 + 10 * b)
            for i in range(7):
                curve = QPainterPath(QPointF(w - 275, 92 + i * 5))
                curve.cubicTo(w - 175, 30 + i * 7, x - 119, 110 + i * 4, x - 2, 60 + i * 3)
                fade = QLinearGradient(w - 275, 0, w - 60, 0)
                fade.setColorAt(0, Qt.transparent)
                fade.setColorAt(0.52, QColor(151, 144, 255, 105))
                fade.setColorAt(1, accent)
                p.setPen(QPen(fade, 0.95))
                p.setBrush(Qt.NoBrush)
                p.drawPath(curve)
                s = (t * (0.45 if self.running else 0.17) + 0.137 * i) % 1
                tail = curve.pointAtPercent(s)
                if s > 0.12:
                    glow(tail.x(), tail.y(), 6, "#767a8bff")
                    p.setBrush(accent)
                    p.drawEllipse(tail, 1.35, 1.35)

            def quad(points, color, outline="#648e8bf5"):
                p.setPen(QPen(QColor(outline), 0.8))
                p.setBrush(QColor(color))
                p.drawPolygon(QPolygonF([QPointF(a, b) for a, b in points]))

            lift = math.sin(1.8 * t) * 3
            for i in range(3):
                y = 78 + lift - i * (16 + 4 * self.scale)
                if i == 0:
                    glow(x, y + 7, 52, "#965979fe")
                quad([(x - 44, y), (x, y + 21), (x, y + 29), (x - 44, y + 8)], "#393068")
                quad([(x, y + 21), (x + 44, y), (x + 44, y + 8), (x, y + 29)], "#232052")
                quad(
                    [(x, y - 21), (x + 44, y), (x, y + 21), (x - 44, y)],
                    ("#99f0df" if ok else "#c6b6ff") if i == 2 else "#7667ce",
                    "#bbced0ff",
                )
                p.setPen(QPen(accent, 2))
                p.drawLine(QPointF(x + 8, y + 21), QPointF(x + 22, y + 14))
                for j in range(3):
                    p.drawPoint(QPointF(x - 33 + j * 5, y + 9 + j * 2.4))
            for i, size in enumerate([4, 9, 15, 10, 5]):
                dx = (i - 2) * 5
                p.setPen(QPen(QColor("#382769"), 2.6, Qt.SolidLine, Qt.RoundCap))
                p.drawLine(QPointF(x + dx, y - size / 2), QPointF(x + dx, y + size / 2))
            title = (
                "本机配音"
                if local
                else (ui_text("compute.funhpc") if self.mode == "funhpc" else "远程主机")
            )
            detail = (
                "使用本机 NVIDIA 显卡"
                if local
                else "正在连接远程算力"
                if self.running
                else self.device.replace("NVIDIA ", "")
                if ok
                else "通过 SSH 连接 GPU 实例"
            )
            p.setFont(font(13, True))
            p.setPen(accent)
            p.drawText(20, 29, "VOICE  /  " + ("LOCAL" if local else "REMOTE"))
            p.setFont(font(23, True))
            p.setPen(QColor("#f6f5ff"))
            p.drawText(19, 64, title)
            if ok:
                p.setFont(font(12))
                p.setPen(accent)
                p.drawText(
                    22 + QFontMetrics(font(23, True)).horizontalAdvance(title) + 9,
                    63,
                    f"·   {self.memory / 1024:.0f} GB 显存",
                )
            p.setFont(font(14))
            p.setPen(QColor("#cbcbe2"))
            p.drawText(20, 96, p.fontMetrics().elidedText(detail, Qt.ElideRight, w - 228))
            p.setPen(QPen(QColor("#444365"), 1))
            p.setBrush(Qt.NoBrush)
            p.drawPath(box)


class ComputePage(QWidget):
    busyChanged = Signal(bool)

    def __init__(self):
        super().__init__()
        try:
            self.original = config.load()
        except config.RemoteError:
            self.original = config.Compute()
        self.verified = self.original
        self.messages = queue.Queue()
        self.timer = QTimer(self, interval=90)
        self.timer.timeout.connect(self.poll)
        self.stop = threading.Event()
        self.running = False
        main = QVBoxLayout(self)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(10)
        self.modes = Segments(
            [ui_text("compute.local"), ui_text("compute.funhpc"), ui_text("compute.ssh")], self.changed
        )
        self.modes.g.button(("local", "funhpc", "ssh").index(self.original.mode)).setChecked(True)
        main.addWidget(self.modes)
        self.art = DeviceArt()
        main.addWidget(self.art)
        self.stack = PageStack()
        main.addWidget(self.stack, 1)
        local = QWidget()
        form = QVBoxLayout(local)
        form.setContentsMargins(6, 10, 6, 5)
        form.setSpacing(2)
        for n, title, detail in [
            ("01", "识别与翻译", "本机识别英文，译稿交给已配置的翻译服务。"),
            ("02", ui_text("stage.voice"), "按语句长度和显存自动调整并行数。"),
            ("03", "对齐与导出", "音频、字幕和成片都保存在你的电脑上。"),
        ]:
            line = row(form)
            num = caption(n)
            num.setStyleSheet("color:#b599fe;font:13px 'Cascadia Mono',Consolas")
            line.addWidget(num)
            line.addWidget(caption(title), 1)
            note = caption(detail, True)
            note.setContentsMargins(26, 0, 0, 0)
            form.addWidget(note)
            form.addStretch()
        self.stack.addWidget(local)
        remote = QWidget()
        self.stack.addWidget(remote)
        form = QVBoxLayout(remote)
        form.setContentsMargins(0, 0, 0, 0)
        form.setSpacing(7)
        form.addWidget(caption("SSH 连接命令"))
        self.command = QLineEdit(self.original.command)
        self.command.setPlaceholderText("ssh -p 端口 用户名@主机地址")
        form.addWidget(self.command)
        h = row(form)
        self.method = QComboBox()
        self.method.addItems([ui_text("compute.password"), ui_text("compute.key")])
        self.method.setFixedWidth(98)
        self.method.setCurrentIndex(int(bool(self.original.key)))
        h.addWidget(self.method)
        self.secret = QLineEdit(self.original.secret)
        self.secret.setEchoMode(QLineEdit.Password)
        h.addWidget(self.secret, 1)
        self.keyPath = self.original.key
        self.key = Button("选择私钥")
        self.key.clicked.connect(self.selectFile)
        h.addWidget(self.key)
        line = row(form)
        self.status = caption("", True)
        self.status.setWordWrap(True)
        self.status.setMinimumHeight(38)
        line.addWidget(self.status, 1)
        self.forget = Button("移除", "inline")
        self.forget.setToolTip("清除本机保存的连接，保存配置后生效")
        self.forget.clicked.connect(self.reset)
        line.addWidget(self.forget)
        self.check = Button(ui_text("compute.connect"))
        self.check.clicked.connect(self.connectServer)
        self.check.setToolTip("安装远端环境，用示例音频测试配音。再次连接会复用环境。")
        form.addWidget(self.check)
        form.addStretch()
        self.method.currentIndexChanged.connect(self.changeAuth)
        self.command.textEdited.connect(self.editHost)
        self.secret.textEdited.connect(self.changed)
        self.changed()

    def mode(self):
        return ("local", "funhpc", "ssh")[self.modes.g.checkedId()]

    def changeAuth(self):
        self.secret.clear()
        self.changed()

    def editHost(self):
        if (
            self.command.text().strip() != self.verified.command
            and self.verified.secret == self.secret.text()
        ):
            self.secret.clear()
        self.changed()

    def profile(self):
        if self.mode() == "local":
            return replace(self.verified, mode="local")
        draft = config.Compute(
            self.mode(),
            self.command.text().strip(),
            self.secret.text(),
            self.keyPath if self.method.currentIndex() else "",
        )
        old = self.verified
        if (draft.command, draft.secret, draft.key) == (old.command, old.secret, old.key):
            return replace(old, mode=draft.mode)
        if old.command == draft.command:
            return replace(draft, fingerprint=old.fingerprint)
        return draft

    def reset(self):
        self.verified = config.Compute()
        self.command.clear()
        self.secret.clear()
        self.keyPath = ""
        self.modes.g.button(0).click()

    def changed(self, *_):
        remote = self.mode() != "local"
        self.stack.setCurrentIndex(int(remote))
        private = self.method.currentIndex() == 1
        self.key.setVisible(private)
        self.key.setText("更换私钥" if self.keyPath else "选择私钥")
        self.key.setToolTip(self.keyPath)
        self.secret.setPlaceholderText("私钥口令（可选）" if private else "SSH 登录密码")
        profile = self.profile()
        self.forget.setVisible(bool(self.verified.fingerprint))
        self.art.change(profile.mode, profile.gpu if remote else "", profile.memory)
        self.check.setText("重新连接" if profile.gpu else ui_text("compute.connect"))
        self.status.setText(
            "已保存连接 · 任务断线后会自动重连"
            if profile.gpu
            else "首次使用会安装环境并测试合成。仅上传参考音色与待配音台词。"
        )

    def selectFile(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 SSH 私钥")
        if path:
            self.keyPath = path
            self.changed()

    def validate(self):
        candidate = self.profile().validate()
        if candidate.mode != "local" and not candidate.gpu:
            raise config.RemoteError("请先连接并部署，再保存配置。")
        return candidate

    def busy(self, value):
        self.running = value
        for w in (self.modes, self.command, self.secret, self.method, self.key, self.check, self.forget):
            w.setEnabled(not value)
        self.busyChanged.emit(value)

    def connectServer(self, checked=False, pin=""):
        try:
            profile = self.profile().validate(False)
            if self.method.currentIndex() and not self.keyPath:
                raise config.RemoteError("请选择私钥文件。")
        except config.RemoteError as exc:
            self.status.setText(str(exc))
            return
        self.busy(True)
        self.art.change(profile.mode, running=True)
        self.status.setText("正在建立 SSH 连接…")
        msgs = self.messages
        stop = self.stop

        def confirm_space(info):
            answer = queue.Queue()
            msgs.put(("space", (info, answer)))
            while not stop.is_set():
                try:
                    return answer.get(timeout=0.2)
                except queue.Empty:
                    continue
            return False

        def work():
            try:
                cfg = replace(profile, fingerprint=pin or profile.fingerprint)
                result = remote_voice.check(cfg, lambda msg: msgs.put(("update", msg)), stop, confirm_space)
                if result:
                    msgs.put(("ready", result))
                elif not stop.is_set():
                    msgs.put(("cancel", "已取消部署"))
            except remote_voice.Fingerprint as exc:
                msgs.put(("pin", str(exc)))
            except config.RemoteError as exc:
                msgs.put(("error", str(exc)))
            except ImportError:
                msgs.put(("error", "请更新工作台依赖，安装 Paramiko。"))
            except Exception:
                msgs.put(("error", "连接失败，请检查实例、登录方式和 SFTP 权限。"))

        threading.Thread(target=work, daemon=True).start()
        self.timer.start()

    def confirmSpace(self, info):
        dlg = Sheet(self.window())
        dlg.title("云端磁盘空间偏少")
        dlg.setFixedWidth(490)
        space = caption(f"可用 {info['space']:.2f} GB    ·    建议预留 16 GB")
        space.setStyleSheet("color:#ffcf8e;font-size:16px")
        dlg.v.addWidget(space)
        path = caption("安装目录  " + info["directory"], True)
        path.setTextInteractionFlags(Qt.TextSelectableByMouse)
        path.setWordWrap(True)
        dlg.v.addWidget(path)
        note = caption("可以继续部署。如果下载模型或安装依赖时磁盘写满，部署会中断。")
        note.setWordWrap(True)
        dlg.v.addWidget(note)
        h = row(dlg.v)
        h.addStretch()
        cancel = Button(ui_text("action.cancel"))
        cancel.clicked.connect(dlg.reject)
        h.addWidget(cancel)
        proceed = Button("继续部署", "save")
        proceed.clicked.connect(dlg.accept)
        h.addWidget(proceed)
        accepted = bool(dlg.exec())
        dlg.deleteLater()
        return accepted

    def poll(self):
        while not self.messages.empty():
            kind, value = self.messages.get()
            if kind == "update":
                self.status.setText(value + "…")
                continue
            if kind == "space":
                info, answer = value
                answer.put(self.confirmSpace(info))
                continue
            self.timer.stop()
            self.busy(False)
            if kind == "pin":
                dlg = Sheet(self)
                dlg.title("确认服务器指纹")
                dlg.setFixedWidth(540)
                dlg.v.addWidget(caption(self.command.text(), True))
                pin = caption(value)
                pin.setTextInteractionFlags(Qt.TextSelectableByMouse)
                pin.setStyleSheet("color:#c0b2ff;font:13px Consolas")
                dlg.v.addWidget(pin)
                h = row(dlg.v)
                h.addStretch()
                for name, action in [(ui_text("action.cancel"), dlg.reject), ("信任并连接", dlg.accept)]:
                    b = Button(name, "save" if name != ui_text("action.cancel") else "normal")
                    b.clicked.connect(action)
                    h.addWidget(b)
                if dlg.exec():
                    self.connectServer(pin=value)
                else:
                    self.changed()
                dlg.deleteLater()
            elif kind == "ready":
                self.verified = value
                self.changed()
                self.status.setText("环境就绪 · 保存后，下一次配音会使用这台显卡。")
            else:
                self.art.change(self.mode())
                self.status.setText(value)
            break

    def shutdown(self):
        self.stop.set()
        self.timer.stop()


class RemoteRun(Sheet):
    def __init__(self, parent, profile, resume=False):
        super().__init__(parent)
        self.setFixedWidth(532)
        self.profile = profile
        self.title(ui_text("action.reconnect") if resume else ui_text("action.remote"))
        self.art = DeviceArt()
        self.art.change(profile.mode, profile.gpu, profile.memory)
        self.v.addWidget(self.art)
        host, port, _ = config.address(profile.command)
        self.v.addWidget(caption(f"{host}  ·  {port}", True))
        self.v.addWidget(
            caption(
                "仅同步缺少的配音片段，原视频保留在本机。"
                if resume
                else "发送中文台词、时长与参考音色，原视频保留在本机。",
                True,
            )
        )
        self.shutdown = Switch(ui_text("compute.shutdown"))
        self.v.addWidget(self.shutdown)
        self.shutdown.setVisible(profile.mode == "funhpc")
        self.fields = QWidget()
        self.fields.setStyleSheet("""
          QLineEdit{border:1px solid #45465a;border-radius:8px;background:#12131b;padding:8px;color:#eeebff}
          QLineEdit:focus{border-color:#b99cf9}
        """)
        self.v.addWidget(self.fields)
        form = QVBoxLayout(self.fields)
        form.setContentsMargins(0, 0, 0, 0)
        self.name = QLineEdit()
        self.name.setPlaceholderText("趣算云实例名称（UUID）")
        form.addWidget(self.name)
        self.authType = Segments(["趣算云账号", "API Token"], lambda i: self.authMode(i))
        form.addWidget(self.authType)
        h = row(form)
        self.phone = QLineEdit()
        self.phone.setPlaceholderText("手机号")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("趣算云账户密码")
        h.addWidget(self.phone)
        h.addWidget(self.password)
        note = caption(
            "同步完成后，先保存实例数据再释放整台实例。保存镜像可能产生存储费。关闭工作台会取消本次自动关机。",
            True,
        )
        note.setWordWrap(True)
        form.addWidget(note)
        self.fields.hide()
        self.shutdown.toggled.connect(self.expand)
        h = row(self.v)
        h.addStretch()
        cancel = Button(ui_text("action.cancel"))
        cancel.clicked.connect(self.reject)
        h.addWidget(cancel)
        self.go = Button("继续同步" if resume else "开始配音", "save")
        self.go.clicked.connect(self.accept)
        h.addWidget(self.go)
        for field in (self.name, self.phone, self.password):
            field.textChanged.connect(self.validate)

    def expand(self, on):
        self.fields.setVisible(on)
        self.validate()
        QTimer.singleShot(0, self.adjustSize)

    def authMode(self, index):
        self.phone.setVisible(index == 0)
        self.password.clear()
        self.password.setPlaceholderText("API Token" if index else "趣算云账户密码")
        self.validate()

    def validate(self):
        self.go.setEnabled(
            not self.shutdown.isChecked()
            or bool(
                self.name.text().strip()
                and self.password.text()
                and (self.authType.g.checkedId() or self.phone.text().strip())
            )
        )

    def authorization(self):
        if self.profile.mode == "funhpc" and self.shutdown.isChecked():
            auth = dict(name=self.name.text().strip(), fingerprint=self.profile.fingerprint)
            if self.authType.g.checkedId():
                auth["token"] = self.password.text().strip()
            else:
                auth.update(phone=self.phone.text().strip(), password=self.password.text())
            return auth
