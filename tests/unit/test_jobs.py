import pytest

from shengying.domain.jobs import Export, Generate, Selection, decode_job, encode_job
from shengying.domain.layout import Layout


def test_job_round_trip(tmp_path):
    selection = Selection(tmp_path / "test.mp4", 5.25, 12.0)
    for job in (
        Generate(selection),
        Generate(selection, "host", True),
        Export(
            selection, "profile-0123456789ab", tmp_path, ("video", "both"), "zh", "top", Layout(custom=True)
        ),
    ):
        assert decode_job(encode_job(job)) == job


def test_invalid_job(tmp_path):
    for value in (-1, float("inf"), float("nan"), True):
        with pytest.raises(ValueError):
            Selection(tmp_path / "video", value, 0)
    sel = Selection(tmp_path / "video", 0, 0)
    with pytest.raises(ValueError):
        Generate(sel, power=True)
    for name, items in (
        ("../data", ("video",)),
        ("profile-123456789abc", ("video", "video")),
        ("profile-123456789abc", ("other",)),
        ("profile-123456789abc", ()),
    ):
        with pytest.raises(ValueError):
            Export(sel, name, tmp_path, items, "off", "bottom")
    with pytest.raises(ValueError):
        decode_job('{"action":"run","selection":{"source":"file","start":0,"duration":0}}')
