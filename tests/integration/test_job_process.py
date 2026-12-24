"""Exercise the same child process, stdio and results as a desktop export."""

import shutil
import sys
from pathlib import Path

import pytest
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from shengying.domain.events import Event, Topic
from shengying.domain.jobs import Export, Generate, Selection
from shengying.infrastructure.storage import projects
from shengying.presentation.viewmodels import task


@pytest.fixture
def selection(monkeypatch, tmp_path):
    source = tmp_path / "试听 [1] course.mp4"
    source.write_bytes(b"no video decode needed for standalone files")
    monkeypatch.setattr(projects, "PROJECTS", tmp_path / "projects")
    return Selection(source, 0, 0)


@pytest.mark.parametrize("missing", [False, True])
def test_export_process(selection, tmp_path, monkeypatch, missing):
    app = QApplication.instance() or QApplication([])
    # Use an isolated source tree so the child cannot reach a real project.
    source = tmp_path / "src"
    shutil.copytree(
        task.SOURCE / "shengying", source / "shengying", ignore=shutil.ignore_patterns("__pycache__")
    )
    monkeypatch.setattr(task, "SOURCE", source)
    monkeypatch.setattr(task, "DESKTOP_PYTHON", Path(sys.executable))
    monkeypatch.setattr(task, "LOGS", tmp_path / "logs")
    dest = projects.project(projects.folders(selection.source, 0.0, 0.0), "0123456789ab")
    dest.mkdir(parents=True)
    (dest / "transcript.json").write_bytes(b"[]")
    audio = b"WAVE" + bytes(128)
    (dest / "dubbed.wav").write_bytes(audio)
    if not missing:
        (dest / "zh.srt").write_text("中文字幕", encoding="utf8")
    output = tmp_path / "导出 结果"
    job = Export(selection, dest.name, output, ("audio", "zh"), "off", "bottom")
    vm = task.TaskViewModel()
    results = []
    progress = []
    vm.finished.connect(results.append)
    vm.progress.connect(progress.append)
    vm.prepare(job)
    control = Path(vm.control.path())
    vm.start()
    for _ in range(400):
        if results:
            break
        QTest.qWait(25)
    app.processEvents()
    assert results == [int(missing)], vm.error
    assert vm.process is None and vm.control is None and not control.exists()
    assert not vm.logger.handlers
    if missing:
        assert vm.error and not vm.success and not output.exists()
        return
    assert vm.success and not vm.error
    assert vm.saved["audio"].read_bytes() == audio
    assert vm.saved["zh"].read_text("utf8") == "中文字幕"
    assert {p["stage"] for p in progress} == {"copy"}
    assert progress[-1]["fraction"] == 1
    assert set(output.iterdir()) == set(vm.saved.values())


def test_partial_event():
    vm = task.TaskViewModel()
    line = Event(Topic.ERROR, {"message": "没有素材"}).encode().encode()
    for byte in line:
        vm.feed(bytes([byte]))
    assert not vm.error
    vm.feed(b"\r\n")
    assert vm.error == "没有素材"


def test_remote_interruption_marks_project(selection, monkeypatch):
    from unittest.mock import Mock

    from shengying.application import generate

    config = Mock()
    config.tag.return_value = "0123456789ab"
    monkeypatch.setattr(generate.config, "load", lambda: config)
    monkeypatch.setattr(generate, "extract", Mock())
    monkeypatch.setattr(generate, "transcript", Mock())
    monkeypatch.setattr(generate, "connect", Mock())
    monkeypatch.setattr(generate, "synthesize", Mock(side_effect=ConnectionError))
    with pytest.raises(ConnectionError):
        generate.generate(Generate(selection, "fingerprint"))
    root = projects.folders(selection.source, 0, 0)
    assert (root / "profile-0123456789ab" / "remote.pending").exists()
