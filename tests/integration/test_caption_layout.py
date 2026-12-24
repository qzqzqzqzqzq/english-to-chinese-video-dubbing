"""Exercise layout editing and render short MP4s without dubbing or API access."""

import json
import tempfile
import wave
from dataclasses import asdict
from pathlib import Path
from unittest.mock import patch

import av
import numpy as np
from PySide6.QtCore import QPoint, QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import shengying.infrastructure.translation.config as translator
from shengying.application import export as exporter
from shengying.domain.jobs import Export, Selection
from shengying.domain.layout import Layout
from shengying.infrastructure.media.captions import read_cues, render_caption
from shengying.infrastructure.media.sample import sample_video
from shengying.infrastructure.storage.io import subtitles
from shengying.presentation.components.icons import icon
from shengying.presentation.dialogs.captions import CaptionSheet
from shengying.presentation.dialogs.export import ExportSheet
from shengying.presentation.themes.studio import style
from shengying.presentation.windows.studio import Studio

SRT = """1
00:00:00,280 --> 00:00:01,552
两列波相遇，会发生什么？
What happens when two waves meet?

2
00:00:02,077 --> 00:00:03,820
两列波的波峰重合时，振幅会加倍。把其中一列波移动半个周期，波峰就会与波谷相遇。
When the peaks of two waves line up, the amplitude doubles. Shift one wave by half a cycle, and each peak meets a trough.
"""


def geometry_checks(cues):
    for w, h in [(1600, 900), (540, 360), (1080, 1920), (721, 405)]:
        for layout in (
            Layout(50, 4),
            Layout(85, 96),
            Layout(15, 30, text_scale=80),
            Layout(50, 50, video_scale=75),
            Layout(50, 90, video_scale=80, video_y=40, custom=True),
        ):
            g = layout.geometry(w, h)
            assert g.width % 2 == g.height % 2 == g.top % 2 == 0
            assert abs(g.video_width / g.width - g.video_height / g.height) < 0.004
            assert abs(g.width - g.video_width - 2 * g.left) <= 2
            assert 0 <= g.top < g.top + g.strip_height <= g.height
            if layout.custom:
                assert g.top >= g.video_height
            for cue in cues:
                layer, bounds = render_caption(g, layout, cue, True)
                alpha = np.frombuffer(layer.constBits(), np.uint8).reshape(g.strip_height, g.width, 4)[
                    :, :, 3
                ]
                assert alpha.max() > 100 and not alpha[[0, -1]].any() and not alpha[:, [0, -1]].any()
                assert abs(bounds.center().x() - layout.x * g.width / 100) < 0.01
    for bad in [dict(x=0, y=0, gap=-1), dict(x=float("nan"), y=2, gap=10), [], {}]:
        try:
            Layout.parse(bad)
        except ValueError:
            continue
        raise AssertionError(bad)


