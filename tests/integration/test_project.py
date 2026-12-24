"""No network traffic or account changes. Exercise Git in temporary clones."""

import io
import json
import subprocess as sp
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from PySide6.QtCore import QSettings, Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

import shengying.infrastructure.compute.config as remote_config
import shengying.infrastructure.translation.config as translator
import shengying.infrastructure.updates.github as service
import shengying.presentation.dialogs.project as ui
from shengying.presentation.dialogs.settings import Settings
from shengying.presentation.themes.studio import style
from shengying.presentation.windows.studio import Studio


def git(folder, *args):
    return sp.run(
        ["git", "-C", str(folder), *args], check=True, capture_output=True, text=True, encoding="utf8"
    ).stdout.strip()


def immediate(owner, work, done):
    try:
        value = work()
    except service.ProjectError as e:
        done(None, str(e))
    else:
        done(value, None)


class ReleaseTests(unittest.TestCase):
    def test_versions(self):
        self.assertLess(service.version_number("v1.9.9"), service.version_number("1.10.0"))
        for bad in ("v0.2.0-rc1", "latest", "0.0", "../bad", "1.2.3&bad", None):
            with self.assertRaises(service.ProjectError):
                service.version_number(bad)

    def test_public_api(self):
        with patch.object(service, "build_opener") as builder:
            request = builder.return_value.open
            for obj in (dict(tag_name="v1.0.0", prerelease=True), dict(tag_name="v1.0.0", draft=True)):
                request.return_value = io.BytesIO(json.dumps(obj).encode())
                self.assertIsNone(service.latest())
            request.return_value = io.BytesIO(b'{"tag_name":"v99.0.1","body":"example"}')
            self.assertEqual(service.latest().notes, "example")
            self.assertNotIn("Authorization", request.call_args.args[0].headers)
            request.side_effect = HTTPError("stub", 404, "", {}, io.BytesIO())
            self.assertIsNone(service.latest())
            request.side_effect = HTTPError("stub", 403, "", {}, io.BytesIO())
            with self.assertRaises(service.ProjectError):
                service.latest()

    def test_git_clone_update_and_safeguards(self):
        with tempfile.TemporaryDirectory() as folder:
            origin = Path(folder) / "origin.git"
            local = Path(folder) / "用户 工作台"
            origin.mkdir()
            git(origin, "init", "--initial-branch=main")

            def commit(repo, message):
                git(repo, "add", "-A")
                git(
                    repo,
                    "-c",
                    "user.name=Test",
                    "-c",
                    "user.email=user@example.invalid",
                    "-c",
                    "commit.gpgsign=false",
                    "commit",
                    "-m",
                    message,
                )

            def release(version, actual=None):
                (origin / "VERSION").write_text(actual or version, encoding="ascii")
                (origin / "main.py").write_text("# " + version, encoding="utf8")
                commit(origin, version)
                git(origin, "-c", "tag.gpgsign=false", "tag", "v" + version)
                return service.Release("v" + version, "")

            (origin / ".gitignore").write_text(".dub/\nprojects/\n*.mp4\n", encoding="utf8")
            release("0.0.1")
            git(Path(folder), "clone", str(origin), str(local))
            git(local, "remote", "set-url", "origin", service.HOME + ".git")
            # This clone alone redirects the exact public URL to our fixture.
            git(local, "config", "url." + origin.as_uri() + ".insteadOf", service.HOME + ".git")
            for path in (".dub/model", "projects/demo", "example.mp4"):
                file = local / path
                file.parent.mkdir(exist_ok=True)
                file.write_bytes(b"keep")
            first = release("98.1.1")
            service.install_release(first, local)
            self.assertEqual((local / "VERSION").read_text(), "98.1.1")
            self.assertEqual(git(local, "branch", "--show-current"), "main")
            self.assertFalse(git(local, "for-each-ref", "refs/shengying"))
            for path in (".dub/model", "projects/demo", "example.mp4"):
                self.assertEqual((local / path).read_bytes(), b"keep")
            (origin / "example.mp4").write_bytes(b"replace")
            git(origin, "add", "-f", "example.mp4")
            collision = release("98.1.8")
            with self.assertRaisesRegex(service.ProjectError, "重名"):
                service.install_release(collision, local)
            self.assertEqual((local / "example.mp4").read_bytes(), b"keep")
            git(origin, "rm", "example.mp4")
            bad = release("98.1.2", "1.0.0")
            with self.assertRaisesRegex(service.ProjectError, "不一致"):
                service.install_release(bad, local)
            (origin / "requirements.txt").write_text("sample", encoding="utf8")
            new = release("98.1.3")
            with self.assertRaisesRegex(service.ProjectError, "依赖"):
                service.install_release(new, local)
            (local / "main.py").write_text("# custom", encoding="ascii")
            with self.assertRaisesRegex(service.ProjectError, "未提交"):
                service.install_release(new, local)
            self.assertEqual((local / "main.py").read_text(), "# custom")
            commit(local, "local-only")
            with self.assertRaisesRegex(service.ProjectError, "独立提交"):
                service.install_release(new, local)
            self.assertEqual((local / "VERSION").read_text(), "98.1.1")


class ProjectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.app.setStyle("Fusion")
        cls.app.setStyleSheet(style)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        for p in [
            patch.object(translator, "CONFIG", root / "fake.dat"),
            patch.object(remote_config, "PROFILE", root / "fake.compute"),
            patch.object(ui, "background", immediate),
        ]:
            p.start()
            self.addCleanup(p.stop)
        self.w = w = Studio()
        w.setAttribute(Qt.WA_DontShowOnScreen)
        self.prefs = w.prefs = QSettings(str(root / "settings.ini"), QSettings.IniFormat)
        w.show()
        self.addCleanup(w.close)

    def test_badge_skip_and_busy(self):
        w = self.w
        item = service.Release("v99.0.0", "release notes")
        with patch.object(service, "latest", return_value=item) as fetch:
            w.hub.autoCheck()
            w.hub.autoCheck()
            fetch.assert_called_once()
            self.assertTrue(w.newVersion.isVisible())
            w.controls(True)
            self.assertFalse(w.newVersion.isVisible())
            w.controls(False)
            self.assertTrue(w.newVersion.isVisible())

            class Skip(ui.ReleaseSheet):
                def __init__(self, *args):
                    super().__init__(*args)
                    self.setAttribute(Qt.WA_DontShowOnScreen)
                    QTimer.singleShot(20, self.skip.click)
                    QTimer.singleShot(1200, self.reject)

            with patch.object(ui, "ReleaseSheet", Skip):
                w.newVersion.click()
            self.assertFalse(w.newVersion.isVisible())
            self.assertEqual(self.prefs.value("updates/skip"), item.tag)
            d = Settings(w)
            d.setAttribute(Qt.WA_DontShowOnScreen)
            d.changePage(3)
            d.show()
            d.about.auto.click()
            d.save.click()
            self.assertFalse(self.prefs.value("updates/auto", True, type=bool))
            self.prefs.remove("updates/attempt")
            w.hub.autoCheck()
            fetch.assert_called_once()

    def test_confirm_required(self):
        item = service.Release("v99.0.0", "release notes")
        dialog = ui.ReleaseSheet(self.w, item)
        with (
            patch.object(service, "install_release") as install,
            patch.object(service, "latest", return_value=item),
        ):
            install.assert_not_called()
            dialog.install.click()
            install.assert_called_once_with(item)
            self.assertTrue(dialog.result())

    def test_withdrawn_release(self):
        dialog = ui.ReleaseSheet(self.w, service.Release("v99.0.0", "sample"))
        with (
            patch.object(service, "install_release") as install,
            patch.object(service, "latest", return_value=None),
        ):
            dialog.install.click()
            install.assert_not_called()
            self.assertIn("重新检查", dialog.status.text())

    def test_close_settings_during_check(self):
        d = Settings(self.w)
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        d.changePage(3)
        self.assertFalse(d.pendingEdits())
        with patch.object(ui, "background") as runner:
            d.about.check.click()
            d.reject()
            d.deleteLater()
            QTest.qWait(40)
            runner.call_args.args[-1](None, None)
        self.assertFalse(self.w.hub.checking)

    def test_offline_checks_stay_inline(self):
        settings = Settings(self.w)
        settings.setAttribute(Qt.WA_DontShowOnScreen)
        settings.changePage(3)
        settings.show()
        page = settings.about
        self.assertTrue(page.info.isHidden())
        with (
            patch.object(service, "latest", side_effect=service.ProjectError("offline")),
            patch.object(ui, "ReleaseSheet") as release,
        ):
            self.w.hub.autoCheck()
            self.assertTrue(page.info.isHidden())
            page.check.click()
            self.assertTrue(page.check.isEnabled())
            self.assertFalse(page.check.spin.isActive())
            self.assertIn("稍后再试", page.info.text())
            release.assert_not_called()
        self.assertFalse(any(service.REPO in x.text() for x in page.findChildren(QLabel)))
        settings.reject()
        self.assertFalse(page.art.timer.isActive())

    def test_release_notes_and_web_only(self):
        with patch.object(service, "executable", return_value=None), patch.object(ui, "open_page") as page:
            item = service.Release("v2.0.0", '## 改进\n- **字幕** <img src="fake">\n' + "- 新功能\n" * 40)
            d = ui.ReleaseSheet(self.w, item)
            d.setAttribute(Qt.WA_DontShowOnScreen)
            d.show()
            QTest.qWait(50)
            self.assertIn('字幕 <img src="fake">', d.notes.toPlainText())
            self.assertNotIn("**", d.notes.toPlainText())
            self.assertGreater(d.notes.verticalScrollBar().maximum(), 0)
            self.assertTrue(d.install.isHidden())
            d.link.click()
            page.assert_called_once_with(item.page)
            d.reject()
        empty = ui.ReleaseSheet(self.w, service.Release("v2.0.0", ""))
        self.assertTrue(empty.notes.isHidden())

    def test_modal_and_page_transitions(self):
        with patch.object(ui.Sheet, "animated", return_value=True):
            settings = Settings(self.w)
            settings.setAttribute(Qt.WA_DontShowOnScreen)
            settings.show()
            settings.fade.setCurrentTime(55)
            self.assertTrue(0 < settings.lift.level < 1)
            self.assertFalse(settings.grab().isNull())
            settings.fade.setCurrentTime(settings.fade.duration())
            for index in (1, 3, 2, 3):
                settings.changePage(index)
            self.assertTrue(settings.pages.cover.isVisible())
            QTest.qWait(300)
            self.assertIsNone(settings.pages.cover.old)
            self.assertTrue(settings.about.art.isVisible())
            d = ui.Support(settings, "example", False)
            d.setAttribute(Qt.WA_DontShowOnScreen)
            d.show()
            self.assertTrue(d.art.timer.isActive())
            self.assertTrue(d.info.isHidden())
            self.assertFalse(
                any("@example" in x.text() or service.REPO in x.text() for x in d.findChildren(QLabel))
            )
            self.assertIn("@example", d.go.accessibleDescription())
            veil = d.scrim
            self.assertIsNot(veil, settings.scrim)
            d.done(2)
            d.reject()
            QTest.qWait(230)
            self.assertEqual(d.result(), 2)
            self.assertFalse(d.art.timer.isActive())
            QTimer.singleShot(90, d.accept)
            self.assertEqual(d.exec(), 1)
            self.assertIs(settings.panel._sheetVeil, veil)
            QTest.qWait(320)
            self.assertTrue(veil.isHidden())
            self.assertTrue(settings.scrim.isVisible())
            settings.close()
            QTest.qWait(500)
            self.assertTrue(self.w._sheetVeil.isHidden())

    def test_star_only_after_click(self):
        with (
            patch.object(service, "star_after_click", return_value=True) as star,
            patch.object(ui, "open_page") as open_page,
        ):
            d = ui.Support(self.w, "example", False)
            star.assert_not_called()
            d.go.click()
            star.assert_called_once_with("example")
            self.assertTrue(d.go.isHidden())
            web = ui.Support(self.w, "", None)
            web.go.click()
            open_page.assert_called_once_with(service.HOME)
            self.assertEqual(star.call_count, 1)

    def test_already_starred(self):
        with (
            patch.object(service, "star_status", return_value=("me", True)) as check,
            patch.object(ui, "Support") as dialog,
        ):
            for _ in range(5):
                self.w.hub.exported()
            check.assert_called_once()
            dialog.assert_not_called()

    def test_prompt_once(self):
        with (
            patch.object(service, "star_status", return_value=("me", False)),
            patch.object(ui, "Support") as dialog,
        ):
            for _ in range(2):
                self.w.hub.exported()
            dialog.assert_not_called()
            for _ in range(4):
                self.w.hub.exported()
            dialog.return_value.exec.assert_called_once()
            self.assertTrue(self.prefs.value("project/asked", False, type=bool))

    def test_gh_identity(self):
        with patch.object(
            service,
            "_gh",
            side_effect=[
                Mock(returncode=0, stdout="example"),
                Mock(returncode=1, stdout="HTTP/2.0 404 Not Found"),
            ],
        ) as cmd:
            self.assertEqual(service.star_status(), ("example", False))
            self.assertNotIn("PUT", str(cmd.call_args_list))
        with patch.object(service, "_gh", return_value=Mock(returncode=0, stdout="other")) as cmd:
            self.assertFalse(service.star_after_click("example"))
            cmd.assert_called_once()
        with patch.object(service, "_gh", return_value=None):
            self.assertEqual(service.star_status(), ("", None))


if __name__ == "__main__":
    unittest.main()
