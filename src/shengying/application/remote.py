"""Bind one remote run to a verified profile and optional per-run release."""

import os
import re
from pathlib import Path

import soundfile as sf

from shengying.domain.assets import NAMES
from shengying.domain.events import Topic, emit
from shengying.infrastructure.compute import config, ssh


def connect(fingerprint):
    profile = config.load()
    if profile.mode == "local" or fingerprint != profile.fingerprint:
        raise ValueError("算力配置已改变，请重新开始任务。")
    control = Path(os.environ["SHENGYING_RETRY_DIR"])

    def synthesize(voice, lines, progress):
        job = ssh.synthesize(voice, lines, progress, profile, control)
        return profile, job, control

    return synthesize


def finish_remote(session, progress):
    profile, job, control = session
    authorization = control / "power.dpapi"
    if not authorization.is_file():
        return
    message = "未执行关机，请检查趣算云实例状态"
    try:
        auth = config.secure_read(authorization)
        authorization.unlink()
        if job and profile.mode == "funhpc" and auth.get("fingerprint") == profile.fingerprint:

            def report(detail):
                return progress("align", 1, 1, detail)

            message = ssh.release(profile, job, auth, report)
        else:
            message = "未执行关机，请在趣算云检查实例"
    except config.RemoteError as exc:
        message = str(exc)
    except Exception:
        message = "关机状态待确认，请在趣算云控制台检查"
    emit(Topic.POWER, message=message)


def check_remote_output(dest, rows):
    from shengying.infrastructure.media.captions import read_cues

    count = sum(bool(re.search(r"\w", r["zh"])) for r in rows)
    audio = sf.info(str(dest / NAMES["audio"]))
    if (
        audio.samplerate != 24000
        or not audio.frames
        or any(len(read_cues(dest / name)) != count for name in (NAMES["zh"], NAMES["both"]))
    ):
        raise ValueError("本机配音或字幕不完整，已保留远程实例。")
