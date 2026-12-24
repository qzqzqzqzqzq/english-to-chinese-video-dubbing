"""Reuse or create a timed Mandarin transcript for either input type."""

import json

from shengying.application.ports import ProgressSink
from shengying.application.translation import batch
from shengying.domain.timeline import stamp
from shengying.infrastructure.storage.io import write
from shengying.infrastructure.transcription.whisper import transcribe
from shengying.infrastructure.translation import service


def transcript(path, source, cache, cfg, progress: ProgressSink):
    if path.is_file():
        return json.loads(path.read_text("utf-8-sig"))
    progress("recognize")

    def recognized(done, total):
        progress("recognize", done, total, f"{stamp(done / 16000)[:8]} / {stamp(total / 16000)[:8]}")

    rows = transcribe(source, cache, progress=recognized)
    if not rows:
        raise ValueError("片段里没检测到讲话，请选择有英文讲话的位置")
    progress("translate")
    batch(
        cfg,
        rows,
        cache,
        lambda done, total: progress("translate", done, total, f"{done} / {total} 段"),
        translate=service.translate,
    )
    write(path, rows)
    return rows
