"""Linux control program copied to the instance. Control calls use only stdlib."""

import base64
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess as sp
import sys
import tempfile
import time
import wave
from pathlib import Path

CODE = Path(__file__).resolve().parent
BASE = CODE.parent
os.umask(0o077)


def storage(base, candidates):
    """Keep existing deployments stable across reconnects and code upgrades."""
    link = base / "storage"
    if link.is_symlink():
        return link.resolve()
    if any((base / name).exists() for name in ("env", "model", "state.json", "audio")):
        return base
    available = shutil.disk_usage(base).free
    if available >= 16 * 2**30:
        return base
    options = []
    for parent in candidates:
        try:
            if not parent.is_dir() or not os.access(parent, os.W_OK | os.X_OK):
                continue
            if os.statvfs(parent).f_flag & getattr(os, "ST_NOEXEC", 8):
                continue
            free = shutil.disk_usage(parent).free
            if free > available and parent.stat().st_dev != base.stat().st_dev:
                options.append((free, parent))
        except OSError:
            continue
    for _, parent in sorted(options, key=lambda item: item[0], reverse=True):
        try:
            folder = Path(tempfile.mkdtemp(prefix=".shengying-", dir=parent))
            try:
                link.symlink_to(folder, target_is_directory=True)
            except OSError:
                folder.rmdir()
                if link.is_symlink():
                    return link.resolve()
                continue
            return folder
        except OSError:
            continue
    return base


ROOT = (
    storage(BASE, (Path("/data/coding"), Path("/data"), Path("/workspace"), Path.home() / "autodl-tmp"))
    if __name__ == "__main__"
    else BASE
)
ENV = ROOT / "env"
PYTHON = ENV / "bin/python"
MODEL = ROOT / "model"
STATE = ROOT / "state.json"
LOCK = ROOT / "active.lock"
LOG = BASE / "worker.log"
TEST_LINE = "你好，欢迎使用中文配音。"
TEST_WAV = ROOT / "check" / (hashlib.sha256(TEST_LINE.encode()).hexdigest()[:24] + ".wav")
IMAGE_PYTHON = Path("/data/miniconda/envs/torch/bin/python")
MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def write(path, content):
    tmp = path.with_suffix(".tmp-" + str(os.getpid()))
    tmp.write_bytes(content)
    tmp.replace(path)


def state():
    return json.loads(STATE.read_bytes()) if STATE.exists() else {}


def update(**fields):
    record = state()
    record.update(fields)
    write(STATE, json.dumps(record).encode())


def lock():
    handle = LOCK.open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        handle.close()
        return None
    return handle


