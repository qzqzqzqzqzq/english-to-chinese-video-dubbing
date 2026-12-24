"""Stable locations shared by desktop launchers, workers and tests."""

from pathlib import Path

PACKAGE = Path(__file__).resolve().parent
ROOT = PACKAGE.parents[1]
DATA = ROOT / ".dub"
WORKERS = PACKAGE / "workers"
SOURCE = PACKAGE.parent
PROJECTS = ROOT / "projects"
EXPORTS = ROOT / "exports"
LOGS = DATA / "logs"
DESKTOP_PYTHON = DATA / "venv/Scripts/python.exe"
VOICE_PYTHON = DATA / "lab/env/Scripts/python.exe"
