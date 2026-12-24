"""Small callable contracts used at process and model boundaries."""

from pathlib import Path
from typing import Any, Protocol


class ProgressSink(Protocol):
    def __call__(
        self, name: str, done: float = 0, total: float = 1, detail: str = "", work: float | None = None
    ) -> None: ...


class Synthesizer(Protocol):
    def __call__(self, folder: Path, lines: dict[str, float], progress: ProgressSink, /) -> object: ...


class Translate(Protocol):
    def __call__(self, config: Any, items: list[dict], before: list, after: list, /) -> list[str]: ...
