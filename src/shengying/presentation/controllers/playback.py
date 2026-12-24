"""Coordinate source, dubbed audio and rendered video on one absolute timeline."""

from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Qt, QTimer, QUrl
from PySide6.QtGui import QImage
from PySide6.QtMultimedia import QMediaPlayer

from shengying.infrastructure.media.preview import still_frame
from shengying.presentation.components.icons import icon
from shengying.presentation.components.timeline import tc

if TYPE_CHECKING:
    from shengying.presentation.windows.studio import Studio


class PlaybackController(QObject):
    def __init__(self, view: "Studio"):
        super().__init__(view)
        self.view = view
        self.pending: tuple[int, bool] | None = None
        self.stop_at: int | None = None

    def play_icon(self, *_):
        self.view.play.setIcon(icon("pause" if self.view.player.isPlaying() else "play", "#201933"))

    def silence(self):
        if self.view.volume.value() == 0:
            self.view.volume.setValue(65)
            return
        self.view.audio.setMuted(not self.view.audio.isMuted())
        self.view.dubOutput.setMuted(self.view.audio.isMuted())
        self.view.mute.setIcon(icon("mute" if self.view.audio.isMuted() else "volume"))

    def change_volume(self, v):
        self.view.audio.setVolume(0 if self.audio_preview() else v / 100)
        self.view.audio.setMuted(v == 0)
        self.view.dubOutput.setVolume(v / 100)
        self.view.dubOutput.setMuted(v == 0)
        self.view.mute.setIcon(icon("volume" if v else "mute"))

    def audio_preview(self):
        return (
            self.view.after.isChecked() and self.view.result and self.view.result.suffix.lower() == ".wav"
        )

    def video_offset(self):
        return self.view.offset if self.view.after.isChecked() and not self.audio_preview() else 0

    def absolute(self):
        return self.view.player.position() + self.video_offset()

    def sync_audio(self, *_):
        if not self.audio_preview() or self.pending is not None or not self.view.player.isPlaying():
            if self.view.dubPlayer.isPlaying():
                self.view.dubPlayer.pause()
            return
        pos = self.view.player.position() - self.view.offset
        if 0 <= pos < self.view.length:
            self.view.dubPlayer.setPosition(pos)
            self.view.dubPlayer.play()

    def skip(self, step):
        if self.view.src:
            self.seek(self.absolute() + step)

    def position(self, ms):
        if self.pending is not None:
            return
        w = self.view.wave
        v = ms + self.video_offset()
        if self.audio_preview():
            pos = v - self.view.offset
            if pos >= self.view.length:
                self.view.player.pause()
                self.view.dubPlayer.pause()
            elif pos >= 0 and abs(pos - self.view.dubPlayer.position()) > 170:
                self.view.dubPlayer.setPosition(pos)
        if self.stop_at is not None and v >= self.stop_at:
            self.stop_at = None
            self.view.player.pause()
        w.pos = v
        if not w.drag and (v < w.left or v > w.left + w.span):
            w.zoom(1, v)
        w.update()
        self.view.clock.setText(tc(v))

    def seek(self, v):
        if not self.view.src:
            return
        v = max(0, min(v, self.view.wave.total))
        self.stop_at = None
        if self.view.after.isChecked() and not self.view.offset <= v < self.view.offset + self.view.length:
            self.switch(False, v)
            return
        if self.pending is not None:
            self.pending = (v, self.pending[1])
            return
        self.view.player.setPosition(v - self.video_offset())
        self.position(v - self.video_offset())
        if self.audio_preview():
            self.view.dubPlayer.setPosition(v - self.view.offset)

    def toggle(self):
        self.stop_at = None
        if self.view.player.isPlaying():
            self.view.player.pause()
        elif self.view.src:
            if self.audio_preview() and self.absolute() >= self.view.offset + self.view.length - 10:
                self.seek(self.view.offset)
            self.view.player.play()
        else:
            self.view.choose()

    def play_range(self):
        if not self.view.src:
            return
        w = self.view.wave
        if self.view.after.isChecked() and not (
            self.view.offset <= w.a and w.b <= self.view.offset + self.view.length
        ):
            self.switch(False, w.a)
        self.seek(w.a)
        self.stop_at = w.b
        if self.pending is not None:
            self.pending = (w.a, True)
        else:
            self.view.player.play()

    def compare_switch(self):
        if self.view.after.isEnabled():
            self.switch(not self.view.after.isChecked())

    def switch(self, done, v=None):
        if not self.view.src or (done and not self.view.result):
            return
        playing = self.view.player.isPlaying()
        if v is None:
            v = self.view.wave.pos
        if done and not self.view.offset <= v < self.view.offset + self.view.length:
            v = self.view.offset
        self.stop_at = None
        self.view.compare.button(int(done)).setChecked(True)
        self.view.stack.setCurrentIndex(1)
        self.pending = (v, playing)
        self.view.video.frame = None
        self.view.video.glow = None
        self.view.video.update()
        self.view.dubPlayer.stop()
        if self.audio_preview():
            self.view.dubOutput.setVolume(self.view.volume.value() / 100)
            self.view.dubOutput.setMuted(self.view.audio.isMuted())
            self.view.dubPlayer.setSource(QUrl.fromLocalFile(str(self.view.result)))
            self.view.audio.setVolume(0)
        else:
            self.view.dubPlayer.setSource(QUrl())
            self.view.audio.setVolume(self.view.volume.value() / 100)
        url = QUrl.fromLocalFile(
            str(self.view.result if done and not self.audio_preview() else self.view.src)
        )
        if self.view.player.source() == url:
            self.loaded(QMediaPlayer.LoadedMedia)
        else:
            self.view.player.setSource(url)

    def loaded(self, s):
        if s not in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia) or self.pending is None:
            return
        v, playing = self.pending
        self.pending = None
        ms = max(0, v - self.video_offset())
        self.view.player.play()
        if not playing:
            self.view.player.pause()
        self.view.player.setPosition(ms)
        self.position(ms)
        self.sync_audio()
        if not playing:
            QTimer.singleShot(240, self.ensure_frame)

    def ensure_frame(self):
        if self.view.player.isPlaying() or self.pending or self.view.video.frame is not None:
            return
        ms = self.view.player.position()
        try:
            arr = still_frame(self.view.player.source().toLocalFile(), ms)
            if arr is None:
                return
            height, width = arr.shape[:2]
            self.view.video.frame = QImage(
                arr.data, width, height, arr.strides[0], QImage.Format_RGB888
            ).copy()
            self.view.video.glow = self.view.video.frame.scaled(
                9, 6, Qt.IgnoreAspectRatio, Qt.SmoothTransformation
            )
            self.view.video.update()
        except (OSError, ValueError):
            # The player can still provide the next frame on its own.
            return
