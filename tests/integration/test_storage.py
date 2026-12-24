from shengying.domain.assets import NAMES, TRANSCRIPT
from shengying.infrastructure.storage.projects import current, latest_project, project, targets


def test_only_current_project_layout(tmp_path):
    for old in ("OpenAI_000000000000", "profile-unspecified"):
        dest = tmp_path / old
        dest.mkdir()
        (dest / TRANSCRIPT).write_text("[]")
    assert latest_project(tmp_path) is None
    dest = project(tmp_path, "0123456789ab")
    dest.mkdir()
    transcript = dest / TRANSCRIPT
    transcript.write_text("[]")
    assert latest_project(tmp_path) == dest
    assert not current(dest, NAMES)
    for name in NAMES.values():
        (dest / name).write_bytes(bytes(64))
    assert current(dest, NAMES)
    import os

    newer = transcript.stat().st_mtime + 10
    os.utime(transcript, (newer, newer))
    assert not current(dest, NAMES)


def test_export_set_uses_shared_suffix(tmp_path):
    (tmp_path / "clip_zh.srt").write_bytes(b"kept")
    result = targets(tmp_path, "clip", ("video", "audio", "zh"))
    assert all(path.stem.startswith("clip (2)_") for path in result.values())
    assert (tmp_path / "clip_zh.srt").read_bytes() == b"kept"
