"""Interface checks with fake credentials and simulated service failures."""

import contextlib
import io
import os
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEvent, QPointF, QSettings, Qt, QTemporaryDir, QTimer
from PySide6.QtGui import QEnterEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import shengying.infrastructure.translation.config as tr
from shengying.application import translation as batching
from shengying.domain.translation import Temporary
from shengying.infrastructure.media.sample import sample_video
from shengying.infrastructure.translation import service as api
from shengying.presentation.components.icons import icon
from shengying.presentation.components.sheets import Notice
from shengying.presentation.components.task import Estimate
from shengying.presentation.dialogs.export import ExportSheet
from shengying.presentation.dialogs.settings import Settings
from shengying.presentation.themes.studio import style
from shengying.presentation.windows.studio import Studio


def test_controls():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(style)
    with tempfile.TemporaryDirectory() as temp:
        tr.CONFIG = Path(temp) / "settings.dat"
        w = Studio()
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.prefs = QSettings(str(Path(temp) / "test.ini"), QSettings.IniFormat)
        w.show()
        w.load(sample_video())
        w.playback.seek(4000)
        QTest.qWait(700)
        assert w.trimTools.isHidden() and w.fitView.isHidden()
        left = w.zoomSlider.mapTo(w, w.zoomSlider.rect().topLeft()).x()
        w.zoomIn.click()
        QTest.qWait(90)
        assert w.wave.span < w.wave.total and w.fitView.isVisible()
        assert w.zoomSlider.mapTo(w, w.zoomSlider.rect().topLeft()).x() == left
        w.fitView.click()
        assert w.wave.span == w.wave.total
        w.scope.button(1).click()
        QTest.qWait(100)
        assert w.trimTools.isVisible()
        for button in (w.cutIn, w.cutOut, w.preview, w.fitView, w.zoomOut, w.zoomIn):
            assert not button.text() and not button.icon().isNull() and button.toolTip()
        assert not w.hoverHint.isVisible()
        app.sendEvent(w.cutIn, QEnterEvent(QPointF(), QPointF(), QPointF()))
        QTest.qWait(460)
        assert w.hoverHint.isVisible() and w.hoverHint.key.text() == "I"
        assert "播放头" in w.hoverHint.description.text()
        app.sendEvent(w.cutIn, QEvent(QEvent.Leave))
        assert w.hoverHint.isHidden()
        w.zoomSlider.setValue(850)
        assert w.wave.span < 6000
        w.fitView.click()
        assert w.wave.left <= w.wave.a and w.wave.left + w.wave.span >= w.wave.b
        w.scope.button(0).click()
        w.bar.active(True)
        with patch("shengying.presentation.components.task.time.monotonic", return_value=100.0):
            w.bar.setValue(16, reset=True)
        with patch("shengying.presentation.components.task.time.monotonic", return_value=101.0):
            w.bar.setValue(40)
        values = [w.bar.displayed(101 + i / 20) for i in range(30)]
        assert 16 < values[8] < 40 and values == sorted(values) and max(values) == 40
        w.bar.setValue(100)
        assert w.bar.displayed(101) == 100
        w.bar.active(False)
        w.bar.setValue(0)
        dlg = Settings(w)
        dlg.setAttribute(Qt.WA_DontShowOnScreen)
        dlg.show()
        dlg.key.setText("fake-test-key")
        dlg.model.setEditText("model-v1")
        dlg.effort.setCurrentIndex(4)
        dlg.url.selectAll()
        QTest.keyClicks(dlg.url, "https://example.invalid/v1")
        QTest.qWait(160)
        assert dlg.key.text() == "fake-test-key" and dlg.model.currentText() == "model-v1"
        assert dlg.effort.currentData() == "medium"
        assert dlg.q.empty()
        dlg.reject()
        QTest.qWait(100)
        export = ExportSheet(w, temp, 0, 1, icon)
        export.setAttribute(Qt.WA_DontShowOnScreen)
        export.show()
        assert (
            export.items() == ["video"]
            and "中文字幕" in export.video.detail
            and "顶部" in export.video.detail
        )
        export.video.click()
        assert not export.ok.isEnabled()
        export.audio.click()
        assert export.items() == ["audio"]
        export.language.g.button(1).click()
        assert export.items() == ["audio", "both"]
        export.video.click()
        assert export.items() == ["video", "audio", "both"] and "中文字幕" in export.video.detail
        export.subs.click()
        assert export.items() == ["video", "audio"]
        export.reject()
        export = ExportSheet(w, temp, 2, 1, icon)
        assert "无字幕" in export.video.detail and "顶部" not in export.video.detail
        export.video.click()
        export.subs.click()
        assert export.items() == ["zh"]
        export.reject()
        estimate = Estimate()
        for n in range(5):
            estimate.record("voice", n / 10, n * 10)
        assert "01:00" in estimate.text(40)
        estimate.record("voice", 0.5, 1300)
        estimate.record("voice", 0.6, 1310)
        assert "00:40" in estimate.text(1310)
        estimate.record("align", 0, 1311)
        assert not estimate.text(1311)
        assert not w.busy
        w.controls(True)
        w.t = time.monotonic()
        w.task.control = QTemporaryDir()
        w.retryEvent(
            dict(
                state="waiting",
                attempt=3,
                done=24,
                total=1656,
                delay=120,
                reason="HTTP 503",
                token="example",
            )
        )
        assert w.retry.isVisible() and "02:00" in w.state.text()
        QTest.qWait(1100)
        w.tick()
        assert "01:59" in w.state.text()
        w.retry.click()
        assert (Path(w.task.control.path()) / "retry").read_text() == "example"
        w.retryEvent(dict(state="request", attempt=4, done=24, total=1656))
        assert w.retry.isHidden() and "第 4 次" in w.state.text()
        w.retryEvent(dict(state="request", attempt=1, done=48, end=295, total=1656, chars=9825))
        assert "49–295" in w.state.text() and "9,825 字符" in w.state.text()
        notice = Notice(w, "停止当前任务？", "已完成的片段会保留，下次可从这里继续。", "停止并保留进度")
        notice.setAttribute(Qt.WA_DontShowOnScreen)
        notice.show()
        QTest.qWait(100)
        notice.keep.click()
        assert notice.result() == 0
        opened = []

        class FailedTranslation(Notice):
            def __init__(self, *args):
                super().__init__(*args)
                self.setAttribute(Qt.WA_DontShowOnScreen)
                opened.append((self.windowTitle(), self.ok.text(), args[2]))
                QTimer.singleShot(50, self.ok.click)

        class TranslationSettings(Settings):
            def __init__(self, *args):
                super().__init__(*args)
                self.setAttribute(Qt.WA_DontShowOnScreen)
                opened.append(self.pages.currentIndex())
                QTimer.singleShot(50, self.reject)

        from shengying.domain.events import Event, Topic
        from shengying.domain.jobs import Generate, Selection

        w.task.job = Generate(Selection(w.src, 0, 20))
        raw = (
            Event(
                Topic.TRANSLATION_ERROR, {"message": "翻译服务 · Responses · HTTP 403 账户余额不足"}
            ).encode()
            + "\n"
        ).encode()
        w.task.feed(raw[:-5])
        w.task.feed(raw[-5:])
        with (
            patch("shengying.presentation.components.sheets.Notice", FailedTranslation),
            patch("shengying.presentation.windows.studio.Settings", TranslationSettings),
        ):
            w.finish(1)
        assert opened == [("翻译失败", "翻译设置", "翻译服务 · Responses · HTTP 403 账户余额不足"), 0]
        assert not w.busy and w.state.text() == "翻译失败"
        w.close()
        c = tr.Config("https://example.invalid", "test", "fake")
        messages = io.StringIO()

        def trigger(state, attempt, done, total, reason="", delay=0, token="", **metadata):
            if state == "waiting":
                threading.Timer(0.1, lambda: (Path(temp) / "retry").write_text(token, "ascii")).start()
            report(state, attempt, done, total, reason, delay, token, **metadata)

        report = batching.report_request
        rows = [dict(start=0, end=1, en="Hello.")]
        with (
            patch.dict(os.environ, SHENGYING_RETRY_DIR=temp),
            patch.object(batching, "report_request", trigger),
            patch.object(api, "translate", side_effect=[Temporary("HTTP 503"), ["你好"]]) as translate,
            contextlib.redirect_stdout(messages),
        ):
            batching.batch(c, rows, Path(temp), lambda *_: None, translate=api.translate)
            assert translate.call_count == 2
        events = [Event.parse(x).data for x in messages.getvalue().splitlines()]
        assert [event["state"] for event in events] == ["request", "waiting", "request", "success"]
        assert all(events[i]["end"] == 1 and events[i]["chars"] == 6 for i in (0, 2))
        assert rows[0]["zh"] == "你好"
        print(
            "PASS address edits, model, key, medium, dialog cancel, countdown, retry signal and mock recovery"
        )


if __name__ == "__main__":
    test_controls()