def probe():
    if sys.platform != "linux":
        return dict(error="请使用 Linux GPU 实例")
    if not ROOT.is_dir():
        return dict(error="云端安装目录不可用，请检查数据盘挂载。")
    result = sp.run(
        ["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
        stdout=sp.PIPE,
        timeout=10,
        text=True,
    )
    if result.returncode or not result.stdout.strip():
        return dict(error="未找到 NVIDIA 显卡，请检查实例状态与驱动")
    name, mb = result.stdout.splitlines()[0].rsplit(",", 1)
    return dict(
        gpu=name.strip(),
        memory=int(mb),
        space=shutil.disk_usage(ROOT).free / 2**30,
        directory=str(ROOT),
        ready=ready(),
    )


def ready():
    return (
        (CODE / "ready").exists()
        and PYTHON.exists()
        and TEST_WAV.exists()
        and (MODEL / "model.safetensors").exists()
        and (MODEL / "speech_tokenizer/model.safetensors").exists()
    )


def watch(args, stage, job, env=None):
    update(stage=stage)
    child = sp.Popen(
        [str(a) for a in args],
        cwd=CODE,
        start_new_session=True,
        env=env,
        stdout=sp.PIPE,
        stderr=sp.STDOUT,
        encoding="utf8",
        errors="replace",
    )
    # Reading stdout in a thread keeps cancellation responsive during downloads.
    import threading

    def read():
        for line in child.stdout:
            print(line.rstrip(), flush=True)
            parts = line.split()
            if not parts:
                continue
            if parts[0] == "Verified" and len(parts) == 2:
                update(stage="已校验模型文件 · " + parts[1])
                continue
            if not state().get("ref"):
                continue
            if parts[0] == "SYNTH" and len(parts) == 5:
                done, total, work, budget = map(float, parts[1:])
                update(
                    stage="合成配音", done=int(done), total=int(total), fraction=work / max(budget, 0.001)
                )
            elif parts[0] == "BATCH" and len(parts) > 1 and parts[1].isdigit():
                update(batch=int(parts[1]))
            elif parts[0] == "DEVICE":
                update(gpu=" ".join(parts[1:])[:64])
            elif parts[0] == "COOLING":
                update(stage="显卡降温")
            elif parts[0] == "COOLED":
                update(stage="合成配音")

    thread = threading.Thread(target=read, daemon=True)
    thread.start()
    try:
        while child.poll() is None:
            if (ROOT / ("stop-" + job)).exists():
                raise InterruptedError
            time.sleep(0.3)
        thread.join()
        if child.returncode:
            raise RuntimeError(stage)
    finally:
        if child.poll() is None:
            os.killpg(child.pid, signal.SIGTERM)
            try:
                child.wait(5)
            except sp.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.wait()
        thread.join(timeout=2)


def supports_venv(python):
    if not python:
        return False
    try:
        return (
            sp.run(
                [
                    str(python),
                    "-c",
                    "import sys,ensurepip,venv; sys.exit(not (3,11)<=sys.version_info[:2]<=(3,12))",
                ],
                stderr=sp.DEVNULL,
                timeout=10,
            ).returncode
            == 0
        )
    except (OSError, sp.TimeoutExpired):
        return False


def image_torch(python):
    """Reuse only tested CUDA builds, with the matching audio extension."""
    try:
        result = sp.run(
            [
                str(python),
                "-c",
                "import torch, torchaudio; "
                "print(torch.__version__ if torch.__version__==torchaudio.__version__ "
                'and torch.cuda.is_available() and torch.cuda.is_bf16_supported() else "")',
            ],
            stdout=sp.PIPE,
            stderr=sp.DEVNULL,
            text=True,
            timeout=40,
        )
        version = result.stdout.strip()
        if result.returncode == 0 and version in ("2.10.0+cu128", "2.11.0+cu128"):
            return version
    except (OSError, sp.TimeoutExpired):
        pass
    return None


def install_packages(pip, args, stage, job):
    if not IMAGE_PYTHON.is_file():
        return watch(pip + args, stage, job)
    try:
        watch(pip + ["--index-url", MIRROR, "--retries", "2", "--timeout", "20"] + args, stage, job)
    except RuntimeError:
        watch(pip + args, stage + " · 切换下载源", job)


def prepare(job):
    if ready():
        return
    shared = None
    if not (ENV / "bin/pip").exists():
        update(stage="检测云端 Python 和 CUDA 环境")
        candidates = (
            IMAGE_PYTHON,
            shutil.which("python3.11"),
            shutil.which("python3.12"),
            shutil.which("python3"),
        )
        python = next((p for p in candidates if supports_venv(p)), None)
        if python:
            if python == IMAGE_PYTHON:
                shared = image_torch(python)
            flags = ["--system-site-packages"] if shared else []
            watch([python, "-m", "venv", *flags, ENV], "创建 Python 环境", job)
        else:
            uv = shutil.which("uv")
            if not uv:
                install_packages(
                    [sys.executable, "-m", "pip", "install"],
                    ["--target", ROOT / "tools", "--only-binary=:all:", "uv"],
                    "准备独立 Python 安装工具",
                    job,
                )
                uv = ROOT / "tools/bin/uv"
            watch([uv, "venv", "--python", "3.11", "--seed", ENV], "创建独立 Python 3.11 环境", job)
        (ROOT / "torch-ready").unlink(missing_ok=True)
    elif IMAGE_PYTHON.is_file() and PYTHON.resolve() == IMAGE_PYTHON.resolve():
        shared = image_torch(PYTHON)
    pip = [PYTHON, "-m", "pip", "install", "--disable-pip-version-check", "--progress-bar", "off"]
    requirements = CODE / "requirements-voice.txt"
    if shared:
        print("Using image PyTorch and torchaudio", shared, flush=True)
        pins = re.sub(r"^(torch|torchaudio)==\S+", r"\1==" + shared, requirements.read_text(), flags=re.M)
        requirements = ROOT / "runtime-requirements.txt"
        write(requirements, pins.encode())
    elif not (ROOT / "torch-ready").exists():
        watch(
            pip
            + [
                "torch==2.11.0+cu128",
                "torchaudio==2.11.0+cu128",
                "--index-url",
                "https://download.pytorch.org/whl/cu128",
            ],
            "安装 CUDA 依赖",
            job,
        )
        (ROOT / "torch-ready").touch()
    install_packages(pip, ["-r", requirements], "安装语音引擎", job)
    watch(
        [
            PYTHON,
            "-c",
            "import torch, qwen_tts; assert torch.cuda.is_available() and torch.cuda.is_bf16_supported()",
        ],
        "检查 CUDA 和 BF16",
        job,
    )
    loader = (
        "install.cloud_model(Path(sys.argv[1]))"
        if IMAGE_PYTHON.is_file()
        else "install.qwen_model(sys.executable, Path(sys.argv[1]))"
    )
    watch(
        [PYTHON, "-c", "import install,sys; from pathlib import Path; " + loader, MODEL],
        "下载并校验语音模型",
        job,
    )
    # No personal audio is needed for a deployment test.
    import array
    import math

    test = ROOT / "check"
    test.mkdir(exist_ok=True)
    with wave.open(str(test / "reference.wav"), "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", "NONE"))
        audio.writeframes(
            array.array(
                "h",
                (
                    int(4600 * math.sin(0.062 * i + math.sin(0.001 * i)) * (1 + 0.55 * math.sin(0.002 * i)))
                    for i in range(64000)
                ),
            ).tobytes()
        )
    write(test / "job.json", json.dumps([[TEST_LINE, 3]]).encode())
    TEST_WAV.unlink(missing_ok=True)
    watch(
        [PYTHON, "-u", CODE / "video_voice.py", test],
        "测试语音合成",
        job,
        dict(os.environ, SHENGYING_MODEL=str(MODEL), PYTHONUTF8="1"),
    )
    if not TEST_WAV.is_file() or TEST_WAV.stat().st_size <= 4044:
        raise RuntimeError("测试语音生成失败")
    (CODE / "ready").touch()


