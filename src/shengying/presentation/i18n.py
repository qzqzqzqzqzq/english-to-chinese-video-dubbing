"""Static interface labels. Protocol and storage identifiers are locale independent."""

import json
import os
from functools import lru_cache
from importlib.resources import files

LOCALES = ("zh_CN", "en_US")
DEFAULT = "zh_CN"


@lru_cache(maxsize=len(LOCALES))
def catalog(locale: str) -> dict[str, str]:
    if locale not in LOCALES:
        raise ValueError("Unknown locale")
    resource = files("shengying").joinpath("resources", "locales", locale + ".json")
    return json.loads(resource.read_text(encoding="utf8"))


def ui_text(key: str) -> str:
    locale = os.environ.get("SHENGYING_LOCALE", DEFAULT)
    return catalog(locale if locale in LOCALES else DEFAULT)[key]
