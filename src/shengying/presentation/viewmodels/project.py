"""Map project readiness and selected compute to the next available action."""

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from shengying.domain.assets import NAMES, REMOTE_PENDING
from shengying.domain.jobs import Selection
from shengying.infrastructure.storage.projects import current, folders, latest_project, project
from shengying.presentation.i18n import ui_text

LABELS = {
    "video": ui_text("export.video_file"),
    "audio": ui_text("export.dub"),
    "zh": ui_text("captions.zh"),
    "both": ui_text("captions.both"),
}


@dataclass(frozen=True)
class Preview:
    start: int
    end: int
    mode: int
    path: Path
    place: int

    def encode(self):
        return json.dumps(asdict(self), default=str)

    @classmethod
    def restore(cls, record, total):
        if not record:
            return None
        try:
            data = json.loads(record)
            data["path"] = Path(data["path"])
            item = cls(**data)
            if (
                item.path.is_file()
                and 0 <= item.start < item.end <= total
                and item.mode in (0, 1, 2)
                and item.place in (0, 1)
            ):
                return item
        except (OSError, KeyError, ValueError, TypeError):
            return None


@dataclass
class ProjectViewModel:
    directory: Path | None = None
    ready: bool = False
    pending: bool = False
    remote: bool = False

    @staticmethod
    def key(source: Path) -> str:
        return "file/" + hashlib.sha256(str((source, source.stat().st_mtime_ns)).encode()).hexdigest()[:18]

    def refresh(self, selection: Selection, tag, compute):
        try:
            base = folders(selection.source, selection.start, selection.duration)
            self.directory = project(base, tag) if tag else latest_project(base)
        except OSError:
            self.directory = None
        self.ready = current(self.directory, NAMES)
        self.remote = bool(compute and compute.mode != "local")
        self.pending = bool(
            self.remote
            and not self.ready
            and self.directory
            and (self.directory / REMOTE_PENDING).is_file()
        )

    @property
    def action_text(self):
        if self.ready:
            return ui_text("action.export")
        if self.pending:
            return ui_text("action.reconnect")
        if self.remote:
            return ui_text("action.remote")
        return ui_text("action.generate")
