"""Line-delimited job events. Worker diagnostics use a separate channel."""

import json
from dataclasses import dataclass
from enum import StrEnum


class Topic(StrEnum):
    PROGRESS = "progress"
    REMOTE = "remote"
    RETRY = "retry"
    POWER = "power"
    DESTINATION = "destination"
    STAGING = "staging"
    RESULT = "result"
    TRANSLATION_ERROR = "translation_error"
    ERROR = "error"


@dataclass(frozen=True)
class Event:
    topic: Topic
    data: dict

    def encode(self) -> str:
        return json.dumps({"event": self.topic, "data": self.data}, ensure_ascii=False, default=str)

    @classmethod
    def parse(cls, line: str) -> "Event":
        raw = json.loads(line)
        if not isinstance(raw, dict) or not isinstance(raw.get("data"), dict):
            raise ValueError("Invalid worker event")
        return cls(Topic(raw["event"]), raw["data"])


def emit(topic: Topic, **data) -> None:
    print(Event(topic, data).encode(), flush=True)
