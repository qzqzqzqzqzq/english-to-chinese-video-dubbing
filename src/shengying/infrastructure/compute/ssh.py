"""One pinned SSH instance per job. Reattach via stable job and clip identifiers."""

import base64
import hashlib
import io
import json
import threading
import time
import uuid
from dataclasses import replace

from shengying.domain.events import Topic, emit
from shengying.infrastructure.compute.config import FunHPC, RemoteError, address
from shengying.paths import ROOT, WORKERS
from shengying.workers.video_voice import cached, clip

FILES = {
    "install.py": ROOT / "scripts/install.py",
    "requirements-voice.txt": ROOT / "requirements-voice.txt",
    **{
        name: WORKERS / name
        for name in ("remote_worker.py", "video_voice.py", "voice_schedule.py", "voice_decode.py")
    },
}
DEPLOY = ".shengying"


class Fingerprint(RemoteError):
    pass


class Retry(Exception):
    pass


class Pin:
    def __init__(self, expected):
        self.expected = expected

    def missing_host_key(self, client, hostname, key):
        if not self.expected:
            raise Fingerprint(key.fingerprint)
        if key.fingerprint != self.expected:
            raise RemoteError("主机指纹已变化，请核对实例后重新添加连接。")


class Connection:
    def __init__(self, profile):
        self.profile = profile
        self.ssh = None
        package = {name: path.read_bytes() for name, path in FILES.items()}
        tag = hashlib.sha256(b"".join(package.values())).hexdigest()[:16]
        self.package = package
        self.code = DEPLOY + "/" + tag

    def __enter__(self):
        import paramiko

        conf = self.profile.validate(False)
        host, port, user = address(conf.command)
        client = self.ssh = paramiko.SSHClient()
        client.set_missing_host_key_policy(Pin(conf.fingerprint))
        watchdog = threading.Timer(90, client.close)
        watchdog.daemon = True
        watchdog.start()
        try:
            private = None
            if conf.key:
                try:
                    private = paramiko.PKey.from_path(conf.key, passphrase=conf.secret.encode() or None)
                except Exception:
                    raise RemoteError("无法打开 SSH 私钥，请检查格式和口令。") from None
            client.connect(
                host,
                port=port,
                username=user,
                pkey=private,
                password=None if private else conf.secret,
                allow_agent=False,
                look_for_keys=False,
                timeout=12,
                banner_timeout=15,
                auth_timeout=15,
                channel_timeout=20,
            )
            client.get_transport().set_keepalive(12)
            self.upload()
            return self
        except Exception as exc:
            client.close()
            if isinstance(exc, paramiko.AuthenticationException):
                raise RemoteError("SSH 登录失败，请检查用户名和密码或私钥。") from None
            if isinstance(exc, (OSError, EOFError, paramiko.SSHException)):
                raise Retry("SSH 或 SFTP 连接中断") from None
            raise
        finally:
            watchdog.cancel()

    def __exit__(self, *args):
        self.ssh.close()

    def upload(self):
        with self.ssh.open_sftp() as sftp:
            sftp.get_channel().settimeout(20)
            for directory in [DEPLOY, self.code]:
                try:
                    sftp.stat(directory)
                except FileNotFoundError:
                    sftp.mkdir(directory, mode=0o700)
            for name, data in self.package.items():
                path = self.code + "/" + name
                try:
                    with sftp.open(path, "rb") as existing:
                        if existing.read(len(data) + 1) == data:
                            continue
                except FileNotFoundError:
                    pass
                tmp = path + "." + uuid.uuid4().hex
                sftp.putfo(io.BytesIO(data), tmp)
                try:
                    sftp.posix_rename(tmp, path)
                except OSError:
                    sftp.rename(tmp, path)

    def rpc(self, action, **params):
        import paramiko

        # Bound the whole operation, including the SSH exec acknowledgement.
        watchdog = threading.Timer(65, self.ssh.close)
        watchdog.daemon = True
        watchdog.start()
        try:
            # No user or task strings are interpolated into the shell command.
            cmd = 'cd "$HOME" && python3 -X utf8 ' + self.code + "/remote_worker.py"
            stdin, stdout, stderr = self.ssh.exec_command(cmd, timeout=30)
            stdin.write(json.dumps(dict(action=action, **params), ensure_ascii=False).encode())
            stdin.channel.shutdown_write()
            raw = stdout.read(32 * 1024 * 1024)
            if not raw:
                if (
                    not self.ssh.get_transport()
                    or not self.ssh.get_transport().is_active()
                    or stdout.channel.recv_exit_status() == -1
                ):
                    raise Retry()
                raise RemoteError("无法运行远端程序，请检查 Linux 主目录和 Python 3。")
            result = json.loads(raw)
            if result.get("error"):
                raise RemoteError(str(result["error"])[:140])
            return result
        except (OSError, EOFError, paramiko.SSHException):
            raise Retry() from None
        except (ValueError, AttributeError):
            if not self.ssh.get_transport() or not self.ssh.get_transport().is_active():
                raise Retry() from None
            raise RemoteError("远端返回异常，请检查 SSH 终端启动脚本。") from None
        finally:
            watchdog.cancel()


