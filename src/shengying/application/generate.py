"""Generate and verify the timed assets for a selected video."""

from pathlib import Path

import numpy as np

from shengying.application.progress import Progress
from shengying.application.remote import check_remote_output, connect, finish_remote
from shengying.application.synthesis import synthesize
from shengying.application.transcript import transcript
from shengying.domain.assets import NAMES, REMOTE_PENDING, TRANSCRIPT
from shengying.domain.events import Topic, emit
from shengying.domain.jobs import Generate
from shengying.infrastructure.compute import local
from shengying.infrastructure.media.ffmpeg import ff, info
from shengying.infrastructure.process import run
from shengying.infrastructure.storage.projects import current, folders, project
from shengying.infrastructure.translation import config


def extract(selection, cache):
    raw = cache / "audio.pcm"
    if not raw.exists():
        duration = selection.available(info(selection.source)[2])
        tmp = cache / "tmp.pcm"
        run(
            [
                ff,
                "-nostdin",
                "-v",
                "error",
                "-y",
                "-ss",
                selection.start,
                "-i",
                selection.source,
                "-t",
                duration,
                "-map",
                "0:a:0",
                "-af",
                "aresample=async=1:first_pts=0,apad",
                "-ar",
                16000,
                "-ac",
                1,
                "-f",
                "s16le",
                tmp,
            ]
        )
        tmp.replace(raw)
    return np.memmap(raw, dtype="<i2", mode="r")


def generate(job: Generate) -> dict[str, Path]:
    cfg = config.load()
    selection = job.selection
    base = folders(selection.source, selection.start, selection.duration)
    dest = project(base, cfg.tag())
    emit(Topic.DESTINATION, path=dest)
    if current(dest, NAMES):
        return {"generate": dest}
    cache = base / "cache"
    cache.mkdir(exist_ok=True, parents=True)
    dest.mkdir(exist_ok=True, parents=True)
    path = dest / TRANSCRIPT
    stages = {"extract": 1}
    if not path.exists():
        stages.update(recognize=15, translate=10)
    progress = Progress(dict(stages, voice=68, align=3))
    progress("extract")
    source = extract(selection, cache)
    rows = transcript(path, source, cache, cfg, progress)
    backend = connect(job.remote) if job.remote else local.synthesize
    pending = dest / REMOTE_PENDING
    if job.remote:
        pending.touch()
    session = synthesize(rows, source, cache, dest, progress, backend)
    if not current(dest, NAMES):
        raise ValueError("项目文件不完整，请检查保存目录。")
    if session:
        check_remote_output(dest, rows)
    pending.unlink(missing_ok=True)
    if session and job.power:
        finish_remote(session, progress)
    return {"generate": dest}
