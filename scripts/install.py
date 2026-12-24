"""Bootstrap the Windows studio without touching translation settings or user media."""

import argparse
import errno
import hashlib
import os
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".dub"
ASR = DATA / "venv"
VOICE = DATA / "lab" / "env"
QWEN = DATA / "lab" / "model"
KOKORO = "kokoro-int8-multi-lang-v1_0"
CUDA_INDEX = "https://download.pytorch.org/whl/cu128"
WEIGHTS = {
    DATA / "model.bin": "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef",
    QWEN / "model.safetensors": "180b3b10eb1c9f1b4db7806d5475bae3071c0243c299d49926bab1da3b6946f6",
    QWEN
    / "speech_tokenizer/model.safetensors": "836b7b357f5ea43e889936a3709af68dfe3751881acefe4ecf0dbd30ba571258",
}

# The alternative download endpoint can point at a newer revision. Accept
# only bytes from the same pinned snapshot used by qwen_model, including JSON.
QWEN_FILES = {
    "model.safetensors": WEIGHTS[QWEN / "model.safetensors"],
    "config.json": "2e714c787c8edb98b05432685cddb634add2de4d4e645f653d68251ef72ba011",
    "generation_config.json": "f1b90b4513f3b34c62851049e2492d7b4c5940daf1276f89c82b8ef04127f3aa",
    "merges.txt": "599bab54075088774b1733fde865d5bd747cbcc7a547c5bc12610e874e26f5e3",
    "preprocessor_config.json": "efdde1022ea9d76928bf7a9cd53139138f5ba2e466e837f08f6105ab1af1c119",
    "tokenizer_config.json": "dc3c31c3bdaedd5016382bb3cbe07323026775ad51f5a4fb564505992ae4a670",
    "vocab.json": "ca10d7e9fb3ed18575dd1e277a2579c16d108e32f27439684afa0e10b1440910",
    "speech_tokenizer/config.json": "ee65bb901c876664ab8707c487157aa1a6ee57c65969b28fb5ec9dc211e68167",
    "speech_tokenizer/model.safetensors": WEIGHTS[QWEN / "speech_tokenizer/model.safetensors"],
    "speech_tokenizer/configuration.json": "6bc26d64eb5024b4d1dab5a52371958b429256d6c9d59787f1f5294a54e0cebd",
    "speech_tokenizer/preprocessor_config.json": "fcb3805e597e786d4067706e602f6688524640f8d3396790e2e09b5942fcbdfb",
}


def cloud_model(folder):
    """Download the same artifacts without requiring access to the Hub API."""
    from concurrent.futures import ThreadPoolExecutor
    from http.client import HTTPException

    endpoints = (
        "https://www.modelscope.cn/models/Qwen/Qwen3-TTS-12Hz-0.6B-Base/resolve/master/",
        "https://hf-mirror.com/Qwen/Qwen3-TTS-12Hz-0.6B-Base/resolve/5d83992436eae1d760afd27aff78a71d676296fc/",
        "https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-Base/resolve/5d83992436eae1d760afd27aff78a71d676296fc/",
    )

    def fetch(name):
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.is_file():
            with path.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() == QWEN_FILES[name]:
                    return
        tmp = path.with_name(path.name + ".part")
        # Retry transient timeouts locally before switching to a slower route.
        for endpoint in (endpoints[0],) * 2 + endpoints:
            try:
                sha = hashlib.sha256()
                with urllib.request.urlopen(endpoint + name, timeout=30) as src, tmp.open("wb") as dst:
                    while chunk := src.read(1024 * 1024):
                        sha.update(chunk)
                        dst.write(chunk)
                if sha.hexdigest() != QWEN_FILES[name]:
                    raise ValueError("SHA-256 mismatch")
                tmp.replace(path)
                print("Verified", name, flush=True)
                return
            except (OSError, ValueError, HTTPException) as exc:
                if isinstance(exc, OSError) and exc.errno in (
                    errno.EACCES,
                    errno.ENOSPC,
                    errno.EROFS,
                    getattr(errno, "EDQUOT", 122),
                ):
                    raise
                print(name, type(exc).__name__, flush=True)
            finally:
                tmp.unlink(missing_ok=True)
        raise RuntimeError("Unable to download and verify " + name)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(fetch, QWEN_FILES))


def run(python, *args):
    subprocess.run([str(python), "-X", "utf8", *args], cwd=ROOT, check=True)


