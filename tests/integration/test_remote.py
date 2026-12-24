"""Offline checks. All provider calls, devices and credentials are fixtures."""

import base64
import hashlib
import io
import os
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf
from PySide6.QtCore import Qt, QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from scripts import install

import shengying.infrastructure.compute.config as cfg
import shengying.infrastructure.compute.ssh as rv
import shengying.infrastructure.translation.config as translator
from shengying.application import remote as remote_run
from shengying.application.synthesis import synthesize
from shengying.infrastructure.compute import local
from shengying.presentation.components.buttons import Button
from shengying.presentation.components.sheets import Sheet
from shengying.presentation.dialogs.compute import ComputePage, RemoteRun
from shengying.presentation.dialogs.settings import Settings
from shengying.workers.video_voice import cached, clip

PROFILE = cfg.Compute(
    "funhpc",
    "ssh -p 2222 root@gpu.example.com",
    "ssh-fixture",
    "",
    "SHA256:fixture",
    "NVIDIA RTX 4090",
    24576,
)


class RemoteTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for obj, name in [(cfg, "PROFILE"), (translator, "CONFIG")]:
            patcher = patch.object(obj, name, self.root / (name + ".dpapi"))
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_parse_and_pin(self):
        self.assertEqual(cfg.address(PROFILE.command), ("gpu.example.com", 2222, "root"))
        self.assertEqual(cfg.address("ssh user@host -p 23"), ("host", 23, "user"))
        for command in [
            "ssh -p 0 root@gpu",
            "ssh -o ProxyCommand=h root@host",
            "u@h;aaa",
            "a@b sh",
            "x@h:65537",
        ]:
            with self.assertRaises(cfg.RemoteError):
                cfg.address(command)

        class Key:
            fingerprint = "SHA256:fixture"

        rv.Pin(PROFILE.fingerprint).missing_host_key(None, "host", Key)
        with self.assertRaises(rv.Fingerprint):
            rv.Pin("").missing_host_key(None, "host", Key)
        with self.assertRaises(cfg.RemoteError):
            rv.Pin("different").missing_host_key(None, "host", Key)
        PROFILE.save()
        self.assertNotIn(PROFILE.secret.encode(), cfg.PROFILE.read_bytes())
        self.assertEqual(cfg.load(), PROFILE)

    def test_storage_warning(self):
        app = QApplication.instance() or QApplication([])
        info = dict(
            gpu=PROFILE.gpu,
            memory=PROFILE.memory,
            space=5.25,
            ready=False,
            directory="/data/.shengying-test",
        )
        for accept in (False, True):
            page = ComputePage()
            page.verified = PROFILE
            page.modes.g.button(1).click()
            page.command.setText(PROFILE.command)
            page.secret.setText(PROFILE.secret)
            clicked = []

            def decide():
                dlg = app.activeModalWidget()
                if isinstance(dlg, Sheet):
                    label = "继续部署" if accept else "取消"
                    for button in dlg.findChildren(Button):
                        if button.text() == label:
                            # The modal stays active during the exit animation.
                            timer.stop()
                            clicked.append(label)
                            button.click()
                            return
                    dlg.reject()

            timer = QTimer(interval=25)
            timer.timeout.connect(decide)
            with patch.object(rv, "Connection") as connection, patch.object(rv, "verify_sample") as verify:
                server = connection.return_value.__enter__.return_value
                server.code = "test"
                server.rpc.side_effect = [info, dict(status="new"), {}, dict(status="done")]
                timer.start()
                page.check.click()
                for _ in range(100):
                    QTest.qWait(30)
                    if not page.running:
                        break
                timer.stop()
                page.shutdown()
                self.assertFalse(page.running)
                self.assertEqual(len(clicked), 1)
                self.assertEqual(sum(c.args[0] == "start" for c in server.rpc.call_args_list), int(accept))
                self.assertEqual(verify.call_count, int(accept))
                self.assertIn("环境就绪" if accept else "已取消", page.status.text())

    def test_storage_skip_warning(self):
        for space, ready, status in [(16, False, "new"), (2, True, "done"), (3, False, "running")]:
            with patch.object(rv, "Connection") as connection, patch.object(rv, "verify_sample"):
                server = connection.return_value.__enter__.return_value
                server.code = "test"
                info = dict(
                    gpu=PROFILE.gpu, memory=PROFILE.memory, space=space, ready=ready, directory="/home/test"
                )
                server.rpc.side_effect = (
                    [info, dict(status=status)] + ([{}] if status == "new" else []) + [dict(status="done")]
                )
                self.assertEqual(
                    rv.check(
                        PROFILE,
                        lambda msg: None,
                        threading.Event(),
                        lambda _: self.fail("unexpected prompt"),
                    ),
                    PROFILE,
                )

    def test_download_retry_and_verify(self):
        data = b"pinned file"
        name = "speech_tokenizer/config.json"
        path = self.root / name
        with (
            patch.object(install, "QWEN_FILES", {name: hashlib.sha256(data).hexdigest()}),
            patch.object(install.urllib.request, "urlopen") as fetch,
            redirect_stdout(io.StringIO()),
        ):
            fetch.side_effect = [TimeoutError(), io.BytesIO(b"bad"), OSError(), io.BytesIO(data)]
            install.cloud_model(self.root)
            self.assertIn("hf-mirror.com", fetch.call_args.args[0])
            self.assertEqual(path.read_bytes(), data)
            install.cloud_model(self.root)
            self.assertEqual(fetch.call_count, 4)
            path.unlink()
            fetch.side_effect = lambda *a, **kw: io.BytesIO(b"bad")
            with self.assertRaises(RuntimeError):
                install.cloud_model(self.root)
            self.assertFalse(path.exists())
            self.assertFalse(list(self.root.rglob("*.part")))

    def test_bootstrap_error(self):
        with self.assertRaisesRegex(cfg.RemoteError, "uv"):
            rv.describe(dict(status="error", stage="准备独立 Python 安装工具"))

    def test_lost_reply_and_resume(self):
        tasks = {"已在本地": 2, "第一句": 1, "第二句": 1}
        data = io.BytesIO()
        sf.write(data, 0.1 * np.sin(0.15 * np.arange(4800)), 24000, format="WAV")
        wav = data.getvalue()
        folder = self.root
        (folder / "reference.wav").write_bytes(wav)
        clip(folder, "已在本地").write_bytes(wav)
        downloads = []
        calls = []

        class Server:
            def __init__(self, p):
                self.p = p

            def __enter__(self):
                return self

            def __exit__(self, *args):
                pass

            def rpc(self, action, **params):
                if action == "start":
                    calls.append(params)
                    raise rv.Retry()
                self.assert_poll = action
                state = dict(status="new", files={}, sample=False)
                if calls:
                    key = params["missing"][0]
                    downloads.append(key)
                    state["files"][key] = [hashlib.sha256(wav).hexdigest(), base64.b64encode(wav)]
                    state["status"] = "running" if len(params["missing"]) > 1 else "done"
                return state

        msgs = []
        with patch("shengying.infrastructure.compute.ssh.time.sleep"):
            job = rv.synthesize(folder, tasks, lambda *args: msgs.append(args), PROFILE, connection=Server)
        self.assertTrue(job)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["lines"], [["第一句", 1], ["第二句", 1]])
        self.assertEqual(len(set(downloads)), 2)
        self.assertTrue(any("重连" in a[3] for a in msgs))
        self.assertTrue(all(cached(clip(folder, z)) for z in tasks))
        rv.synthesize(folder, tasks, lambda *a: None, PROFILE, connection=Server)
        self.assertEqual(len(calls), 1)
        with self.assertRaises(cfg.RemoteError):
            rv.receive(folder, {"fake": ["测试", 2]}, {"fake": ["bad", base64.b64encode(wav)]})
        self.assertFalse(clip(folder, "测试").exists())

    def test_power_gates(self):
        api = cfg.FunHPC(PROFILE, dict(token="fixture-token", name="abc-snow"))
        machine = dict(uuid=api.name, state=1, port=2222, ssh_password=PROFILE.secret, id=44)
        called = []

        def call(route, **kw):
            called.append(route)
            if route == "instance/info":
                return machine.copy()
            if route == "pvc/save":
                api.backup = kw["data_name"]
            if route == "pvc/user":
                return {"list": [dict(exec_tag=3, name=api.backup, deploy_name=api.name)]}

        api.call = call
        identity = api.identify()
        with self.assertRaises(cfg.RemoteError):
            api.release(identity, lambda: False, print)
        self.assertNotIn("pvc/save", called)
        machine["port"] = 2221
        with self.assertRaises(cfg.RemoteError):
            api.release(identity, lambda: True, print)
        machine["port"] = 2222
        with (
            patch("shengying.infrastructure.compute.config.time.sleep"),
            patch.object(
                api,
                "call",
                side_effect=lambda r, **k: (
                    {"list": [dict(exec_tag=0, name=api.backup, deploy_name=api.name)]}
                    if r == "pvc/user"
                    else call(r, **k)
                ),
            ),
        ):
            with self.assertRaises(cfg.RemoteError):
                api.release(identity, lambda: True, print)
        self.assertNotIn("instance/delete", called)
        api.release(identity, lambda: True, print)
        self.assertEqual(called[-1], "instance/delete")
        self.assertEqual(called.count("instance/delete"), 1)
        with (
            patch("shengying.infrastructure.compute.ssh.release") as release,
            redirect_stdout(io.StringIO()),
        ):
            remote_run.finish_remote((PROFILE, "job", self.root), print)
            release.assert_not_called()
            cfg.secure_write(self.root / "power.dpapi", dict(fingerprint=PROFILE.fingerprint))
            remote_run.finish_remote((PROFILE, None, self.root), print)
            release.assert_not_called()
            self.assertFalse((self.root / "power.dpapi").exists())

    def test_job_integration(self):
        tasks = [
            dict(start=0.1, end=1.1, en="Hello", zh="你好。"),
            dict(start=1.3, end=3.1, en="Two waves", zh="两列波。"),
        ]
        cache = self.root / "cache"
        dest = self.root / "assets"
        cache.mkdir()
        dest.mkdir()
        audio = (1200 * np.sin(np.arange(64000) * 0.1)).astype("int16")
        progress = []

        def remote(folder, todo, report, profile, control):
            self.assertEqual(set(todo), {r["zh"] for r in tasks})
            self.assertEqual(profile, PROFILE)
            self.assertEqual(control, self.root)
            for z in todo:
                sf.write(clip(folder, z), 0.1 * np.sin(np.arange(12000) * 0.1), 24000)
            return "job"

        with (
            patch.dict(os.environ, SHENGYING_RETRY_DIR=str(self.root)),
            patch.object(rv, "synthesize", side_effect=remote),
            patch.object(local, "run", side_effect=AssertionError("Unexpected local TTS")),
        ):
            PROFILE.save()
            session = synthesize(
                tasks,
                audio,
                cache,
                dest,
                lambda *a, **kw: progress.append(a),
                remote_run.connect(PROFILE.fingerprint),
            )
            self.assertEqual(session, (PROFILE, "job", self.root))
            self.assertEqual(sf.info(str(dest / "dubbed.wav")).samplerate, 24000)
            self.assertIn("Two waves", (dest / "bilingual.srt").read_text("utf-8-sig"))
            self.assertIn("两列波", (dest / "zh.srt").read_text("utf-8-sig"))
            self.assertEqual(progress[-1][0], "align")
            remote_run.check_remote_output(dest, tasks)
            (dest / "bilingual.srt").write_text("broken")
            with self.assertRaises(ValueError):
                remote_run.check_remote_output(dest, tasks)

    def test_ui(self):
        app = QApplication.instance() or QApplication([])
        app.setStyle("Fusion")
        d = Settings()
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        d.changePage(2)
        c = d.compute
        self.assertEqual(c.mode(), "local")
        c.modes.g.button(1).click()
        c.command.setText(PROFILE.command)
        c.secret.setText(PROFILE.secret)
        with patch.object(rv, "check", return_value=PROFILE):
            c.check.click()
            QTest.qWait(280)
        self.assertTrue(c.art.timer.isActive())
        d.save.click()
        self.assertEqual(cfg.load(), PROFILE)
        self.assertFalse(translator.CONFIG.exists())
        for profile in [PROFILE, replace(PROFILE, mode="ssh"), PROFILE]:
            sheet = RemoteRun(None, profile)
            sheet.setAttribute(Qt.WA_DontShowOnScreen)
            sheet.show()
            self.assertIsNone(sheet.authorization())
            self.assertEqual(sheet.shutdown.isVisible(), profile.mode == "funhpc")
            if profile.mode == "funhpc":
                sheet.shutdown.click()
                self.assertTrue(sheet.fields.isVisible())
                self.assertFalse(sheet.go.isEnabled())
                sheet.authType.g.button(1).click()
                sheet.name.setText("sample-id")
                sheet.password.setText("fixture")
                self.assertTrue(sheet.go.isEnabled())
                self.assertEqual(sheet.authorization()["token"], "fixture")
                sheet.shutdown.click()
                self.assertIsNone(sheet.authorization())
            sheet.close()


if __name__ == "__main__":
    unittest.main()
