"""Decode visual previews without involving the Qt control layer."""

import subprocess as sp
from pathlib import Path
from uuid import uuid4

import av
import numpy as np

from shengying.domain.assets import source_id
from shengying.infrastructure.media.ffmpeg import ff
from shengying.paths import DATA


def still_frame(source: str, milliseconds: int) -> np.ndarray | None:
    """Fetch a frame when the media player cannot display the paused position."""
    with av.open(source) as container:
        stream = container.streams.video[0]
        seconds = milliseconds / 1000
        container.seek(int(seconds / stream.time_base), stream=stream)
        for frame in container.decode(stream):
            if frame.time is not None and frame.time >= seconds - 0.03:
                return frame.to_ndarray(format="rgb24")
    return None


def waveform(source: Path) -> np.ndarray:
    """Cache the normalized peak of each 20 ms audio window."""
    stat = source.stat()
    token = source_id(source, stat.st_size, stat.st_mtime_ns, 0, 0)
    folder = DATA / "waveforms"
    folder.mkdir(parents=True, exist_ok=True)
    cache = folder / (token + ".npy")
    try:
        return np.load(cache, allow_pickle=False)
    except (OSError, ValueError, EOFError):
        pass
    command = [
        ff,
        "-nostdin",
        "-v",
        "error",
        "-i",
        str(source),
        "-map",
        "0:a:0",
        "-ac",
        "1",
        "-ar",
        "8000",
        "-f",
        "s16le",
        "-",
    ]
    parts = []
    with sp.Popen(command, stdout=sp.PIPE, creationflags=sp.CREATE_NO_WINDOW) as proc:
        while chunk := proc.stdout.read(160000):
            samples = np.frombuffer(chunk, "<i2").astype("f")
            samples = np.pad(samples, (0, (-len(samples)) % 160))
            parts.append(np.max(abs(samples.reshape(-1, 160)), 1))
    if proc.returncode or not parts:
        raise ValueError("No waveform available")
    peaks = np.concatenate(parts)
    result = np.sqrt(np.clip(peaks / max(1, np.percentile(peaks, 99)), 0, 1))
    tmp = cache.with_suffix("." + uuid4().hex + ".npy")
    try:
        np.save(tmp, result)
        tmp.replace(cache)
    finally:
        tmp.unlink(missing_ok=True)
    return result
