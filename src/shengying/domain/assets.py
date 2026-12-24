"""Stable asset names and project identity for audio and video jobs."""

import re
from hashlib import sha256
from pathlib import Path

NAMES = {"audio": "dubbed.wav", "zh": "zh.srt", "both": "bilingual.srt"}
PROFILE = re.compile(r"profile-[0-9a-f]{12}")
TRANSCRIPT = "transcript.json"
REMOTE_PENDING = "remote.pending"


def source_id(source: Path, size: int, modified_ns: int, start: float, duration: float) -> str:
    """Use one identity for equivalent times such as 0 and 0.0."""
    values = (str(source), size, modified_ns, float(start) or 0.0, float(duration) or 0.0)
    return sha256(repr(values).encode()).hexdigest()[:24]