def environment(folder, requirements, check):
    python = folder / "Scripts/python.exe"
    if not check:
        if not python.exists():
            venv.create(folder, with_pip=True)
        if not (folder / "Scripts/pip.exe").exists():
            run(python, "-m", "ensurepip", "--upgrade")
        pip = ("-m", "pip", "install")
        run(python, *pip, "--upgrade", "pip")
        if folder == VOICE:
            run(python, *pip, "torch==2.11.0+cu128", "torchaudio==2.11.0+cu128", "--index-url", CUDA_INDEX)
        run(python, *pip, "-r", requirements)
    if not python.is_file():
        raise SystemExit(f"Missing Python environment: {folder}")
    return python


def verify(path, digest):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise SystemExit(f"Unexpected SHA-256 for {path}. Check the model before using it.")


def model(python, repo, revision, folder, files, check):
    required = [folder / file for file in files]
    if not check and not all(p.is_file() for p in required):
        run(
            python,
            "-c",
            "from huggingface_hub import snapshot_download; import sys; "
            "snapshot_download(repo_id=sys.argv[1], revision=sys.argv[2], "
            "local_dir=sys.argv[3], allow_patterns=sys.argv[4:])",
            repo,
            revision,
            str(folder),
            *files,
        )
    for path in required:
        if not path.is_file() or not path.stat().st_size:
            raise SystemExit(f"Missing model file: {path}")
        if path in WEIGHTS:
            verify(path, WEIGHTS[path])
    print(f"Verified {repo}")


def audio_model(check):
    target = DATA / KOKORO
    if not check and not target.exists():
        url = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/tts-models/{KOKORO}.tar.bz2"
        with tempfile.TemporaryDirectory(dir=DATA) as tmp:
            archive = Path(tmp) / "kokoro.tar.bz2"
            urllib.request.urlretrieve(url, archive)
            verify(archive, "72c347230107ef8a31098ec4d468a605244beef5f1ed00db97efa13518800653")
            with tarfile.open(archive, "r:bz2") as tar:
                for item in tar:
                    if not (item.isfile() or item.isdir()):
                        raise ValueError("Unexpected archive entry")
                    dest = (Path(tmp) / item.name).resolve()
                    if not dest.is_relative_to((Path(tmp) / KOKORO).resolve()):
                        raise ValueError("Unexpected archive path")
                    tar.extract(item, tmp)
            (Path(tmp) / KOKORO).rename(target)
    for item in (
        "model.int8.onnx",
        "tokens.txt",
        "voices.bin",
        "lexicon-zh.txt",
        "lexicon-us-en.txt",
        "espeak-ng-data",
        "dict",
        "number-zh.fst",
    ):
        if not (target / item).exists():
            raise SystemExit(f"Missing Kokoro file: {item}")
    print("Verified Kokoro layout")


def qwen_model(python, folder, check=False):
    for path, checksum in list(WEIGHTS.items()):
        if path.is_relative_to(QWEN):
            WEIGHTS[folder / path.relative_to(QWEN)] = checksum
    model(
        python,
        "Qwen/Qwen3-TTS-12Hz-0.6B-Base",
        "5d83992436eae1d760afd27aff78a71d676296fc",
        folder,
        list(QWEN_FILES),
        check,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--studio-only", action="store_true", help="Skip GPU packages and Qwen weights")
    parser.add_argument("--kokoro", action="store_true", help="Also install offline audio-only voices")
    parser.add_argument("--check", action="store_true", help="Verify an existing installation offline")
    args = parser.parse_args()
    if os.name != "nt" or sys.version_info[:2] != (3, 11) or sys.maxsize < 2**32:
        raise SystemExit("Run this script with 64-bit Python 3.11 on Windows.")
    python = environment(ASR, "requirements.txt", args.check)
    run(
        python, "-c", "import av, imageio_ffmpeg, soundfile, faster_whisper, PySide6.QtMultimedia, paramiko"
    )
    model(
        python,
        "Systran/faster-whisper-base.en",
        "3d3d5dee26484f91867d81cb899cfcf72b96be6c",
        DATA,
        ["model.bin", "config.json", "tokenizer.json", "vocabulary.txt"],
        args.check,
    )
    if args.kokoro:
        audio_model(args.check)
    if not args.studio_only:
        voice = environment(VOICE, "requirements-voice.txt", args.check)
        run(
            voice,
            "-c",
            "import torch, torchaudio, qwen_tts; "
            "print(torch.cuda.get_device_name(0) if torch.cuda.is_available() "
            "else 'CUDA unavailable. Video synthesis needs an NVIDIA GPU and driver.')",
        )
        qwen_model(python, QWEN, args.check)
    print("Ready. Launch launch.cmd")


if __name__ == "__main__":
    main()