def edit_checks(root, src):
    w = Studio()
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.prefs = QSettings(str(root / "test.ini"), QSettings.IniFormat)
    w.src = src
    w.projectDir = root
    w.wave.a, w.wave.b, w.wave.part = 1000, 5000, True
    w.playback.absolute = lambda: 1450
    w.show()
    sheet = ExportSheet(w, root, 1, 0, icon)
    sheet.setAttribute(Qt.WA_DontShowOnScreen)
    sheet.show()
    assert sheet.layoutButton.isVisible() and sheet.layoutOptions() is None
    sheet.video.click()
    sheet.audio.click()
    assert not sheet.layoutButton.isVisible() and sheet.items() == ["audio"]
    sheet.video.click()
    observations = []

    class DrivenEditor(CaptionSheet):
        def __init__(self, *args):
            super().__init__(*args)
            self.setAttribute(Qt.WA_DontShowOnScreen)
            QTimer.singleShot(6500, self.reject)
            QTimer.singleShot(80, self.exercise)

        def exercise(self):
            if not self.apply.isEnabled():
                if self.isVisible():
                    QTimer.singleShot(80, self.exercise)
                return
            try:
                assert self.current == 0 and self.apply.text() == "应用到选段"
                if observations:
                    self.restore()
                    self.reject()
                    return
                self.canvas.grab()
                anchor = self.canvas.handle.center().toPoint()
                target = anchor - QPoint(50, 65)
                QTest.mousePress(self.canvas, Qt.LeftButton, pos=anchor)
                QTest.mouseMove(self.canvas, target)
                QTest.mouseRelease(self.canvas, Qt.LeftButton, pos=target)
                assert self.value.x < 50 and self.value.y < 90
                saved = self.value
                timestamp = self.seek.value()
                self.long.click()
                assert self.seek.value() == self.cues[1].middle and self.value == saved
                self.long.click()
                assert self.seek.value() == timestamp
                QTest.mouseClick(self.adjust, Qt.LeftButton, pos=QPoint(self.adjust.width() // 4, 15))
                assert 25 < self.value.y < 29 and self.seek.value() == timestamp
                self.center.click()
                assert self.value.x == 50
                self.styleSwitch.g.button(1).click()
                QTest.qWait(80)
                self.canvas.grab()
                assert self.value.custom and self.target == "video"

                def drag(pt, dx, dy):
                    a = pt.toPoint()
                    b = a + QPoint(dx, dy)
                    QTest.mousePress(self.canvas, Qt.LeftButton, pos=a)
                    QTest.mouseMove(self.canvas, b)
                    QTest.mouseRelease(self.canvas, Qt.LeftButton, pos=b)
                    self.canvas.grab()

                drag(self.canvas.videoBox.center(), 24, 20)
                assert self.value.video_x > 50 and self.value.video_y > 42
                drag(self.canvas.videoBox.bottomRight(), -38, -22)
                assert self.value.video_scale < 83
                video = self.value
                drag(self.canvas.handle.center(), -20, -40)
                assert self.target == "text" and self.value.x < 50 and self.value.y < 90
                drag(self.canvas.handle.topRight(), 38, -10)
                assert self.value.text_scale > 100 and self.value.video_scale == video.video_scale
                saved = self.value
                QTest.mousePress(self.seek, Qt.LeftButton, pos=QPoint(12, 15))
                QTest.mouseMove(self.seek, QPoint(self.seek.width() // 2, 15))
                QTest.mouseRelease(self.seek, Qt.LeftButton, pos=QPoint(self.seek.width() * 3 // 4, 15))
                QTest.qWait(420)
                assert self.value == saved and 2900 < self.seek.value() < 3060
                assert self.displayed == self.seek.value() and self.canvas.cue == self.cues[1]
                self.adjust.setValue(1350)
                assert self.value.text_scale == 135 and self.value.video_scale == video.video_scale
                self.undo.click()
                assert self.value == saved
                self.restore()
                assert self.value == self.preset
                self.styleSwitch.g.button(1).click()
                assert self.value == saved
                observations.append(self.value)
                self.apply.click()
            except Exception as error:
                observations.append(error)
                self.reject()

    with patch("shengying.presentation.dialogs.export.CaptionSheet", DrivenEditor):
        sheet.layoutButton.click()
        assert len(observations) == 1 and isinstance(observations[0], Layout), observations
        sheet.layoutButton.click()
    result = sheet.layoutOptions()
    assert result == asdict(observations[0])
    assert "自定义" in sheet.video.detail
    sheet.video.click()
    assert sheet.layoutOptions() is None
    sheet.reject()
    disabled = ExportSheet(w, root, 2, 0, icon)
    assert not disabled.layoutButton.isHidden()
    assert w.savedLayout() is None
    w.prefs.setValue(w.captionKey(), json.dumps(result))
    assert w.savedLayout() == observations[0]
    w.prefs.setValue(w.captionKey(), json.dumps(dict(x=50, y=50, gap=18)))
    assert w.savedLayout() is None
    w.wave.a += 500
    assert w.savedLayout() is None
    w.close()


def video_checks(root, src):
    with wave.open(str(root / "dubbed.wav"), "wb") as output:
        output.setparams((1, 2, 24000, 0, "NONE", "NONE"))
        output.writeframes(bytes(4 * 24000 * 2))
    for mode, layout in [
        ("both", Layout(50, 91.5, video_scale=83, video_y=41.5, custom=True)),
        ("zh", Layout(40, 32, video_x=42, video_y=60, video_scale=130, text_scale=135, custom=True)),
        ("off", Layout(video_scale=60, video_x=61, video_y=66, custom=True)),
    ]:
        out = root.parent / mode
        job = Export(Selection(src, 1, 4), root.name, out, ("video", "zh", "both"), mode, "bottom", layout)
        with patch.object(exporter, "folders", return_value=root.parent):
            exporter.export(job)
        movie = next(out.glob("*.mp4"))
        assert not list(out.glob(".shengying-*"))
        for name in ["zh.srt", "bilingual.srt"]:
            assert next(out.glob("*" + name)).read_bytes() == (root / name).read_bytes()
        with av.open(str(movie)) as v:
            s = v.streams.video[0]
            assert (s.width, s.height, s.frames) == (1600, 900, 100)
            assert s.sample_aspect_ratio in (None, 1)
            assert len(v.streams.audio) == 1 and abs(v.duration / 1e6 - 4) < 0.1
            for frame in v.decode(video=0):
                plane = frame.planes[0]
                data = np.frombuffer(plane, np.uint8).reshape(-1, plane.line_size)[:900, :1600]
                visible = 280 <= round(frame.time * 1000) < 1552 or 2077 <= round(frame.time * 1000) < 3820
                if mode == "both":
                    assert bool((data[750:] > 120).any()) == visible
                    assert data[50:700, :120].max() < 30
                elif mode == "off":
                    assert data[:300].max() < 30 and data[:, :460].max() < 30
                    assert data[360:860, 500:1430].max() > 180
                elif frame.time == 0.92:
                    assert (data[245:331, 400:880] > 226).sum() > 150


def test_caption_layout():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(style)
    with tempfile.TemporaryDirectory() as temp, patch.object(translator, "CONFIG", Path(temp) / "fake"):
        root = Path(temp) / "profile-0123456789ab"
        root.mkdir()
        src = sample_video()
        (root / "transcript.json").write_text("[]", encoding="utf-8")
        (root / "bilingual.srt").write_text(SRT, encoding="utf-8-sig")
        subtitles(root)
        geometry_checks(read_cues(root / "bilingual.srt"))
        edit_checks(root, src)
        video_checks(root, src)
    print("PASS layout, dragging, scope, cancel, long lines, caption timing and MP4 geometry")


if __name__ == "__main__":
    test_caption_layout()
