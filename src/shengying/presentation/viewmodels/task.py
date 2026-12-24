"""Own a single desktop job process and project its events onto Qt signals."""

import logging
import subprocess
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QProcessEnvironment, QTemporaryDir, Signal

from shengying.domain.assets import NAMES
from shengying.domain.events import Event, Topic
from shengying.domain.jobs import Export, Generate, Job, encode_job
from shengying.infrastructure.compute.config import secure_write
from shengying.infrastructure.storage.projects import current
from shengying.paths import DESKTOP_PYTHON, LOGS, SOURCE


class TaskViewModel(QObject):
    progress = Signal(dict)
    retry = Signal(dict)
    destination = Signal(object)
    remote_changed = Signal(bool)
    finished = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = None
        self.control = None
        self.job = None
        self.logger = logging.Logger("shengying.job")
        self.reset()

    def reset(self):
        self.buffer = bytearray()
        self.error = ""
        self.translation_error = False
        self.saved = {}
        self.staged = []
        self.remote = False
        self.disconnected = False
        self.cancelled = False
        self.power_message = ""

    @property
    def generated(self):
        return isinstance(self.job, Generate)

    @property
    def success(self):
        if self.generated:
            return current(self.saved.get("generate"), NAMES)
        return (
            isinstance(self.job, Export)
            and set(self.saved) == set(self.job.items)
            and all(path.is_file() for path in self.saved.values())
        )

    def prepare(self, job: Job, authorization=None):
        if self.process is not None:
            raise RuntimeError("配音任务仍在运行")
        self.reset()
        control = QTemporaryDir()
        if not control.isValid():
            raise OSError("无法创建临时目录。")
        if authorization:
            secure_write(Path(control.path()) / "power.dpapi", authorization)
        LOGS.mkdir(parents=True, exist_ok=True)
        self.job = job
        self.log_path = LOGS / ("video.log" if self.generated else "export.log")
        handler = logging.FileHandler(self.log_path, mode="w", encoding="utf-8")
        handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", datefmt="%H:%M:%S"))
        self.logger.addHandler(handler)
        self.control = control

    def start(self):
        proc = self.process = QProcess(self)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("SHENGYING_RETRY_DIR", self.control.path())
        env.insert("PYTHONPATH", str(SOURCE))
        proc.setWorkingDirectory(str(SOURCE))
        proc.setProcessEnvironment(env)
        proc.readyReadStandardOutput.connect(self.read)
        proc.readyReadStandardError.connect(self.diagnostics)
        proc.finished.connect(self.complete)
        proc.errorOccurred.connect(self.failed)
        proc.start(
            str(DESKTOP_PYTHON), ["-X", "utf8", "-u", "-m", "shengying", "--job", encode_job(self.job)]
        )

    def failed(self, error):
        if error == QProcess.FailedToStart:
            self.error = "无法启动配音进程，请检查安装环境。"
            self.complete(1)

    def diagnostics(self):
        if self.process is not None:
            text = bytes(self.process.readAllStandardError()).decode("utf8", "replace").strip()
            if text:
                self.logger.warning(text)

    def read(self):
        if self.process is not None:
            self.feed(bytes(self.process.readAllStandardOutput()))

    def feed(self, chunk: bytes):
        self.buffer.extend(chunk)
        while b"\n" in self.buffer:
            raw, _, self.buffer = self.buffer.partition(b"\n")
            try:
                event = Event.parse(raw.decode("utf8"))
                self.apply(event)
                if event.topic != Topic.RETRY:
                    self.logger.info(event.encode())
            except (ValueError, KeyError, TypeError):
                self.logger.warning("Invalid job event")

    def apply(self, event: Event):
        data = event.data
        match event.topic:
            case Topic.PROGRESS:
                self.progress.emit(data)
            case Topic.RETRY:
                self.retry.emit(data)
            case Topic.REMOTE:
                self.remote = data["state"] == "running"
                if data["state"] == "stopped":
                    self.cancelled = True
                self.remote_changed.emit(self.remote)
            case Topic.POWER:
                self.power_message = data["message"]
            case Topic.DESTINATION:
                self.destination.emit(Path(data["path"]))
            case Topic.STAGING:
                self.staged.append(Path(data["path"]))
            case Topic.RESULT:
                self.saved = {key: Path(path) for key, path in data["paths"].items()}
            case Topic.TRANSLATION_ERROR | Topic.ERROR:
                self.translation_error = event.topic == Topic.TRANSLATION_ERROR
                self.error = data["message"]

    def retry_now(self, token):
        (Path(self.control.path()) / "retry").write_text(token, encoding="ascii")

    def stop_remote(self):
        (Path(self.control.path()) / "stop").touch()

    def detach(self):
        self.disconnected = self.cancelled = True
        process = self.process
        process.kill()
        process.waitForFinished(2500)

    def cancel(self):
        self.cancelled = True
        pid = self.process.processId()
        if pid:
            subprocess.run(
                ["taskkill", "/T", "/F", "/PID", str(pid)],
                creationflags=subprocess.CREATE_NO_WINDOW,
                capture_output=True,
            )

    def complete(self, code, *_):
        if self.process is None:
            return
        self.read()
        self.diagnostics()
        if self.buffer:
            self.feed(b"\n")
        self.process.deleteLater()
        self.process = None
        self.control = None
        self.remote = False
        if isinstance(self.job, Export):
            for tmp in self.staged:
                if tmp.parent == self.job.directory and tmp.name.startswith(".shengying-"):
                    try:
                        tmp.unlink(missing_ok=True)
                    except OSError:
                        self.logger.warning("Cannot remove temporary file %s", tmp)
        for handler in self.logger.handlers[:]:
            self.logger.removeHandler(handler)
            handler.close()
        self.finished.emit(code)