def work(job):
    handle = lock()
    if handle is None or state().get("id") != job:
        return
    try:
        update(status="running", stage="准备环境")
        scratch = ROOT / "tmp"
        scratch.mkdir(exist_ok=True)
        os.environ.update(
            TMPDIR=str(scratch),
            PIP_NO_CACHE_DIR="1",
            UV_CACHE_DIR=str(ROOT / "uv-cache"),
            UV_PYTHON_INSTALL_DIR=str(ROOT / "python"),
            HF_HOME=str(ROOT / "huggingface"),
            XDG_CACHE_HOME=str(ROOT / "cache"),
        )
        prepare(job)
        if state()["ref"]:
            env = dict(os.environ, SHENGYING_MODEL=str(MODEL), PYTHONUTF8="1")
            folder = ROOT / "audio" / state()["ref"]
            watch([PYTHON, "-u", CODE / "video_voice.py", folder], "加载语音模型", job, env)
        update(status="done", stage="已完成")
    except InterruptedError:
        update(status="stopped", stage="已停止")
    except Exception:
        import traceback

        traceback.print_exc()
        update(status="error")
    finally:
        handle.close()


def active():
    handle = lock()
    if handle is None:
        return True
    handle.close()
    record = state()
    return record.get("status") == "starting" and time.time() - record["start"] < 25


