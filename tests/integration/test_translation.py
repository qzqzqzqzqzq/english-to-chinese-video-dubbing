import json
import sys
import tempfile
import threading
import time
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

import shengying.infrastructure.translation.config as tr
from shengying.application import export as exporter
from shengying.application import generate
from shengying.application import translation as batching
from shengying.domain.jobs import Export, Generate, Selection
from shengying.infrastructure.compute import local
from shengying.infrastructure.media import encoder
from shengying.infrastructure.media.ffmpeg import info
from shengying.infrastructure.media.sample import sample_video
from shengying.infrastructure.translation import service as api
from shengying.presentation.dialogs.settings import Settings
from shengying.workers.video_voice import clip

received = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, obj):
        data = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.headers.get("x-api-key"):
            assert (
                self.headers["x-api-key"] == "ant-key" and self.headers["anthropic-version"] == "2023-06-01"
            )
            assert "Authorization" not in self.headers
            if self.path == "/v1/models":
                self.reply({"data": [{"id": "claude-a"}], "last_id": "claude-a", "has_more": True})
            else:
                assert self.path == "/v1/models?after_id=claude-a"
                self.reply({"data": [{"id": "claude-b"}]})
            return
        if self.headers.get("x-goog-api-key"):
            assert self.headers["x-goog-api-key"] == "google-key" and "Authorization" not in self.headers
            if self.path == "/v1beta/models":
                self.reply(
                    {
                        "models": [
                            {"name": "models/embed", "supportedGenerationMethods": ["embedContent"]}
                        ],
                        "nextPageToken": "ab+c",
                    }
                )
            else:
                assert self.path == "/v1beta/models?pageToken=ab%2Bc"
                self.reply(
                    {
                        "models": [
                            {
                                "name": "models/gemini-2.5-flash",
                                "supportedGenerationMethods": ["generateContent"],
                            }
                        ]
                    }
                )
            return
        assert self.path == "/v1/models"
        if self.headers.get("Authorization") != "Bearer local-test-secret":
            self.send_error(401)
            return
        self.reply({"data": [{"id": "test-B"}, {"id": "test-A"}]})

    def do_POST(self):
        o = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        received.append(o)
        result = json.dumps(dict(translations=[dict(id=1, zh="示例")]))
        if self.path == "/v1/messages":
            assert (
                self.headers["x-api-key"] == "ant-key" and self.headers["anthropic-version"] == "2023-06-01"
            )
            assert o["system"] == tr.PROMPT and o["max_tokens"] > 0
            assert json.loads(o["messages"][0]["content"])["items"][0]["id"] == 1
            self.reply(
                {"content": [{"type": "thinking", "thinking": "ignore"}, {"type": "text", "text": result}]}
            )
            return
        if self.path.startswith("/v1beta/models/"):
            assert self.path.endswith(":generateContent") and self.headers["x-goog-api-key"] == "google-key"
            assert o["systemInstruction"]["parts"][0]["text"] == tr.PROMPT
            assert json.loads(o["contents"][0]["parts"][0]["text"])["items"][0]["id"] == 1
            self.reply(
                {
                    "candidates": [
                        {
                            "finishReason": "STOP",
                            "content": {"parts": [{"thought": True, "text": "ignore"}, {"text": result}]},
                        }
                    ]
                }
            )
            return
        assert self.headers["Authorization"] == "Bearer local-test-secret"
        if o["model"] == "denied":
            self.send_error(403)
            return
        if o["model"] == "balance":
            self.send_response(403)
            self.end_headers()
            self.wfile.write(
                json.dumps(
                    {"error": {"code": "InsufficientBalance", "message": "账户余额不足 local-test-secret"}}
                ).encode()
            )
            return
        chat = self.path == "/v1/chat/completions"
        assert chat or self.path == "/v1/responses"
        doc = json.loads(o["messages"][1]["content"] if chat else o["input"])
        if o["model"] == "limit" and len(doc["items"]) > 2:
            self.send_error(413)
            return
        arr = [dict(id=x["id"], zh="测试中文" + str(x["id"])) for x in reversed(doc["items"])]
        if o["model"] == "bad":
            arr = []
        s = json.dumps(dict(translations=arr))
        self.reply(
            {"choices": [{"message": {"content": s}}]}
            if chat
            else {"output": [{"type": "message", "content": [{"type": "output_text", "text": s}]}]}
        )


