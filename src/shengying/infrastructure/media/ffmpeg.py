"""Shared FFmpeg executable, one-shot commands and video metadata."""

import subprocess as sp

import av
import imageio_ffmpeg

ff = imageio_ffmpeg.get_ffmpeg_exe()


def cmd(*a):
    return sp.check_output([ff, "-nostdin", "-v", "error", "-y", *map(str, a)])


def info(p):
    with av.open(str(p)) as c:
        if not c.streams.video or not c.streams.audio:
            raise ValueError("需要同时包含画面和英文语音的视频")
        v = c.streams.video[0]
        length = float(v.duration * v.time_base) if v.duration else c.duration / 1e6
        return v.width, v.height, length
