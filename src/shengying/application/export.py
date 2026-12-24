"""Export finished assets without loading a translator, ASR or speech engine."""

from pathlib import Path

from shengying.application.progress import Progress
from shengying.domain.assets import NAMES
from shengying.domain.events import Topic, emit
from shengying.domain.jobs import Export
from shengying.infrastructure.storage.projects import (
    copy_asset,
    current,
    folders,
    targets,
    temporary,
)


def export(job: Export) -> dict[str, Path]:
    selection = job.selection
    source, start, duration = selection.source, selection.start, selection.duration
    base = folders(source, start, duration)
    dest = base / job.project
    needed = set(job.items) - {"video"}
    stages = {}
    if "video" in job.items:
        stages["encode"] = 5.0
        needed.add("audio")
        if job.mode != "off":
            needed.add(job.mode)
    if set(job.items) - {"video"}:
        stages["copy"] = 0.15
    if not current(dest, needed):
        raise ValueError("项目素材已变化，请重新生成配音。")
    emit(Topic.DESTINATION, path=dest)
    progress = Progress(stages)
    suffix = f"_{round(start * 1000)}-{round((start + duration) * 1000)}ms" if duration else ""
    paths = targets(job.directory, source.stem[:80] + suffix, job.items)
    total = sum((dest / NAMES[key]).stat().st_size for key in job.items if key in NAMES)
    copied = 0

    def saving(stage, count, size, name):
        progress("copy", copied + count, total, name)

    staged = {}
    try:
        for key, target in paths.items():
            tmp = temporary(target)
            staged[target] = tmp
            emit(Topic.STAGING, path=tmp)
            if key == "video":
                from shengying.infrastructure.media.encoder import encode
                from shengying.infrastructure.media.ffmpeg import info

                cache = base / "cache"
                cache.mkdir(exist_ok=True)
                encode(
                    source,
                    start,
                    selection.available(info(source)[2]),
                    job.mode,
                    job.place,
                    cache,
                    dest,
                    tmp,
                    progress,
                    job.layout,
                )
            else:
                progress("copy", copied, total, NAMES[key])
                copy_asset(dest / NAMES[key], tmp, saving)
                copied += tmp.stat().st_size
            if not tmp.stat().st_size:
                raise OSError("文件写入失败。")
        for target, tmp in staged.items():
            tmp.rename(target)
    finally:
        for tmp in staged.values():
            tmp.unlink(missing_ok=True)
    return paths
