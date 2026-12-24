"""Compose the window, playback controller and independent task and project state."""

import json
import math
import os
import sys
import time
from dataclasses import asdict
from pathlib import Path

from PySide6.QtCore import (
    QLockFile,
    QPointF,
    QProcess,
    QSettings,
    Qt,
    QTime,
    QTimer,
    QUrl,
)
from PySide6.QtGui import (
    QColor,
    QIcon,
    QPainter,
    QRadialGradient,
)
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QLabel,
)

import shengying.infrastructure.compute.config as remote_config
import shengying.infrastructure.translation.config as llm
from shengying.domain.assets import NAMES
from shengying.domain.jobs import Export, Generate, Selection
from shengying.domain.layout import Layout
from shengying.infrastructure.media.ffmpeg import info
from shengying.infrastructure.media.sample import SAMPLE as sample
from shengying.infrastructure.updates.github import VERSION
from shengying.paths import DATA, EXPORTS, SOURCE
from shengying.paths import ROOT as root
from shengying.presentation.animations.motion import preference
from shengying.presentation.components.chrome import app_identity
from shengying.presentation.components.icons import icon
from shengying.presentation.components.sheets import notify
from shengying.presentation.components.task import PHASES, Estimate
from shengying.presentation.components.theme import setup_fonts
from shengying.presentation.components.timeline import tc
from shengying.presentation.controllers.playback import PlaybackController
from shengying.presentation.dialogs.compute import RemoteRun
from shengying.presentation.dialogs.export import ExportSheet
from shengying.presentation.dialogs.project import ProjectHub, available
from shengying.presentation.dialogs.settings import Settings
from shengying.presentation.i18n import ui_text
from shengying.presentation.themes.studio import style
from shengying.presentation.viewmodels.project import LABELS, Preview, ProjectViewModel
from shengying.presentation.viewmodels.task import TaskViewModel
from shengying.presentation.windows.workbench import WorkbenchView, btn, row


