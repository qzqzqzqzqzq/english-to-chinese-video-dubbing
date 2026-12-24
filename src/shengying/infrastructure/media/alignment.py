"""Fit individual speech clips to the source timeline and write bilingual cues."""

import re
import subprocess as sp

import numpy as np
import soundfile as sf

from shengying.domain.assets import NAMES
from shengying.domain.timeline import review, stamp
from shengying.infrastructure.media.ffmpeg import ff

S = 24000


def render(rows, x, dest, folder, read_voice, progress=None):
    total = round(len(x) * S / 16000)
    out = folder / "mix.wav"
    subtitles = []
    issues = review(rows)
    cursor = 0
    silence = np.zeros(S, "f")
    with sf.SoundFile(out, "w", S, 1) as track:
        for i, r in enumerate(rows):
            z = r["zh"].strip()
            if not z:
                continue
            begin = max(cursor, round(r["start"] * S))
            end = round(r["end"] * S)
            nxt = round(rows[i + 1]["start"] * S) if i + 1 < len(rows) else total
            if not re.search(r"\w", z):
                issues.append(f"{stamp(r['start'])} 空白或标点 {r['en']}")
                continue
            v = read_voice(z)
            limit = max(1, min(total, nxt - 960, end + round(max(0, nxt - end) * 0.35)) - begin)
            ratio = len(v) / max(1, min(limit, end - begin))
            speed = max(0.88, min(1.22, ratio), len(v) / limit)
            if speed > 1.35 or ratio < 0.58:
                issues.append(f"{stamp(r['start'])}  {speed:.2f}x  {r['en']}  /  {z}")
            if abs(speed - 1) > 0.02:
                filters = []
                while speed > 2:
                    filters.append("atempo=2")
                    speed /= 2
                filters.append("atempo=" + str(speed))
                unscaled = v
                v = np.frombuffer(
                    sp.run(
                        [
                            ff,
                            "-v",
                            "error",
                            "-f",
                            "f32le",
                            "-ar",
                            str(S),
                            "-ac",
                            "1",
                            "-i",
                            "pipe:0",
                            "-af",
                            ",".join(filters),
                            "-f",
                            "f32le",
                            "-",
                        ],
                        input=v.astype("<f4").tobytes(),
                        stdout=sp.PIPE,
                        check=True,
                    ).stdout,
                    "<f4",
                ).copy()
                if not len(v) or not np.isfinite(v).all() or np.std(v) < 0.0001:
                    v = unscaled
            if len(v) > limit:
                v = np.interp(np.linspace(0, len(v) - 1, limit), np.arange(len(v)), v)
            if not len(v):
                raise ValueError("请在讲稿中合并过短片段 " + str(r))
            k = min(280, len(v) // 2)
            if k:
                v[:k] *= np.linspace(0, 1, k)
                v[-k:] *= np.linspace(1, 0, k)
            original = x[int(r["start"] * 16000) : int(r["end"] * 16000)]
            gain = np.clip((max(1, np.std(original)) / 1500) ** 0.25, 0.8, 1.16) if len(original) else 1.0
            while cursor < begin:
                n = min(begin - cursor, S)
                track.write(silence[:n])
                cursor += n
            track.write(np.tanh(v * 0.095 * gain / max(0.001, np.std(v))))
            cursor += len(v)
            subtitles.append(
                f"{len(subtitles) + 1}\n{stamp(begin / S)} --> {stamp(cursor / S)}\n{z}\n{r['en']}\n\n"
            )
            if progress:
                progress(i + 1, len(rows))
        while cursor < total:
            n = min(total - cursor, S)
            track.write(silence[:n])
            cursor += n
    dest.mkdir(exist_ok=True)
    out.replace(dest / NAMES["audio"])
    (dest / NAMES["both"]).write_text("".join(subtitles), "utf-8-sig")
    (dest / "review.txt").write_text("\n".join(issues), "utf-8-sig")
