"""The boundary between a workbench selection and either independent use case."""

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

from shengying.domain.assets import PROFILE
from shengying.domain.layout import Layout


@dataclass(frozen=True)
class Selection:
    source: Path
    start: float
    duration: float

    def __post_init__(self):
        if not self.source.is_absolute() or not all(
            type(t) in (int, float) and math.isfinite(t) and t >= 0 for t in (self.start, self.duration)
        ):
            raise ValueError("视频路径或时间范围无效。")

    def available(self, length: float) -> float:
        seconds = min(self.duration or length, length - self.start)
        if seconds < 0.5:
            raise ValueError("剩余片段太短，请向前拖动播放位置")
        return seconds


@dataclass(frozen=True)
class Generate:
    selection: Selection
    remote: str | None = None
    power: bool = False

    def __post_init__(self):
        if self.remote is not None and (not isinstance(self.remote, str) or not self.remote.strip()):
            raise ValueError("远程实例指纹无效。")
        if type(self.power) is not bool or (self.power and not self.remote):
            raise ValueError("远程任务参数无效。")


@dataclass(frozen=True)
class Export:
    selection: Selection
    project: str
    directory: Path
    items: tuple[str, ...]
    mode: Literal["zh", "both", "off"]
    place: Literal["top", "bottom"]
    layout: Layout | None = None

    def __post_init__(self):
        if not PROFILE.fullmatch(self.project):
            raise ValueError("项目无效。")
        if (
            not self.items
            or len(set(self.items)) != len(self.items)
            or set(self.items) - {"video", "audio", "zh", "both"}
        ):
            raise ValueError("导出类型无效。")
        if (
            not self.directory.is_absolute()
            or self.mode not in ("zh", "both", "off")
            or self.place not in ("bottom", "top")
        ):
            raise ValueError("导出目录或字幕设置无效。")


Job = Generate | Export


def encode_job(job: Job) -> str:
    return json.dumps(
        {"action": "generate" if isinstance(job, Generate) else "export", **asdict(job)},
        ensure_ascii=False,
        default=str,
    )


def decode_job(message: str) -> Job:
    data = json.loads(message)
    action = data.pop("action")
    selected = data.pop("selection")
    selection = Selection(Path(selected.pop("source")), **selected)
    if action == "generate":
        return Generate(selection, **data)
    if action == "export":
        data["directory"] = Path(data["directory"])
        data["items"] = tuple(data["items"])
        if data.get("layout") is not None:
            data["layout"] = Layout.parse(data["layout"])
        return Export(selection, **data)
    raise ValueError("任务类型无效。")
