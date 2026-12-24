"""Command-line audio jobs share transcript generation and events with video jobs."""

import argparse
from pathlib import Path

import numpy as np

import shengying.infrastructure.translation.config as llm
from shengying.application.progress import Progress
from shengying.application.transcript import transcript
from shengying.domain.assets import TRANSCRIPT
from shengying.domain.events import Topic, emit
from shengying.domain.jobs import Selection
from shengying.domain.timeline import review
from shengying.infrastructure.media.alignment import render
from shengying.infrastructure.media.ffmpeg import cmd
from shengying.infrastructure.storage.io import subtitles
from shengying.infrastructure.storage.projects import folders, project
from shengying.infrastructure.synthesis.audio import synth


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("source", type=Path)
    ap.add_argument("--draft", action="store_true")
    ap.add_argument("--online", action="store_true")
    ap.add_argument("--start", type=float, default=0)
    ap.add_argument("--duration", type=float)
    args = ap.parse_args()
    try:
        cfg = llm.load()
    except llm.Error as e:
        raise SystemExit(str(e))
    p = args.source.resolve()
    selection = Selection(p, args.start, args.duration or 0.0)
    base = folders(p, selection.start, selection.duration, audio=True)
    folder = base / "cache"
    base = project(base, cfg.tag())
    base.mkdir(parents=True, exist_ok=True)
    emit(Topic.DESTINATION, path=base)
    script = base / TRANSCRIPT
    stages = {"extract": 1}
    if not script.exists():
        stages.update(recognize=15, translate=10)
    if not args.draft:
        stages["voice"] = 68
    progress = Progress(stages)
    progress("extract")
    folder.mkdir(exist_ok=True)
    raw = folder / "audio.pcm"
    if not raw.exists():
        cmd(
            "-ss",
            args.start,
            "-i",
            p,
            *(["-t", args.duration] if args.duration else []),
            "-vn",
            "-ar",
            16000,
            "-ac",
            1,
            "-f",
            "s16le",
            folder / "tmp.pcm",
        )
        (folder / "tmp.pcm").replace(raw)
    x = np.memmap(raw, dtype="<i2", mode="r")
    rows = transcript(script, x, folder, cfg, progress)
    (base / "draft-review.txt").write_text("\n".join(review(rows)), "utf-8-sig")
    if args.draft:
        emit(Topic.RESULT, paths={"draft": script})
        return
    progress("voice")
    dest = base / ("online" if args.online else "local")
    render(
        rows,
        x,
        dest,
        folder,
        lambda text: synth(text, folder, args.online),
        progress=lambda done, total: progress("voice", done, total, f"{done} / {total} 句"),
    )
    subtitles(dest)
    emit(Topic.RESULT, paths={"generate": dest})
