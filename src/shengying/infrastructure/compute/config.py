"""Local compute profile and optional per-run FunHPC release, never sent to SSH."""

import json
import os
import re
import shlex
import time
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.request import Request, build_opener

from shengying.infrastructure.http import NoRedirect
from shengying.infrastructure.security import CredentialError, protect

PROFILE = Path(os.environ["LOCALAPPDATA"]) / "ShengYing" / "compute.dpapi"


class RemoteError(Exception):
    pass


def address(command):
    """Parse the provider's OpenSSH line as data. Never execute a pasted command."""
    try:
        parts = shlex.split(command)
        if parts and parts[0].lower() in ("ssh", "ssh.exe"):
            parts.pop(0)
        port = None
        target = None
        while parts:
            word = parts.pop(0)
            if word.startswith("-p") and port is None:
                port = int(word[2:] or parts.pop(0))
            elif target is None and not word.startswith("-"):
                target = word
            else:
                raise ValueError
        user, host = (target or "").split("@")
        if ":" in host and not host.startswith("[") and port is None:
            host, value = host.split(":")
            port = int(value)
        if port is None:
            port = 22
        if not (
            re.fullmatch(r"[a-zA-Z0-9_][\w.-]{0,62}", user)
            and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*|\[[0-9a-fA-F:]+\]", host)
            and 1 <= port <= 65535
        ):
            raise ValueError
        return host.strip("[]").lower(), port, user
    except (ValueError, IndexError):
        raise RemoteError("请粘贴 SSH 连接命令，例如 ssh -p 2222 root@host") from None


def secure_write(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix("." + uuid.uuid4().hex + ".tmp")
    try:
        tmp.write_bytes(protect(json.dumps(obj).encode()))
    except CredentialError as exc:
        raise RemoteError(str(exc)) from exc
    tmp.replace(path)


def secure_read(path):
    try:
        return json.loads(protect(path.read_bytes(), True))
    except Exception:
        raise RemoteError("无法读取算力配置，请在设置中重新连接。") from None


@dataclass(frozen=True)
class Compute:
    mode: str = "local"
    command: str = ""
    secret: str = field(default="", repr=False)
    key: str = ""
    fingerprint: str = ""
    gpu: str = ""
    memory: int = 0

    @property
    def label(self):
        return {"local": "本机", "funhpc": "趣算云", "ssh": "远程主机"}[self.mode]

    def validate(self, trusted=True):
        if self.mode not in ("local", "funhpc", "ssh"):
            raise RemoteError("请重新选择算力")
        if self.mode != "local":
            address(self.command)
            if not self.secret and not self.key:
                raise RemoteError("请填写 SSH 密码或选择私钥")
            if self.key and not Path(self.key).is_file():
                raise RemoteError("找不到 SSH 私钥文件")
            if trusted and not self.fingerprint:
                raise RemoteError("请先测试连接并确认主机指纹")
        return self

    def save(self):
        self.validate()
        secure_write(PROFILE, asdict(self))


def load():
    if not PROFILE.exists():
        return Compute()
    try:
        return Compute(**secure_read(PROFILE)).validate()
    except (TypeError, KeyError):
        raise RemoteError("无法读取算力设置，请重新连接。") from None


class FunHPC:
    """Use only the fixed provider API, with explicit per-run consent."""

    def __init__(self, profile, auth):
        self.profile = profile
        self.name = auth["name"].strip()
        self.token = auth.get("token", "").strip()
        if profile.mode != "funhpc" or not re.fullmatch(r"[\w.-]{3,128}", self.name):
            raise RemoteError("请填写趣算云控制台里的实例名称（UUID）")
        if not self.token:
            login = self.call("user/passwordLogin", phone=auth["phone"], **{"pass": auth["password"]})
            self.token = login.get("token", "")
        if not self.token or not re.fullmatch("[ -~]+", self.token):
            raise RemoteError("趣算云登录失败，请检查账户信息")

    def call(self, route, **payload):
        headers = {"Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = self.token
        try:
            req = Request("https://funhpc.com/api/" + route, json.dumps(payload).encode(), headers)
            with build_opener(NoRedirect()).open(req, timeout=18) as response:
                data = json.loads(response.read(4 * 1024 * 1024))
            success = (0, 200) if route == "pvc/user" else (200,)
            if (
                isinstance(data, dict)
                and type(data.get("code")) is int
                and data.get("code") in success
                and "data" in data
            ):
                return data["data"]
        except (OSError, ValueError):
            pass
        raise RemoteError("趣算云请求未确认，请在控制台检查实例状态。")

    def identify(self):
        # Never select the first machine or identify one by forwarded port alone.
        info = self.call("instance/info", name=self.name)
        host, port, user = address(self.profile.command)
        if (
            not isinstance(info, dict)
            or info.get("uuid") != self.name
            or info.get("state") != 1
            or str(info.get("port")) != str(port)
        ):
            raise RemoteError("实例名称、运行状态或 SSH 端口不匹配")
        matches = (
            not self.profile.key and self.profile.secret and info.get("ssh_password") == self.profile.secret
        )
        if not matches:
            rows = self.call("instance/userList")
            for item in rows if isinstance(rows, list) else []:
                if item.get("uuid") == self.name and item.get("ssh"):
                    matches = address(item["ssh"]) == (host, port, user)
        if not matches:
            raise RemoteError("无法确认该实例对应当前 SSH 主机，已取消自动关机")
        return (self.name, port, info.get("create_time"), info.get("id"))

    def release(self, identity, idle, report):
        if not idle() or self.identify() != identity:
            raise RemoteError("远程任务或实例已变化，已跳过关机")
        name = "sy-" + uuid.uuid4().hex[:12]
        report("保存趣算云实例数据")
        self.call("pvc/save", name=self.name, data_name=name)
        for _ in range(120):
            rows = self.call("pvc/user")["list"]
            if any(
                row.get("name") == name and row.get("deploy_name") == self.name and row.get("exec_tag") == 3
                for row in rows
            ):
                break
            time.sleep(5)
        else:
            raise RemoteError("实例数据保存尚未确认，已保留运行")
        if not idle() or self.identify() != identity:
            raise RemoteError("实例状态已改变，已保留运行")
        report("正在释放趣算云实例")
        self.call("instance/delete", name=self.name)
        return "趣算云已接受释放请求"