def check(profile, report, stop, confirm_space=None):
    report("连接主机 · 检查显卡")
    try:
        with Connection(profile) as remote:
            info = remote.rpc("probe")
            cfg = replace(profile, gpu=info["gpu"], memory=info["memory"])
            # A synthetic reference is generated on the server for the smoke test.
            job = hashlib.sha256(("setup-" + remote.code).encode()).hexdigest()
            status = remote.rpc("poll", job=job)
            if info["ready"]:
                verify_sample(remote)
                return cfg
            if status["status"] not in ("starting", "running"):
                if status["status"] == "busy":
                    describe(status)
                if info["space"] < 16 and (confirm_space is None or not confirm_space(info)):
                    return None
                if stop.is_set():
                    return None
                report("正在部署到 " + info["directory"])
                remote.rpc("start", job=job, ref="", lines=[])
            while not stop.wait(1):
                result = remote.rpc("poll", job=job)
                if result["status"] == "done":
                    verify_sample(remote)
                    return cfg
                report(describe(result))
    except Retry:
        raise RemoteError("连接已断开，请检查 SSH、SFTP 和网络后重连。") from None


def verify_sample(remote):
    import soundfile as sf

    from shengying.workers.video_voice import valid

    try:
        data = base64.b64decode(remote.rpc("sample")["wav"], validate=True)
        audio, rate = sf.read(io.BytesIO(data), dtype="float32")
        if rate == 24000 and valid(audio):
            return
    except (KeyError, RuntimeError, ValueError):
        pass
    raise RemoteError("未能读取测试配音，请重新部署语音环境。")


def describe(result):
    stage = str(result.get("stage", "等待远程任务"))[:60]
    if result["status"] == "error":
        if stage.startswith("准备独立 Python 安装工具"):
            raise RemoteError(
                "云端缺少可用的 Python 环境，下载 uv 失败。请检查软件源，或选用带 Python 3.11 / 3.12 和 venv 的镜像。"
            )
        raise RemoteError(stage + "失败，详情见远端 ~/.shengying/worker.log")
    if result["status"] in ("interrupted", "stopped", "new"):
        raise RemoteError("远程任务已中断，请重新连接并继续。")
    if result["status"] == "busy":
        raise RemoteError("此实例正在处理另一个任务，请稍后再试。")
    return stage


def receive(folder, pending, files):
    for key, (expected, encoded) in files.items():
        if key not in pending:
            raise RemoteError("服务器返回了不属于当前任务的音频。")
        data = base64.b64decode(encoded, validate=True)
        target = clip(folder, pending[key][0])
        tmp = target.with_suffix(".download")
        try:
            tmp.write_bytes(data)
            if hashlib.sha256(data).hexdigest() != expected or not cached(tmp):
                raise RemoteError("音频校验失败，保留已同步的片段。")
            tmp.replace(target)
        finally:
            tmp.unlink(missing_ok=True)
        del pending[key]


