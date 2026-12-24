"""Prepare speaker reference, synthesize unique lines and align the resulting clips."""

import hashlib
import re

import soundfile as sf

from shengying.application.ports import Synthesizer
from shengying.infrastructure.media.alignment import render
from shengying.infrastructure.storage.io import subtitles, write
from shengying.workers.video_voice import clip


def synthesize(rows, x, cache, dest, progress, backend: Synthesizer):
    todo = {r["zh"].strip(): r["end"] - r["start"] for r in rows if re.search(r"\w", r["zh"])}
    if not todo:
        raise ValueError("没有可以合成的台词")
    first = max(rows[:50], key=lambda r: min(6, r["end"] - r["start"]))
    ref = x[int(first["start"] * 16000) : int(min(first["start"] + 6, first["end"]) * 16000)]
    if len(ref) < 32000:
        ref = x[int(first["start"] * 16000) : int((first["start"] + 5) * 16000)]
    voice = cache / ("voice-" + hashlib.sha256(ref.tobytes()).hexdigest()[:10])
    voice.mkdir(exist_ok=True)
    sf.write(voice / "reference.wav", ref, 16000)
    write(voice / "job.json", list(todo.items()))
    progress("voice", detail="加载模型与讲者音色")
    session = backend(voice, todo, progress)
    progress("align")

    def align(i, n):
        progress("align", i, n, f"{i} / {n} 段")

    render(
        rows,
        x,
        dest,
        cache,
        progress=align,
        read_voice=lambda z, *args: sf.read(clip(voice, z), dtype="float32")[0],
    )
    subtitles(dest)
    return session