def test_translation():
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:" + str(server.server_port)
    app = QApplication.instance() or QApplication([])
    app.setStyle("Fusion")
    with tempfile.TemporaryDirectory() as folder:
        folder = Path(folder)
        tr.CONFIG = folder / "ShengYing" / "translator.dpapi"
        try:
            tr.load()
            raise AssertionError()
        except tr.Error:
            pass
        d = Settings()
        d.setAttribute(Qt.WA_DontShowOnScreen)
        d.show()
        app.processEvents()
        assert d.batch_chars.currentText() == "10000"
        d.hide()
        d.url.setText(url)
        d.key.setText("local-test-secret")

        def click(b):
            b.click()
            for _ in range(300):
                app.processEvents()
                time.sleep(0.01)
                if b.isEnabled():
                    return
            raise AssertionError(d.status.text())

        click(d.refresh)
        assert d.model.count() == 2, d.status.text()
        d.model.setCurrentText("test-A")
        d.effort.setCurrentIndex(5)
        d.batch_chars.setEditText("0")
        d.save.click()
        assert not tr.CONFIG.exists() and "正整数" in d.status.text()
        d.batch_chars.setEditText("12345")
        click(d.test)
        assert "测试中文" in d.status.text(), d.status.text()
        d.save.click()
        assert b"local-test-secret" not in tr.CONFIG.read_bytes()
        c = tr.load()
        assert c == d.config() and c.batch_chars == 12345
        assert Settings().config() == c
        assert received[-1]["reasoning"] == {"effort": "high"}
        assert tr.load() == c
        dialog = Settings()
        for i, key in [(1, "ant-key"), (2, "google-key")]:
            dialog.providers.g.button(i).click()
            assert dialog.key.text() == "" and not dialog.model.currentText()
            dialog.key.setText(key)
            dialog.url.setText(url)
            ids = api.models(dialog.config())
            assert ids == (["claude-a", "claude-b"] if i == 1 else ["gemini-2.5-flash"])
            dialog.model.setCurrentText(ids[0])
            dialog.effort.setCurrentIndex(dialog.effort.findData("high"))
            native = dialog.config()
            assert api.test(native) == "示例"
            if i == 1:
                assert received[-1]["output_config"] == {"effort": "high"}
            else:
                assert received[-1]["generationConfig"]["thinkingConfig"] == {"thinkingBudget": 8192}
                assert api.test(replace(native, model="gemini-3-flash-preview")) == "示例"
                assert received[-1]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "HIGH"}
            native.save()
            assert tr.load() == native and key.encode() not in tr.CONFIG.read_bytes()
        dialog = Settings()
        assert dialog.config() == native
        dialog.providers.g.button(0).click()
        assert dialog.config() == c
        c.save()
        try:
            api.test(replace(c, model="denied"))
            raise AssertionError()
        except tr.Error as error:
            assert "翻译服务 · Responses · HTTP 403" in str(error)
        try:
            api.test(replace(c, model="balance"))
            raise AssertionError()
        except tr.Error as error:
            assert "余额不足" in str(error) and c.key not in str(error)
        assert api.test(replace(c, api="chat")) == "测试中文1"
        assert received[-1]["reasoning_effort"] == "high"
        api.test(replace(c, effort=""))
        assert "reasoning" not in received[-1]
        for fn in [lambda: api.models(replace(c, key="bad")), lambda: api.test(replace(c, model="bad"))]:
            try:
                fn()
                raise AssertionError()
            except tr.Error:
                pass
        rows = [dict(en="hello", start=i, end=i + 0.9) for i in range(26)]
        n = len(received)
        batching.batch(c, rows, folder, lambda *a: None, translate=api.translate)
        assert rows[25]["zh"] == "测试中文26" and len(received) == n + 1
        n = len(received)
        batching.batch(c, rows, folder, lambda *a: None, translate=api.translate)
        assert len(received) == n
        short = rows[:4]
        batching.batch(replace(c, model="limit"), short, folder, lambda *a: None, translate=api.translate)
        assert [len(json.loads(x["input"])["items"]) for x in received[n:]] == [4, 2, 2]
        assert [r["zh"] for r in short] == ["测试中文" + str(i + 1) for i in range(4)]
        assert c.tag() != replace(c, effort="").tag()
        src = sample_video()
        import shengying.application.audio as dub

        with (
            patch("shengying.infrastructure.storage.projects.PROJECTS", folder / "projects"),
            patch.object(sys, "argv", ["audio", str(src), "--draft"]),
        ):
            dub.main()
            assert len(list(folder.glob("projects/audio/*/profile-*/transcript.json"))) == 1
        selection = Selection(src, 0.0, 20.0)

        def run(args, *a, **kw):
            if "video_voice.py" in str(args):
                import numpy as np
                import soundfile as sf

                for z, dur in json.loads((args[-1] / "job.json").read_text("utf8")):
                    sf.write(clip(args[-1], z), 0.1 * np.sin(np.arange(12000) * 0.12), 24000)
            else:
                raise AssertionError(args)

        with (
            patch.object(local, "run", side_effect=run),
            patch.object(generate, "folders", return_value=folder / "video"),
            patch.object(exporter, "folders", return_value=folder / "video"),
        ):
            generate.generate(Generate(selection))
            project = next(folder.glob("video/profile-*"))
            assert not list(project.glob("*.mp4"))
            assert all((project / k).is_file() for k in ("dubbed.wav", "zh.srt", "bilingual.srt"))

            def job(mode, items):
                return Export(selection, project.name, folder / "export", tuple(items), mode, "top")

            with (
                patch.object(tr, "load", side_effect=AssertionError("unexpected credentials")),
                patch.object(generate, "synthesize", side_effect=AssertionError("unexpected synthesis")),
            ):
                with patch.object(encoder, "run", side_effect=AssertionError("unexpected encoding")):
                    exporter.export(job("off", ["audio", "zh"]))
                out = folder / "export"
                assert not list(out.glob("*.mp4"))
                assert next(out.glob("*.wav")).read_bytes() == (project / "dubbed.wav").read_bytes()
                assert next(out.glob("*.srt")).read_bytes() == (project / "zh.srt").read_bytes()
                exporter.export(job("zh", ["video", "audio", "both"]))
                assert (project.parent / "cache/captions.srt").read_bytes() == (
                    project / "zh.srt"
                ).read_bytes()
                assert (
                    next(out.glob("*bilingual.srt")).read_bytes()
                    == (project / "bilingual.srt").read_bytes()
                )
                assert len(list(out.glob("*.wav"))) == 2
                assert not list(out.glob(".shengying-*"))
                assert abs(info(next(out.glob("*.mp4")))[2] - 20) < 0.1
                assert len((project / "bilingual.srt").read_text("utf-8-sig").strip().splitlines()) > len(
                    (project / "zh.srt").read_text("utf-8-sig").strip().splitlines()
                )
    server.shutdown()
    print(
        "OK settings, protected config, models, chat, responses, retries/cache, audio draft and video integration with mock voice"
    )


if __name__ == "__main__":
    test_translation()
