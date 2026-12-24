"""Burn the caption layer and mux the aligned Mandarin track."""

from shengying.domain.assets import NAMES
from shengying.domain.events import Topic, emit
from shengying.domain.timeline import stamp
from shengying.infrastructure.media.ffmpeg import cmd, ff, info
from shengying.infrastructure.process import run
from shengying.infrastructure.storage.projects import temporary


def encode(p, a, duration, mode, place, cache, dest, tmp, progress, layout=None):
    progress("encode", detail="准备画面与音轨")
    vf = "pad=ceil(iw/2)*2:ceil(ih/2)*2"
    extra = []
    layer = None
    layer_weight = 0
    if layout is not None:
        from PySide6.QtGui import QImage

        from shengying.infrastructure.media.captions import read_cues, still_args, write_layer
        from shengying.infrastructure.media.filters import filters, video_filter

        first = QImage.fromData(cmd(*still_args(p, a)))
        if first.isNull():
            raise ValueError("无法读取视频画面尺寸")
        geo = layout.geometry(first.width(), first.height())
        if mode == "off":
            vf = video_filter(geo)
        else:
            cues = read_cues(dest / NAMES[mode])
            layer = temporary(tmp.with_suffix(".mkv"))
            emit(Topic.STAGING, path=layer)
            layer_weight = 0.04

            def preparing(i, n):
                progress("encode", i * layer_weight, n, f"字幕排版  {i} / {n}")

            extra = ["-i", layer, "-filter_complex", filters(geo), "-map", "[out]", "-map", "1:a:0"]
    elif mode != "off":
        sub = dest / NAMES[mode]
        (cache / "captions.srt").write_bytes(sub.read_bytes())
        size = 15 if mode == "both" else 18
        vf += f",subtitles=captions.srt:force_style='FontName=Microsoft YaHei,FontSize={size},Outline=1.2,Shadow=0,MarginV=16,Alignment={8 if place == 'top' else 2}'"

    def report(line):
        if line.startswith("out_time_us=") and line[12:].isdigit():
            t = min(duration, int(line[12:]) / 1e6)
            progress(
                "encode",
                duration * layer_weight + t * (1 - layer_weight),
                duration,
                f"{stamp(t)[:8]} / {stamp(duration)[:8]}",
            )

    try:
        if layer:
            write_layer(layer, cues, geo, layout, mode == "both", preparing)
        else:
            extra = ["-map", "0:v:0", "-map", "1:a:0", "-vf", vf]
        run(
            [
                ff,
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-ss",
                a,
                "-i",
                p,
                "-i",
                dest / NAMES["audio"],
                *extra,
                "-t",
                duration,
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "18",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-b:a",
                "160k",
                "-movflags",
                "+faststart",
                "-progress",
                "pipe:1",
                tmp,
            ],
            report,
            cache,
        )
    finally:
        if layer:
            layer.unlink(missing_ok=True)
    progress("encode", 1, 1, "校验画面与音轨")
    if abs(info(tmp)[2] - duration) > 0.25:
        raise ValueError("输出长度异常，请检查视频时间戳")