def synthesize(folder, tasks, progress, profile, control=None, connection=Connection):
    profile.validate()
    if profile.mode == "local":
        raise RemoteError("请选择远程算力。")
    sample = (folder / "reference.wav").read_bytes()
    ref = hashlib.sha256(sample).hexdigest()
    lines = {clip(folder, z).stem: [z, d] for z, d in tasks.items()}
    job = hashlib.sha256(json.dumps([ref, lines], sort_keys=True).encode()).hexdigest()
    pending = {k: v for k, v in lines.items() if not cached(clip(folder, v[0]))}
    total = len(lines)

    def report(msg):
        return progress("voice", total - len(pending), total, msg)

    launched = False
    failures = 0
    attached = False
    announced = 0
    while pending or launched:
        try:
            report("正在连接 · " + profile.label)
            with connection(profile) as remote:
                while True:
                    if control and (control / "stop").exists():
                        remote.rpc("stop", job=job)
                        report("正在停止远程任务")
                        for _ in range(30):
                            status = remote.rpc("poll", job=job)["status"]
                            if status not in ("starting", "running"):
                                emit(Topic.REMOTE, state="stopped")
                                raise RemoteError("远程任务已停止")
                            time.sleep(0.4)
                        raise RemoteError("停止请求已发送，请在远端核对任务状态。")
                    result = remote.rpc("poll", job=job, ref=ref, missing=list(pending))
                    failures = 0
                    files = result.pop("files", {})
                    receive(folder, pending, files)
                    status = result["status"]
                    if status == "busy":
                        describe(result)
                    if status not in ("starting", "running"):
                        if files and pending:
                            report(f"同步配音  {total - len(pending)} / {total} 句")
                            continue
                        if not pending:
                            emit(Topic.REMOTE, state="synced")
                            return job if status == "done" else None
                        if launched:
                            describe(result)
                            raise RemoteError("远端返回的配音不完整，请重新连接继续。")
                        report(f"上传 {len(pending)} 句台词 · " + profile.label)
                        remote.rpc(
                            "start",
                            job=job,
                            ref=ref,
                            lines=list(pending.values()),
                            sample="" if result["sample"] else base64.b64encode(sample).decode(),
                        )
                        launched = True
                        if not attached:
                            emit(Topic.REMOTE, state="running")
                            attached = True
                        continue
                    launched = True
                    if not attached:
                        emit(Topic.REMOTE, state="running")
                        attached = True
                    stage = describe(result)
                    gpu = (
                        str(result.get("gpu", profile.gpu))
                        .replace("NVIDIA ", "")
                        .replace("GeForce ", "")[:35]
                    )
                    count = total - len(pending)
                    done = min(
                        total,
                        max(
                            count,
                            total - int(result.get("total", len(pending))) + int(result.get("done", 0)),
                        ),
                    )
                    detail = f"{done} / {total} 句 · {gpu}"
                    if done > count:
                        detail = f"已合成 {done} / {total} 句 · 已同步 {count} 句"
                    elif stage != "合成配音":
                        detail = f"{stage} · {profile.label}"
                    elif result.get("batch"):
                        detail += f" · {result['batch']} 句并行"
                    announced = max(announced, min(done, total - 1))
                    progress(
                        "voice",
                        announced,
                        total,
                        detail,
                        min(0.999, float(result.get("fraction", count / total))),
                    )
                    if not files:
                        time.sleep(1.2)
        except Retry:
            failures += 1
            delay = min(30, 2 ** min(5, failures))
            if control and (control / "stop").exists():
                raise RemoteError("连接中断，未确认远程停止。请重连或在控制台检查。") from None
            for left in range(delay, 0, -1):
                report(f"连接中断 · {left} 秒后重连 · 已同步 {total - len(pending)} / {total} 句")
                if control and (control / "stop").exists():
                    break
                time.sleep(1)


def release(profile, job, auth, report):
    api = FunHPC(profile, auth)
    identity = api.identify()

    def idle():
        with Connection(profile) as remote:
            return remote.rpc("idle", job=job).get("idle") is True

    return api.release(identity, idle, report)