def start(job, ref, folder, request):
    # Serialize check-and-start across reconnects, including a lost launch reply.
    with (ROOT / "launch.lock").open("a") as gate:
        fcntl.flock(gate, fcntl.LOCK_EX)
        if active():
            if state().get("id") != job:
                return dict(error="此实例正在处理另一项配音，请待其完成")
            return state()
        if ref:
            folder.mkdir(parents=True, exist_ok=True)
            sample = folder / "reference.wav"
            if not sample.exists() or digest(sample.read_bytes()) != ref:
                data = base64.b64decode(request["sample"], validate=True)
                if digest(data) != ref:
                    raise ValueError
                write(sample, data)
            write(folder / "job.json", json.dumps(request["lines"], ensure_ascii=False).encode())
        (ROOT / ("stop-" + job)).unlink(missing_ok=True)
        record = dict(id=job, status="starting", stage="启动远程任务", ref=ref, start=time.time())
        write(STATE, json.dumps(record).encode())
        args = [sys.executable, str(Path(__file__).resolve()), "work", job]
        with LOG.open("wb") as log:
            if shutil.which("tmux"):
                import shlex

                command = "exec " + shlex.join(args) + " > " + shlex.quote(str(LOG)) + " 2>&1"
                ret = sp.run(
                    ["tmux", "new-session", "-d", "-s", "sy-" + job[:16], command],
                    stdout=log,
                    stderr=sp.STDOUT,
                )
                if ret.returncode == 0:
                    return record
            sp.Popen(args, start_new_session=True, stdin=sp.DEVNULL, stdout=log, stderr=sp.STDOUT)
        return record


def rpc(req):
    action = req["action"]
    if action == "probe":
        return probe()
    if action == "sample":
        return dict(wav=base64.b64encode(TEST_WAV.read_bytes()).decode())
    job, ref = req["job"], req.get("ref", "")
    if not re.fullmatch("[0-9a-f]{64}", job) or (ref and not re.fullmatch("[0-9a-f]{64}", ref)):
        raise ValueError
    folder = ROOT / "audio" / ref
    if action == "start":
        return start(job, ref, folder, req)
    if action == "stop":
        if state().get("id") == job and active():
            (ROOT / ("stop-" + job)).touch()
        return {}
    if action == "idle":
        return dict(idle=not active() and state().get("id") == job and state().get("status") == "done")
    if action != "poll":
        raise ValueError
    busy = active()
    record = state()
    if record.get("id") != job:
        record = dict(status="busy" if busy else "new")
    elif not busy and record["status"] in ("running", "starting"):
        record["status"] = "interrupted"
    files = {}
    size = 0
    for key in req.get("missing", []):
        if not re.fullmatch("[0-9a-f]{24}", key) or not ref:
            raise ValueError
        path = folder / (key + ".wav")
        if not path.exists():
            continue
        try:
            with wave.open(str(path), "rb") as wav:
                if wav.getframerate() != 24000 or wav.getnframes() < 2000:
                    continue
        except (wave.Error, EOFError):
            continue
        data = path.read_bytes()
        files[key] = [digest(data), base64.b64encode(data).decode()]
        size += len(data)
        if size >= 3 * 1024 * 1024 or len(files) >= 32:
            break
    sample = folder / "reference.wav"
    record["sample"] = bool(ref and sample.is_file() and digest(sample.read_bytes()) == ref)
    record["files"] = files
    return record


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "work":
        work(sys.argv[2])
    else:
        try:
            result = rpc(json.load(sys.stdin))
        except FileNotFoundError:
            result = dict(error="找不到远端工具，请检查 Python 3 和 NVIDIA 驱动")
        except Exception:
            result = dict(error="远端任务读写失败，请检查磁盘空间与权限")
        print(json.dumps(result))
