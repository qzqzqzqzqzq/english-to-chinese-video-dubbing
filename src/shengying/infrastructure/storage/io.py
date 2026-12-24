import json

from shengying.domain.assets import NAMES


def write(p, data):
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(p)


def save_text(path, text):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text, "utf-8-sig")
    tmp.replace(path)


def subtitles(dest):
    blocks = (dest / NAMES["both"]).read_text("utf-8-sig").strip().split("\n\n")
    save_text(dest / NAMES["zh"], "\n\n".join("\n".join(b.splitlines()[:3]) for b in blocks) + "\n")
