"""Prevent UI scenarios from loading a user's credentials or contacting a remote GPU."""

import sys

import pytest


@pytest.fixture(autouse=True)
def isolate_profiles(tmp_path, monkeypatch):
    if sys.platform == "win32":
        from shengying.infrastructure.compute import config as compute
        from shengying.infrastructure.translation import config as translator

        monkeypatch.setattr(translator, "CONFIG", tmp_path / "translation.dpapi")
        monkeypatch.setattr(compute, "PROFILE", tmp_path / "compute.dpapi")