class Studio(WorkbenchView):
    def __init__(self):
        super().__init__()
        setup_fonts()
        self.setObjectName("base")
        self.setWindowTitle(ui_text("app.title"))
        self.setWindowFlags(
            Qt.Window
            | Qt.FramelessWindowHint
            | Qt.WindowSystemMenuHint
            | Qt.WindowMinMaxButtonsHint
            | Qt.WindowCloseButtonHint
        )
        screen = QApplication.primaryScreen().availableGeometry()
        self.resize(min(1230, screen.width() - 48), min(810, screen.height() - 38))
        self.setMinimumSize(910, 616)
        self.setAcceptDrops(True)
        self.src = self.result = self.dest = None
        self.busy = False
        self.playback = PlaybackController(self)
        self.full = False
        self.projectDir = None
        self.tag = None
        self.estimate = Estimate()
        self.remotePending = False
        self.compute = None
        self.task = TaskViewModel(self)
        self.task.progress.connect(self.step)
        self.task.retry.connect(self.retryEvent)
        self.task.destination.connect(self.set_destination)
        self.task.remote_changed.connect(self.remote_changed)
        self.task.finished.connect(self.finish)
        self.assetTimer = QTimer(self)
        self.assetTimer.setSingleShot(True)
        self.assetTimer.setInterval(90)
        self.assetTimer.timeout.connect(self.refreshAssets)
        self.offset = self.length = self.startms = 0
        self.dirty = False
        self.prefs = QSettings("ShengYing", "Studio")
        self.hub = ProjectHub(self)
        self.setWindowIcon(QIcon(str(root / "assets/shengying.ico")))
        self.project = ProjectViewModel()
        self.setup_view()
        self.refreshCompute()
        self.refresh_model()
        self.sync()

    def resizeEvent(self, event):
        if hasattr(self, "footer"):
            self.hoverHint.dismiss()
            self.arrange()
        super().resizeEvent(event)

    def arrange(self):
        # Leave room for both selection time fields and the two-line player controls.
        space = self.height() - (37 if not self.footer.isHidden() else 0) - (43 if self.wave.part else 0)
        self.sig.setVisible(self.busy or space >= 717)
        if self.busy:
            self.sig.setMinimumHeight(105)
            self.sig.setMaximumHeight(345)
        else:
            self.sig.setFixedHeight(68 if space < 758 else 91)
        gap = 4 if space < 637 else (7 if space < 758 else 11)
        self.editor.layout().setSpacing(gap)
        self.right.setSpacing(gap)
        self.wave.setFixedHeight(83 if space < 590 else 100)
        self.layout().setSpacing(7 if space < 720 else 13)
        self.hint.setText(f"{tc(self.wave.a, True)}  –  {tc(self.wave.b, True)}" if self.wave.part else "")
        if self.src:
            self.filename.setText(
                self.filename.fontMetrics().elidedText(
                    self.src.name, Qt.ElideMiddle, max(90, self.width() - 747)
                )
            )

    def zoomTo(self, level):
        w = self.wave
        if w.total > 2000:
            span = w.total * (2000 / w.total) ** (level / 1000)
            w.zoom(span / w.span)

    def syncZoom(self):
        w = self.wave
        level = round(1000 * math.log(w.total / w.span) / math.log(w.total / 2000)) if w.total > 2000 else 0
        self.zoomSlider.blockSignals(True)
        self.zoomSlider.setValue(level)
        self.zoomSlider.blockSignals(False)
        self.zoomSlider.setEnabled(w.total > 2000)
        self.zoomOut.setEnabled(w.span < w.total)
        self.zoomIn.setEnabled(w.span > 2000)
        self.fitView.setVisible(w.part or w.span < w.total)
        self.zoomRule.setVisible(w.part or w.span < w.total)
        tip = ui_text("timeline.fit_selection") if w.part else ui_text("timeline.fit")
        self.fitView.setToolTip(tip)
        self.fitView.setAccessibleName(tip)

    def paintEvent(self, event):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#101116"))
        g = QRadialGradient(QPointF(self.width() * 0.09, 0), self.width() * 0.72)
        g.setColorAt(0, QColor(75, 57, 119, 62))
        g.setColorAt(1, QColor(31, 31, 40, 0))
        p.fillRect(self.rect(), g)
        p.end()

    def tick(self):
        now = time.monotonic()
        self.elapsed.setText("已用  " + tc((now - self.t) * 1000))
        self.eta.setText("" if self.waiting else self.estimate.text(now))
        if self.waiting:
            title, deadline, _ = self.waiting
            seconds = max(0, math.ceil(deadline - now))
            self.state.setText(
                title + ("   ·   " + tc(seconds * 1000)[3:] + " 后重试" if seconds else "   ·   正在重试…")
            )
            self.retry.setEnabled(seconds > 0)

    def resetRetry(self):
        self.waiting = None
        self.retry.hide()
        self.state.setStyleSheet("")

    def retryEvent(self, data):
        self.resetRetry()
        self.sig.setStage("translate", f"{data['done']} / {data['total']} 段", data["state"] == "waiting")
        self.syncMotion()
        done, total, attempt = data["done"], data["total"], data["attempt"]
        progress = self.bar.progress
        if data["state"] == "waiting":
            self.estimate.reset()
            self.bar.active(False)
            text = f"翻译服务 {data['reason']}   ·   第 {attempt} 次请求失败   ·   {done}/{total}"
            self.status(progress, text)
            self.waiting = (text, time.monotonic() + data["delay"], data["token"])
            self.retry.show()
            self.state.setStyleSheet("color:#ffd096")
            self.state.setToolTip(text + "  上次请求 " + time.strftime("%H:%M:%S"))
            self.tick()
        elif data["state"] == "request":
            self.bar.active(True)
            if "end" in data:
                span = f"{done + 1}–{data['end']}" if data["end"] > done + 1 else str(done + 1)
                text = f"正在翻译第 {span} 段 / 共 {total} 段   ·   {data['chars']:,} 字符"
                if attempt > 1:
                    text += f"   ·   第 {attempt} 次请求"
            else:
                text = f"翻译中   ·   第 {attempt} 次请求   ·   {done}/{total}"
            self.status(progress, text)

    def retryNow(self):
        if not self.waiting or not self.task.control or not self.busy:
            return
        try:
            self.task.retry_now(self.waiting[2])
        except OSError:
            self.state.setText("无法提前重试，倒计时结束后将继续")
            return
        self.waiting = None
        self.retry.hide()
        self.state.setText("正在重新连接翻译服务…")

    def theatre(self):
        self.full = not self.full
        self.side.setVisible(not self.full)
        if self.full:
            self.wasMax = self.isMaximized()
            self.showFullScreen()
        elif self.wasMax:
            self.showMaximized()
        else:
            self.showNormal()

    def mark(self, index):
        if not self.src or self.busy:
            return
        w = self.wave
        v = self.playback.absolute()
        if index == 0:
            self.cut(min(v, max(0, w.total - 500)), w.b if w.part and w.b >= v + 500 else w.total, 0)
        else:
            self.cut(w.a if w.part and w.a <= v - 500 else 0, max(500, v), 1)

    def typed(self, i, t):
        if self.busy or not self.wave.part:
            return
        v = t.msecsSinceStartOfDay()
        w = self.wave
        if i == 0:
            self.cut(min(v, w.b - 500), w.b, 0)
        else:
            self.cut(w.a, max(w.a + 500, v), 1)

    def mode(self, i):
        if not self.src:
            self.scope.button(0).setChecked(True)
            return
        w = self.wave
        if not i:
            if w.part:
                self.savedRange = (w.a, w.b)
            w.part = False
            w.a = 0
            w.b = w.total
            w.fit()
        else:
            w.part = True
            if self.savedRange:
                w.a, w.b = self.savedRange
            else:
                w.a = min(self.playback.absolute(), max(0, w.total - 20000))
                w.b = min(w.total, w.a + 20000)
            w.fit()
        self.sync()

    def cut(self, a, b, edge):
        if not self.src or self.busy:
            return
        w = self.wave
        w.part = True
        w.a = max(0, a)
        w.b = min(w.total, b)
        self.scope.button(1).setChecked(True)
        self.sync()
        self.player.pause()
        self.playback.seek(w.a if edge == 0 else max(w.a, w.b - 1))
        if not w.drag and (w.a < w.left or w.b > w.left + w.span):
            w.fit()

    def sync(self):
        w = self.wave
        self.rangeBox.setVisible(w.part)
        self.trimTools.setVisible(w.part)
        self.syncZoom()
        self.arrange()
        for ed, v in zip(self.edits, [w.a, w.b]):
            ed.blockSignals(True)
            ed.setTime(QTime.fromMSecsSinceStartOfDay(min(86399999, v)))
            ed.blockSignals(False)
        self.duration.setText(tc(w.b - w.a, True) if self.src else "—")
        self.totalTime.setText(" /  " + tc(w.total))
        self.preview.setEnabled(bool(self.src))
        w.update()
        if self.src and not self.busy:
            self.assetTimer.start()

    def status(self, n, t):
        if self.footer.isHidden():
            self.footer.show()
            self.arrange()
        self.state.setText(t)
        self.state.setToolTip(t)
        self.bar.setValue(n)
        self.pct.setText(f"{int(n)}%")

    def step(self, data):
        stage = data["stage"]
        self.sig.setStage(stage, data["detail"])
        text = PHASES[stage]
        if data["detail"]:
            text += "   ·   " + data["detail"]
        self.estimate.record(stage, data["fraction"], time.monotonic())
        self.status(max(self.bar.progress, min(99, data["pct"])), text)
        self.tick()

    def choose(self):
        if self.busy:
            return
        p = QFileDialog.getOpenFileName(
            self,
            ui_text("app.import"),
            str(root),
            "视频 (*.mp4 *.mov *.mkv *.webm *.avi *.m4v *.ts);;全部文件 (*)",
        )[0]
        if p:
            self.load(Path(p))

    def dragEnterEvent(self, e):
        if not self.busy and e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        if not self.busy:
            self.load(Path(e.mimeData().urls()[0].toLocalFile()))

    def load(self, p, restore=True):
        try:
            width, height, length = info(p)
            total = round(length * 1000)
            if total < 500:
                raise ValueError()
            self.res.setText(f"{width} × {height}")
        except Exception:
            notify(self, "无法导入", "请选择含有音轨的视频。")
            return
        self.dubPlayer.stop()
        self.dubPlayer.setSource(QUrl())
        self.player.stop()
        self.src = p.resolve()
        self.projectDir = self.result = self.dest = None
        self.offset = 0
        self.length = 0
        self.savedRange = None
        self.footer.hide()
        self.elapsed.clear()
        self.wave.load(self.src, total)
        self.wave.part = False
        self.scope.button(0).setChecked(True)
        self.mode(0)
        self.after.setEnabled(False)
        self.go.setEnabled(True)
        self.open.setEnabled(False)
        self.filename.setToolTip(self.src.name)
        key = self.key()
        record = self.prefs.value(key, "") if restore else ""
        pending = self.prefs.value("remote/" + key, "") if restore else ""
        preview = Preview.restore(record, total)
        if preview:
            self.result = preview.path
            self.offset = preview.start
            self.length = preview.end - preview.start
            self.subs.button(preview.mode).setChecked(True)
            self.place.setVisible(preview.mode != 2)
            self.align.parent().setVisible(preview.mode != 2)
            self.align.button(preview.place).setChecked(True)
            if preview.start or preview.end < total:
                self.savedRange = (preview.start, preview.end)
                self.scope.button(1).setChecked(True)
                self.mode(1)
        if pending and self.compute and self.compute.mode != "local":
            try:
                a, b, part = json.loads(pending)
                if 0 <= a < b <= total:
                    self.scope.button(int(part)).setChecked(True)
                    self.mode(int(part))
                    if part:
                        self.cut(a, b, 0)
            except (ValueError, TypeError):
                pass
        if self.result:
            self.dest = self.result.parent
            self.open.setEnabled(True)
            self.after.setEnabled(True)
        self.refreshAssets()
        self.playback.switch(False, self.wave.a)
        self.prefs.setValue("last", str(self.src))

    def key(self):
        return self.project.key(self.src)

    def reveal(self):
        if self.dest and self.dest.exists():
            os.startfile(self.dest)

    def refresh_model(self):
        try:
            c = llm.load()
            self.tag = c.tag()
            self.settings.setToolTip(
                "翻译服务、动效与算力   ·   " + c.model + "  ·  " + (c.effort or "默认")
            )
            return True
        except llm.Error:
            self.tag = None
            return False

    def scopeArgs(self):
        return self.wave.a / 1000, (self.wave.b - self.wave.a) / 1000 if self.wave.part else 0.0

    def refreshCompute(self):
        try:
            self.compute = remote_config.load()
        except remote_config.RemoteError:
            self.compute = None
        self.settings.setText(
            ui_text("app.settings")
            if not self.compute or self.compute.mode == "local"
            else self.compute.label + "  ·  设置"
        )

    def updateBadge(self):
        item = available(self.prefs)
        self.newVersion.setVisible(
            bool(item and not self.busy and self.prefs.value("updates/auto", True, type=bool))
        )
        if item:
            self.newVersion.setToolTip("查看声映 " + item.tag + " 的更新内容")

    def refreshAssets(self):
        self.assetTimer.stop()
        if not self.src or self.busy:
            return
        self.project.refresh(Selection(self.src, *self.scopeArgs()), self.tag, self.compute)
        ready = self.project.ready
        dest = self.project.directory
        self.projectDir = dest if ready else None
        self.remotePending = self.project.pending
        self.go.setText(self.project.action_text)
        self.go.setProperty("motion", "export" if ready else "voice")
        self.go.setIcon(icon("export" if ready else "logo", "#291e48"))
        self.go.setToolTip("导出视频、音频或字幕" if ready else "自动保存配音与字幕")
        self.savedLabel.setText(ui_text("source.saved") if ready else ui_text("source.duration"))
        self.savedLabel.setStyleSheet("color:#a9dccb" if ready else "")
        if ready:
            self.dest = dest
            self.open.setEnabled(True)
            if not self.result or self.offset != self.wave.a or self.length != self.wave.b - self.wave.a:
                if self.after.isChecked():
                    self.playback.switch(False, self.wave.a)
                self.result = dest / NAMES["audio"]
                self.offset = self.wave.a
                self.length = self.wave.b - self.wave.a
                self.after.setEnabled(True)
        self.after.setText(
            ui_text("player.audio")
            if self.result and self.result.suffix.lower() == ".wav"
            else ui_text("player.render")
        )

    def configure(self):
        self.player.pause()
        dlg = Settings(self)
        if self.busy:
            dlg.tabs.g.button(0).setEnabled(False)
            dlg.tabs.g.button(2).setEnabled(False)
            dlg.tabs.g.button(3).setEnabled(False)
            dlg.changePage(1)
        self.sig.obscured = True
        self.sig.syncTimer()
        try:
            ok = dlg.exec()
        finally:
            self.sig.obscured = False
            self.sig.syncTimer()
            dlg.deleteLater()
        if ok:
            self.sig.setEffect(preference(self.prefs))
            self.refreshCompute()
            self.updateBadge()
        valid = self.refresh_model()
        self.refreshAssets()
        return ok and valid

    def syncMotion(self):
        if self.busy and not self.sig.waiting:
            m = self.sig.motion
            self.wave.activity = (m, self.bar.displayed(time.monotonic()) / 100)
            self.bar.motion = m
        else:
            self.wave.activity = None
            self.bar.motion = None
        self.wave.update()

    def controls(self, busy):
        self.busy = busy
        self.wave.editable = not busy
        self.updateBadge()
        for b in [
            self.add,
            self.cutIn,
            self.cutOut,
            *self.edits,
            *self.scope.buttons(),
            *self.subs.buttons(),
            *self.align.buttons(),
        ]:
            b.setEnabled(not busy)
        self.go.kind = "stop" if busy else "primary"
        self.bar.active(busy)
        self.editor.setVisible(not busy)
        self.summary.setVisible(busy)
        self.right.setStretch(self.spacer, 0 if busy else 1)
        if busy:
            self.go.setText(ui_text("action.stop"))
            self.go.setIcon(QIcon())
            self.go.setToolTip("停止任务，保留已经生成的配音")
            self.scopeNote.setText(self.scope.checkedButton().text())
            subtitle = self.subs.checkedButton().text()
            if self.subs.checkedId() != 2:
                subtitle += "  ·  " + self.align.checkedButton().text()
            layout = getattr(self, "options", {}).get("layout")
            if layout:
                label = (
                    ui_text("layout.custom") if layout.get("custom") or layout.get("gap") else "字幕位置"
                )
                subtitle = self.subs.checkedButton().text() + "  ·  " + label
            self.subsNote.setText(subtitle)
            self.sig.setEffect(preference(self.prefs))
        else:
            self.refreshAssets()
        self.sig.setActive(busy, "encode" if isinstance(self.task.job, Export) else "extract")
        self.syncMotion()
        self.arrange()

    def captionKey(self):
        return (
            f"caption/{self.key()}/{self.wave.a}-{self.wave.b}/"
            f"{self.subs.checkedId()}-{self.align.checkedId()}"
        )

    def savedLayout(self):
        try:
            return Layout.parse(json.loads(self.prefs.value(self.captionKey(), "")))
        except (ValueError, TypeError, OverflowError):
            return None

    def remoteChoice(self, closing=False):
        from shengying.presentation.components.sheets import Sheet

        dlg = Sheet(self)
        dlg.setFixedWidth(516)
        dlg.title("远程配音仍在运行")
        text = "断开后由服务器继续配音。重新打开相同视频和选段，即可同步结果。"
        if self.task.generated and self.task.job.power:
            text += " 断开会取消本次自动关机。"
        note = QLabel(text)
        note.setWordWrap(True)
        dlg.v.addWidget(note)
        line = row(dlg.v)
        btn(line, ui_text("action.back"), dlg.reject)
        line.addStretch()
        btn(line, "停止远程任务", lambda: dlg.done(2), "danger")
        btn(line, "断开并退出" if closing else "仅断开连接", dlg.accept, "save")
        answer = dlg.exec()
        dlg.deleteLater()
        if not self.busy or not self.task.remote:
            return not self.busy
        if answer == 1:
            self.task.detach()
            return not self.busy
        if answer == 2:
            self.task.stop_remote()
            self.status(self.bar.progress, "正在请求远程停止…")
        return False

    def start(self):
        if self.busy:
            if self.task.remote:
                self.remoteChoice()
                return
            if (
                notify(self, "停止当前任务？", "已完成的片段会保留，下次可从这里继续。", "停止并保留进度")
                and self.busy
            ):
                self.task.cancel()
            return
        if not self.src:
            return
        self.player.pause()
        wasReady = self.projectDir is not None
        self.refreshAssets()
        if wasReady and not self.projectDir:
            self.status(0, "素材已变动，请重新生成配音")
            return
        if not self.projectDir and not self.refresh_model() and not self.configure():
            return
        self.refreshAssets()
        authorization = None
        selection = Selection(self.src, *self.scopeArgs())
        if self.projectDir:
            default = self.prefs.value("exportFolder", str(EXPORTS))
            dlg = ExportSheet(
                self, default, self.subs.checkedId(), self.align.checkedId(), icon, self.savedLayout()
            )
            accepted = dlg.exec()
            items = dlg.items()
            directory = str(dlg.directory)
            layout = dlg.layoutOptions()
            dlg.deleteLater()
            if not accepted or not items:
                return
            job = Export(
                selection,
                self.projectDir.name,
                Path(directory).resolve(),
                tuple(items),
                ("zh", "both", "off")[self.subs.checkedId()],
                ("bottom", "top")[self.align.checkedId()],
                Layout.parse(layout) if layout else None,
            )
        else:
            job = Generate(selection)
            if not self.compute:
                notify(self, "需要重新连接", "请在设置的算力页检查设备配置。")
                return
            if self.compute.mode != "local":
                dlg = RemoteRun(self, self.compute, self.remotePending)
                accepted = dlg.exec()
                authorization = dlg.authorization() if accepted else None
                dlg.deleteLater()
                if not accepted:
                    return
                job = Generate(selection, self.compute.fingerprint, bool(authorization))
        try:
            self.task.prepare(job, authorization)
        except (OSError, remote_config.RemoteError) as error:
            notify(self, "无法启动", str(error))
            return
        self.startms = self.wave.a
        self.endms = self.wave.b
        if self.after.isChecked():
            self.playback.switch(False, self.startms)
        self.controls(True)
        self.after.setEnabled(False)
        self.open.setEnabled(False)
        self.resetRetry()
        self.estimate.reset()
        self.t = time.monotonic()
        self.timer.start()
        self.status(0, ui_text("stage.prepare") if self.task.generated else ui_text("stage.prepare_export"))
        self.tick()
        self.task.start()

    def set_destination(self, path):
        self.dest = path
        self.open.setEnabled(True)

    def remote_changed(self, running):
        if running:
            self.prefs.setValue(
                "remote/" + self.key(), json.dumps([self.startms, self.endms, self.wave.part])
            )
            self.prefs.sync()
            self.go.setText(ui_text("action.manage"))
            self.go.setToolTip("断开连接或停止远程配音")
        else:
            self.go.setText(ui_text("action.stop"))

    def finish(self, code):
        if not self.busy:
            return
        self.timer.stop()
        self.resetRetry()
        self.estimate.reset()
        self.tick()
        self.controls(False)
        self.after.setEnabled(bool(self.result))
        generated = self.task.generated
        success = self.task.success
        if self.task.cancelled:
            self.status(
                0, "已断开 · 远程任务继续运行" if self.task.disconnected else ui_text("stage.stopped")
            )
        elif code or not success:
            if self.task.translation_error:
                from shengying.presentation.components.sheets import Notice

                title = ui_text("stage.translation_error")
                self.status(self.bar.progress, title)
                dlg = Notice(self, title, self.task.error, "翻译设置")
                dlg.keep.setText(ui_text("window.close"))
                dlg.ok.kind = "save"
                accepted = dlg.exec()
                dlg.deleteLater()
                if accepted:
                    self.configure()
                return
            title = ui_text("stage.dub_error") if generated else ui_text("stage.export_error")
            self.status(0, title)
            notify(self, title, self.task.error or "请查看" + self.task.log_path.name)
        else:
            if "video" in self.task.saved:
                if self.task.job.layout:
                    self.prefs.setValue(self.captionKey(), json.dumps(asdict(self.task.job.layout)))
                else:
                    self.prefs.remove(self.captionKey())
            if generated or "video" in self.task.saved:
                self.result = (
                    self.task.saved["generate"] / NAMES["audio"] if generated else self.task.saved["video"]
                )
                self.offset = self.startms
                self.length = self.endms - self.startms
                self.prefs.setValue(
                    self.key(),
                    Preview(
                        self.startms, self.endms, self.subs.checkedId(), self.result, self.align.checkedId()
                    ).encode(),
                )
                self.after.setText(ui_text("player.audio") if generated else ui_text("player.render"))
                self.after.setEnabled(True)
                self.player.pause()
                self.playback.switch(True, self.offset)
            if generated:
                self.prefs.remove("remote/" + self.key())
                self.dest = self.task.saved["generate"]
                text = "配音与字幕已保存"
                if self.task.power_message:
                    text += " · " + self.task.power_message
            else:
                self.dest = next(iter(self.task.saved.values())).parent
                self.prefs.setValue("exportFolder", str(self.dest))
                text = "已导出   ·   " + "、".join(LABELS[k] for k in self.task.saved)
            self.open.setEnabled(True)
            self.status(100, text)
            if "video" in self.task.saved:
                self.hub.exported()

    def closeEvent(self, e):
        if self.busy and self.task.remote:
            if not self.remoteChoice(True):
                e.ignore()
                return
        if self.busy:
            e.ignore()
            notify(
                self,
                ui_text("stage.export") if isinstance(self.task.job, Export) else ui_text("stage.dubbing"),
                "请先停止任务或最小化窗口。",
            )
        else:
            self.dubPlayer.stop()
            self.player.stop()


def main() -> int:
    app_identity()
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setStyleSheet(style)
    app.setApplicationVersion(VERSION)
    lock = QLockFile(str(DATA / "video.lock"))
    if not lock.tryLock(0):
        notify(None, ui_text("app.name"), "工作台已打开。")
        return 0
    w = Studio()
    w.show()
    p = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(w.prefs.value("last", str(sample)))
    if p.is_file():
        w.load(p)
    w.hub.start()
    result = app.exec()
    if w.hub.restart:
        w.prefs.sync()
        lock.unlock()
        args = ["-X", "utf8", "-m", "shengying"]
        if w.src:
            args.append(str(w.src))
        if not QProcess.startDetached(sys.executable, args, str(SOURCE))[0]:
            notify(None, "更新已安装", "请重新打开工作台。")
    return result
