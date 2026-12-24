"""Keep application layers and the independently deployed worker separate."""

import ast
import sys

from shengying.paths import PACKAGE, ROOT


def imports(tree):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (entry.name for entry in node.names)
        if isinstance(node, ast.ImportFrom):
            if node.module:
                yield node.module


def test_package_boundaries():
    assert not list(ROOT.glob("*.py"))
    for file in PACKAGE.rglob("*.py"):
        assert str(file.relative_to(PACKAGE)).isascii()
        layer = file.relative_to(PACKAGE).parts[0]
        tree = ast.parse(file.read_text("utf8"))
        for name in imports(tree):
            parts = name.split(".")
            if layer == "domain":
                assert parts[0] in sys.stdlib_module_names or parts[:2] == ["shengying", "domain"], (
                    file,
                    name,
                )
            if layer in ("application", "infrastructure", "workers"):
                assert parts[:2] != ["shengying", "presentation"], (file, name)
            if layer == "application":
                assert parts[0] != "PySide6", (file, name)
            if layer == "infrastructure":
                assert parts[:2] != ["shengying", "application"], (file, name)
            if layer == "presentation":
                assert parts[0] not in {
                    "av",
                    "imageio_ffmpeg",
                    "torch",
                    "qwen_tts",
                    "faster_whisper",
                    "paramiko",
                }, (file, name)
            if layer == "workers":
                assert parts[0] != "shengying" or parts[1] == "workers", (file, name)


def test_remote_bundle():
    from shengying.infrastructure.compute.ssh import FILES

    assert {
        "remote_worker.py",
        "video_voice.py",
        "voice_schedule.py",
        "voice_decode.py",
        "install.py",
        "requirements-voice.txt",
    } == set(FILES)
    for name, file in FILES.items():
        assert file.is_file()
        if name.endswith(".py"):
            compile(file.read_bytes(), name, "exec")
