"""On-device English recognition. Load Whisper only for a missing transcript."""

import json
from functools import lru_cache

import numpy as np

from shengying.infrastructure.storage.io import write
from shengying.paths import DATA


@lru_cache(None)
def recognizer():
    from faster_whisper import WhisperModel

    return WhisperModel(str(DATA), device="cpu", compute_type="int8", cpu_threads=6)


def phrases(words):
    buf = []
    for i, (a, b, w) in enumerate(words):
        buf.append(w)
        if len(buf) == 1:
            start = a
        gap = words[i + 1][0] - b if i + 1 < len(words) else 999
        if (
            gap > 0.55
            or (
                b - start > 2.5
                and i + 1 < len(words)
                and words[i + 1][2].strip().lower() in ("and", "but", "so")
            )
            or (b - start > 2.5 and w.endswith(","))
            or i == len(words) - 1
            or (b - start > 1.3 and (w.endswith((".", "?", "!")) or gap > 0.36))
            or (b - start > 4 and (w.endswith(",") or gap > 0.17))
            or b - start > 8
        ):
            yield dict(start=round(start, 3), end=round(b, 3), en="".join(buf).strip())
            buf = []


def transcribe(x, folder, progress=None):
    rows = []
    a = 0

    def report(pos):
        if progress:
            progress(min(int(pos), len(x)), len(x))

    while a < len(x):
        b = len(x)
        if b - a > 185 * 16000:
            mid = a + 170 * 16000
            window = x[mid : mid + 15 * 16000].astype("f").reshape(-1, 4000)
            b = mid + int(np.argmin(np.mean(window**2, axis=1))) * 4000 + 2000
        cache = folder / f"asr2-{a}.json"
        if not cache.exists():
            y = x[a:b].astype("f") / 32768
            words = []
            if np.max(abs(y)) > 0.002:
                segments = recognizer().transcribe(
                    y,
                    language="en",
                    beam_size=4,
                    word_timestamps=True,
                    vad_filter=True,
                    vad_parameters=dict(min_silence_duration_ms=650),
                    condition_on_previous_text=False,
                )[0]
                for seg in segments:
                    report(a + seg.end * 16000)
                    for w in seg.words:
                        if w.end > w.start and w.word.strip():
                            words.append((a / 16000 + w.start, min(b / 16000, a / 16000 + w.end), w.word))
            # Recover pauses included in Whisper word timestamps.
            for j, (t, u, w) in enumerate(words):
                if u - t < 0.48:
                    continue
                offset = max(0, round(t * 16000) - a)
                clip = y[offset : round(u * 16000) - a]
                active = (
                    np.flatnonzero(abs(clip) > max(0.004, np.max(abs(clip)) * 0.045)) if len(clip) else []
                )
                if len(active):
                    words[j] = (
                        t + max(0, active[0] - 480) / 16000,
                        min(u, t + (active[-1] + 640) / 16000),
                        w,
                    )
            write(cache, list(phrases(words)))
        rows += json.loads(cache.read_text("utf8"))
        report(b)
        a = b
    return rows
