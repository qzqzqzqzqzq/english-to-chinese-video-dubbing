"""Public releases and consent-based GitHub actions for the desktop app."""

import json
import os
import re
import shutil
import subprocess as sp
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, build_opener
from uuid import uuid4

from shengying.infrastructure.http import NoRedirect
from shengying.paths import ROOT

VERSION = (ROOT / "VERSION").read_text("ascii").strip()
REPO = "qzqzqzqzqzq/english-to-chinese-video-dubbing"
HOME = "https://github.com/" + REPO
LATEST = "https://api.github.com/repos/" + REPO + "/releases/latest"


class ProjectError(Exception):
    pass


def version_number(tag):
    if not isinstance(tag, str) or not re.fullmatch(r"v?\d{1,8}\.\d{1,8}\.\d{1,8}", tag, re.ASCII):
        raise ProjectError("发布版本号格式无效，请查看 GitHub 发布页。")
    return tuple(map(int, tag.removeprefix("v").split(".")))


@dataclass(frozen=True)
class Release:
    tag: str
    notes: str

    @property
    def newer(self):
        return version_number(self.tag) > version_number(VERSION)

    @property
    def page(self):
        return HOME + "/releases/tag/" + self.tag


def latest():
    # Fixed public endpoint. No model credentials or GitHub login are needed.
    req = Request(
        LATEST, headers={"Accept": "application/vnd.github+json", "User-Agent": "ShengYing/" + VERSION}
    )
    try:
        with build_opener(NoRedirect()).open(req, timeout=10) as response:
            obj = json.loads(response.read(1024 * 1024))
    except HTTPError as error:
        error.close()
        if error.code == 404:
            return None
        raise ProjectError(f"GitHub 暂时无法检查更新（HTTP {error.code}）。") from None
    except (OSError, ValueError, HTTPException):
        raise ProjectError("无法连接 GitHub，请稍后再试。") from None
    if not isinstance(obj, dict):
        raise ProjectError("GitHub 返回的版本信息无效。")
    if obj.get("draft") or obj.get("prerelease"):
        return None
    version_number(obj.get("tag_name"))
    return Release(obj["tag_name"], str(obj.get("body") or "").strip()[:4000])


def executable(name):
    # A downloaded project folder must not shadow tools installed on PATH.
    if os.name == "nt":
        name += ".exe"
    for entry in os.get_exec_path():
        if Path(entry).is_absolute():
            tool = shutil.which(str(Path(entry) / name))
            if tool:
                return tool
    return None


def _command(tool, args, folder, timeout):
    env = dict(
        os.environ,
        GIT_TERMINAL_PROMPT="0",
        GH_PROMPT_DISABLED="1",
        GH_NO_UPDATE_NOTIFIER="1",
        GCM_INTERACTIVE="never",
    )
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR"):
        env.pop(key, None)
    return sp.run(
        [tool, *args],
        cwd=folder,
        env=env,
        stdin=sp.DEVNULL,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=getattr(sp, "CREATE_NO_WINDOW", 0),
    )


def _git(root, *args, timeout=12):
    tool = executable("git")
    if not tool:
        raise ProjectError("未找到 Git，请前往发布页下载。")
    try:
        result = _command(tool, ["-c", "core.quotePath=false", *args], root, timeout)
    except (OSError, sp.TimeoutExpired):
        raise ProjectError("Git 操作超时或未能启动，请检查网络和安装目录。") from None
    if result.returncode:
        raise ProjectError("Git 未能安全完成更新，请检查本地分支或前往发布页。")
    return result.stdout.strip()


def check_install(root):
    if not (root / ".git").exists():
        raise ProjectError("该目录没有 Git 版本信息，请从发布页下载新版。")
    origin = _git(root, "config", "--get", "remote.origin.url").removesuffix("/").removesuffix(".git")
    if origin not in (HOME, "git@github.com:" + REPO, "ssh://git@github.com/" + REPO):
        raise ProjectError("当前目录来自其他仓库，请手动更新。")
    if _git(root, "branch", "--show-current") != "main":
        raise ProjectError("当前不在 main 分支，请手动更新。")
    if _git(root, "status", "--porcelain", "--untracked-files=no"):
        raise ProjectError("工作区有未提交的修改。请先保存这些修改，再更新。")
    return _git(root, "rev-parse", "HEAD")


def install_release(release, root=ROOT):
    """Only called after confirmation. Never reset, clean, stash or switch branches."""
    if not release.newer:
        raise ProjectError("该版本无需安装。")
    head = check_install(root)
    ref = "refs/shengying/update-" + uuid4().hex
    # Use an isolated ref, not FETCH_HEAD shared with other Git clients.
    try:
        _git(
            root,
            "fetch",
            "--no-tags",
            "--no-write-fetch-head",
            "--no-recurse-submodules",
            HOME + ".git",
            "refs/tags/" + release.tag + ":" + ref,
            timeout=120,
        )
        commit = _git(root, "rev-parse", "--verify", ref + "^{commit}")
        if _git(root, "show", commit + ":VERSION") != release.tag.removeprefix("v"):
            raise ProjectError("发布标签与程序版本不一致，已停止更新。")
        if _git(root, "merge-base", head, commit) != head:
            raise ProjectError("本地有独立提交，已保留当前版本。请手动更新。")
        files = _git(root, "diff", "--name-only", "--no-renames", "-z", head, commit).split("\0")
        if any(f in ("requirements.txt", "requirements-voice.txt") for f in files):
            raise ProjectError("新版需要更新依赖，请按发布说明手动安装。")
        if any(f.split("/")[0].lower() in (".dub", "projects", "exports") for f in files):
            raise ProjectError("更新涉及本地数据目录，已停止。")
        additions = _git(root, "diff", "--name-only", "--no-renames", "--diff-filter=A", "-z", head, commit)
        if any(f and os.path.lexists(root / f) for f in additions.split("\0")):
            raise ProjectError("新版文件与本地文件重名，请手动更新。")
        if check_install(root) != head:
            raise ProjectError("下载期间目录发生变化，请重新检查。")
        _git(root, "merge", "--ff-only", "--no-overwrite-ignore", "--no-edit", commit, timeout=45)
    finally:
        try:
            _git(root, "update-ref", "-d", ref)
        except ProjectError:
            pass


def _gh(*args):
    tool = executable("gh")
    if not tool:
        return None
    try:
        return _command(tool, ["api", "--hostname", "github.com", *args], ROOT, 10)
    except (OSError, sp.TimeoutExpired):
        return None


def _login():
    result = _gh("user", "--jq", ".login")
    if result and not result.returncode:
        name = result.stdout.strip()
        if re.fullmatch(r"[\w-]{1,100}", name, re.ASCII):
            return name
    return ""


def star_status():
    """Read-only. An unknown state falls back to the project page."""
    name = _login()
    if name:
        result = _gh("--include", "--silent", "user/starred/" + REPO)
        if result:
            if not result.returncode:
                return name, True
            if re.search(r"^HTTP/\S+ 404\b", result.stdout, re.M):
                return name, False
    return "", None


def star_after_click(account):
    # Only the explicit Star button may call this function.
    if not account or _login() != account:
        return False
    result = _gh("--method", "PUT", "--silent", "user/starred/" + REPO)
    return result is not None and result.returncode == 0
