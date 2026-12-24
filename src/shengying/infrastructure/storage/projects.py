"""Local project assets and non-destructive export destinations."""

from pathlib import Path
from uuid import uuid4

from shengying.domain.assets import NAMES, PROFILE, TRANSCRIPT, source_id
from shengying.paths import PROJECTS


def folders(source: Path, start: float, duration: float, *, audio: bool = False) -> Path:
    stat = source.stat()
    tag = source_id(source, stat.st_size, stat.st_mtime_ns, start, duration)
    return PROJECTS / ("audio" if audio else "video") / tag


def project(base: Path, tag: str) -> Path:
    name = "profile-" + tag
    if not PROFILE.fullmatch(name):
        raise ValueError("无效的翻译配置标识。")
    return base / name


def latest_project(base: Path) -> Path | None:
    # Saved material can still be exported if the credentials are no longer available.
    candidates = [
        p.parent for p in base.glob("profile-*/" + TRANSCRIPT) if PROFILE.fullmatch(p.parent.name)
    ]
    return max(candidates, key=lambda p: (p / TRANSCRIPT).stat().st_mtime_ns, default=None)


def current(dest, keys):
    if dest is None:
        return False
    try:
        stamp = (dest / TRANSCRIPT).stat().st_mtime_ns
        for k in keys:
            asset = (dest / NAMES[k]).stat()
            if asset.st_size <= (44 if k == "audio" else 3) or asset.st_mtime_ns < stamp:
                return False
        return True
    except OSError:
        return False


def temporary(target):
    return target.with_name(".shengying-" + uuid4().hex + target.suffix)


def targets(directory, stem, items):
    """Keep a matching set of names without overwriting an earlier export."""
    directory.mkdir(parents=True, exist_ok=True)
    suffixes = {"audio": "_dubbed.wav", "zh": "_zh.srt", "both": "_bilingual.srt", "video": "_dubbed.mp4"}
    number = 1
    while True:
        prefix = stem if number == 1 else f"{stem} ({number})"
        paths = {k: directory / (prefix + suffixes[k]) for k in items}
        if not any(p.exists() for p in paths.values()):
            return paths
        number += 1


def copy_asset(source, tmp, progress):
    size = source.stat().st_size
    done = 0
    with source.open("rb") as incoming, tmp.open("xb") as output:
        while chunk := incoming.read(4 * 1024 * 1024):
            output.write(chunk)
            done += len(chunk)
            progress("copy", done, size, source.name)
    if tmp.stat().st_size != size:
        raise OSError("文件写入不完整，请检查磁盘空间。")
