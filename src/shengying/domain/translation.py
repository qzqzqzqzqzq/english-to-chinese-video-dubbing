"""Shared translation errors and checkpoint identity."""

import hashlib
import json
from typing import TypedDict


class TranslationItem(TypedDict):
    id: int
    duration: float
    text: str


class Error(Exception):
    pass


class Temporary(Error):
    pass


class InvalidTranslation(Error):
    pass


def digest(o: object) -> str:
    return hashlib.sha256(json.dumps(o, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
