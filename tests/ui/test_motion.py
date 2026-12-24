"""Exercise the actual Qt views with isolated preferences and simulated job events."""

import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

import shengying.infrastructure.translation.config as tr
from shengying.infrastructure.translation import service as api
from shengying.presentation.animations.motion import EFFECT_KEY, STAGES, Motion, preference
from shengying.presentation.dialogs.settings import Settings
from shengying.presentation.themes.studio import style
from shengying.presentation.windows.studio import Studio


def transitions():
    m = Motion("orb", "recognize")
    m.set_stage("translate")
    m.advance(0.32)
    assert 0.1 < m.weights[2] < 0.9
    before = m.weights.copy()
    m.set_stage("voice")
    m.advance(0)
    np.testing.assert_allclose(before, m.weights)
    m.advance(0.6)
    m.set_stage("voice")
    m.advance(0.36)
    assert m.weights[3] == 1
    m.set_effect("fluid")
    m.advance(0.17)
    assert 0 < m.orb < 1
    position = m.orb
    m.set_effect("orb")
    m.advance(0)
    assert m.orb == position
    m.advance(0.5)
    assert m.orb == 1
    for stage in (*STAGES, "copy"):
        m.set_stage(stage)
        m.advance(1)
        assert np.isclose(m.weights.sum(), 1)
        assert m.weights[STAGES.index(stage) if stage != "copy" else -1] == 1


def test_motion():
    transitions()
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    app.setStyleSheet(style)
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(tr, "CONFIG", Path(tmp) / "test.dat"),
        patch.object(api, "request", side_effect=AssertionError("preview must stay offline")),
        patch.object(tr.Config, "save", side_effect=AssertionError("effect must not change credentials")),
    ):
        path = str(Path(tmp) / "motion.ini")
        w = Studio()
        w.prefs = QSettings(path, QSettings.IniFormat)
        w.setAttribute(Qt.WA_DontShowOnScreen)
        w.show()
        assert preference(w.prefs) == "fluid"
        w.prefs.setValue(EFFECT_KEY, "unknown")
        assert preference(w.prefs) == "fluid"
        d = Settings(w)
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        assert not d.preview.timer.isActive()
        d.tabs.g.button(1).click()
        assert d.cycle.isActive() and d.preview.timer.isActive()
        assert [b.text() for b in d.effects.g.buttons()] == ["粒子光球", "流体光带"]
        assert d.effects.g.checkedId() == 1
        d.cycle.setInterval(80)
        QTest.qWait(150)
        assert d.stages.g.checkedId() != 2
        d.effects.g.button(0).click()
        d.stages.g.button(1).click()
        assert not d.cycle.isActive()
        assert d.preview.motion.stage == "recognize"
        d.cycleButton.click()
        assert d.cycle.isActive()
        d.tabs.g.button(0).click()
        assert not d.cycle.isActive() and not d.preview.timer.isActive()
        d.reject()
        assert preference(w.prefs) == "fluid"
        d = Settings(w)
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        d.tabs.g.button(1).click()
        d.effects.g.button(0).click()
        d.save.click()
        assert d.result() == 1 and not d.preview.timer.isActive()
        assert preference(QSettings(path, QSettings.IniFormat)) == "orb"
        assert not tr.CONFIG.exists()
        w.controls(True)
        w.t = time.monotonic()
        assert w.sig.motion.effect == "orb" and w.sig.timer.isActive()
        assert w.settings.isEnabled() and not w.editor.isVisible() and w.summary.isVisible()
        w.wave.data = np.linspace(0, 1, 1000)
        for i, stage in enumerate((*STAGES, "copy")):
            w.resize(910 if i % 2 else 1230, 616 if i % 2 else 810)
            w.step(dict(stage=stage, pct=10 * (i + 1), fraction=0.6, detail="60 / 100 段"))
            QTest.qWait(80)
            assert w.sig.isVisible() and w.sig.height() >= 105
            assert w.sig.motion.stage == stage and w.sig.motion is w.bar.motion
            assert w.wave.activity[0] is w.sig.motion and w.wave.pos == 0
            assert w.bar.progress == 10 * (i + 1)
            assert not w.sig.grab().isNull()
        w.retryEvent(
            dict(state="waiting", attempt=1, done=2, total=4, delay=30, reason="503", token="mock")
        )
        assert w.sig.waiting and w.wave.activity is None
        w.retryEvent(dict(state="request", attempt=2, done=2, total=4))
        assert not w.sig.waiting and w.wave.activity
        observed = []

        def choose():
            dlg = app.activeModalWidget()
            if isinstance(dlg, Settings):
                observed.append(
                    (
                        dlg.pages.currentIndex(),
                        dlg.tabs.g.button(0).isEnabled(),
                        dlg.effects.g.checkedId(),
                        w.sig.timer.isActive(),
                    )
                )
                dlg.effects.g.button(1).click()
                dlg.save.click()

        # Keep exec() offscreen as well as the parent window.
        class OffscreenSettings(Settings):
            def __init__(self, parent):
                super().__init__(parent)
                self.setAttribute(Qt.WA_DontShowOnScreen)
                QTimer.singleShot(75, choose)
                QTimer.singleShot(1800, self.reject)

        with patch("shengying.presentation.windows.studio.Settings", OffscreenSettings):
            w.configure()
        assert observed == [(1, False, 0, False)]
        assert w.sig.motion.effect == "fluid" and w.sig.timer.isActive()
        assert w.busy and w.bar.progress == 70 and preference(w.prefs) == "fluid"
        w.showMinimized()
        app.processEvents()
        assert not w.sig.timer.isActive()
        w.showNormal()
        app.processEvents()
        assert w.sig.timer.isActive()
        w.controls(False)
        assert not w.sig.timer.isActive() and w.wave.activity is None and w.editor.isVisible()
        w.close()
    print(
        "PASS preview, interruption, appearance-only save/cancel, six stages, copy, retry, live switch and minimize"
    )


if __name__ == "__main__":
    test_motion()
