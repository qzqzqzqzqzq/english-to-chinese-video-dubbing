"""Batch checkpoints and retry policy shared by audio and video tasks."""

import json
import os
import re
import time

from shengying.application.ports import Translate
from shengying.application.retry import delay_or_manual, report_request
from shengying.domain.translation import InvalidTranslation, Temporary, TranslationItem, digest
from shengying.infrastructure.runtime import can_retry

# A recognition row is a timed subtitle, sometimes only part of a sentence.
_SENTENCE_END = re.compile(r"""[.!?。！？][’”"')\]]*\s*$""")


def batch_end(items, start, limit):
    """Exclusive end. Count source characters, without prompt or metadata."""
    end = last_sentence = start
    used = 0
    while end < len(items):
        text = items[end]["text"]
        if used + len(text) > limit:
            break
        used += len(text)
        end += 1
        if _SENTENCE_END.search(text):
            last_sentence = end
    if end < len(items) and last_sentence > start:
        return last_sentence
    return max(start + 1, end)


def _overlong(item, limit):
    """Split a single over-budget row without changing its final subtitle ID."""
    text = item["text"]
    while text:
        cut = min(limit, len(text))
        if len(text) > limit:
            for pattern in (r"[.!?。！？](?=\s|$)", r"[,;，；]|\s"):
                edges = [m.end() for m in re.finditer(pattern, text[:limit])]
                if edges:
                    cut = edges[-1]
                    break
        chunk, text = text[:cut].strip(), text[cut:].lstrip()
        if chunk:
            yield dict(
                item, text=chunk, duration=round(item["duration"] * len(chunk) / len(item["text"]), 3)
            )


def _cached(path, maximum):
    try:
        data = json.loads(path.read_text("utf8"))
    except (FileNotFoundError, ValueError):
        return []
    if (
        isinstance(data, list)
        and len(data) <= maximum
        and all(isinstance(z, str) and z.strip() for z in data)
    ):
        return data
    return []


def batch(cfg, rows, folder, report, translate: Translate):
    if not rows:
        return
    limit = cfg.validate().batch_chars
    total = len(rows)
    items = [
        TranslationItem(id=i + 1, duration=round(r["end"] - r["start"], 3), text=r["en"])
        for i, r in enumerate(rows)
    ]
    tag = cfg.tag()
    # A prefix checkpoint survives cancellation, different budgets and split retries.
    path = folder / ("translated-" + digest([tag, items])[:24] + ".json")
    done = _cached(path, total)
    for row, z in zip(rows, done):
        row["zh"] = z
    if done:
        report(len(done), total)

    def fetch(group, before, after):
        start = time.monotonic()
        wait = 30
        attempt = 0
        i = len(done)
        size = sum(len(it["text"]) for it in group)
        while True:
            attempt += 1
            if can_retry():
                report_request("request", attempt, i, total, end=i + len(group), chars=size)
            try:
                result = translate(cfg, group, before, after)
                if attempt > 1:
                    report_request("success", attempt, i, total)
                return result
            except Temporary as e:
                if time.monotonic() - start > 6 * 3600:
                    raise
                token = os.urandom(12).hex()
                report_request("waiting", attempt, i, total, str(e), wait, token)
                delay_or_manual(wait, token)
                wait = min(300, wait * 2)

    def process(end):
        i = len(done)
        group = items[i:end]
        before = [(items[k]["text"], done[k]) for k in range(max(0, i - 4), i)]
        after = [r["text"] for r in items[end : end + 3]]
        try:
            if len(group) == 1 and len(group[0]["text"]) > limit:
                parts = []
                for piece in _overlong(group[0], limit):
                    part = fetch([piece], before, after)[0]
                    before = (before + [(piece["text"], part)])[-4:]
                    parts.append(part)
                result = ["".join(parts)]
            else:
                result = fetch(group, before, after)
        except InvalidTranslation:
            if len(group) == 1:
                raise
            # Commit the first half before sending the second, so it can be resumed.
            mid = i + len(group) // 2
            process(mid)
            process(end)
            return
        for row, z in zip(rows[i:end], result, strict=True):
            row["zh"] = z
        done.extend(result)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(done, ensure_ascii=False), "utf8")
        tmp.replace(path)
        report(len(done), total)

    while len(done) < total:
        process(batch_end(items, len(done), limit))
