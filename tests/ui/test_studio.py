import subprocess as sp
from pathlib import Path
from tempfile import TemporaryDirectory

import imageio_ffmpeg
from PySide6.QtCore import QSettings, Qt, QTime, QUrl
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from shengying.infrastructure.media.sample import sample_video
from shengying.infrastructure.translation import config as llm
from shengying.presentation.themes.studio import style
from shengying.presentation.viewmodels.project import Preview
from shengying.presentation.windows.studio import Studio


def test_playback():
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(style)
    tmp = TemporaryDirectory()
    llm.CONFIG = Path(tmp.name) / "test.dat"
    w = Studio()
    w.setAttribute(Qt.WA_DontShowOnScreen)
    w.audio.setMuted(True)
    w.prefs = QSettings(str(Path(tmp.name) / "test-ui.ini"), QSettings.IniFormat)
    src = sample_video()
    result = Path(tmp.name) / "clip.mp4"
    sp.run(
        [
            imageio_ffmpeg.get_ffmpeg_exe(),
            "-v",
            "error",
            "-ss",
            "2",
            "-i",
            str(src),
            "-t",
            "20",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-c:a",
            "aac",
            str(result),
        ],
        check=True,
    )
    w.src = src
    w.prefs.setValue(w.key(), Preview(2000, 22000, 1, result, 0).encode())
    w.show()
    w.load(src)
    QTest.qWait(1600)
    print("size", w.width(), w.height(), w.video.size(), w.player.position(), w.wave.pos, len(w.wave.data))
    assert w.wave.part and w.wave.a == 2000 and w.wave.b == 22000
    w.playback.seek(4500)
    w.after.click()
    QTest.qWait(1150)
    print("after", w.player.position(), w.playback.absolute(), w.wave.pos)
    assert abs(w.player.position() - 2500) < 100
    w.before.click()
    QTest.qWait(1150)
    print("before", w.player.position(), w.playback.absolute(), w.wave.pos)
    assert abs(w.player.position() - 4500) < 100
    w.scope.button(0).click()
    assert w.wave.a == 0 and w.wave.b == w.wave.total
    w.scope.button(1).click()
    w.edits[0].setTime(QTime.fromMSecsSinceStartOfDay(2500))
    assert w.wave.a == 2500
    w.wave.fit()
    from PySide6.QtCore import QPoint

    x = w.wave.x(w.wave.b) + 5
    QTest.mousePress(w.wave, Qt.LeftButton, pos=QPoint(x, 52))
    QTest.mouseMove(w.wave, QPoint(x - 50, 52))
    QTest.mouseRelease(w.wave, Qt.LeftButton, pos=QPoint(x - 50, 52))
    print("trim", w.wave.a, w.wave.b)
    assert w.wave.b < 22000
    w.subs.button(2).click()
    assert w.place.isHidden()
    w.subs.button(1).click()
    w.align.button(1).click()
    w.resize(1060, 630)
    w.status(36, "提取音色")
    QTest.qWait(500)
    print("compact", w.width(), w.height(), w.video.size())
    w.player.setSource(QUrl())
    w.close()
    tmp.cleanup()


if __name__ == "__main__":
    test_playback()
