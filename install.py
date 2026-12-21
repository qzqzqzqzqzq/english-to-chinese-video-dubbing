"""Bootstrap the Windows studio without touching translation settings or user media."""
import argparse
import hashlib
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import venv

ROOT = Path(__file__).resolve().parent
DATA = ROOT / ".dub"
ASR = DATA / "venv"
VOICE = DATA / "lab" / "env"
QWEN = DATA / "lab" / "model"
KOKORO = "kokoro-int8-multi-lang-v1_0"
CUDA_INDEX = "https://download.pytorch.org/whl/cu128"
WEIGHTS = {
    DATA / "model.bin": "2a166925539a16005f14ff328359f9b9adb9dc4fb631bb3b227526862e93e2ef",
    QWEN / "model.safetensors": "180b3b10eb1c9f1b4db7806d5475bae3071c0243c299d49926bab1da3b6946f6",
    QWEN / "speech_tokenizer/model.safetensors": "836b7b357f5ea43e889936a3709af68dfe3751881acefe4ecf0dbd30ba571258",
}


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
            run(python, *pip, "torch==2.11.0+cu128", "torchaudio==2.11.0+cu128",
                "--index-url", CUDA_INDEX)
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
        run(python, "-c",
            "from huggingface_hub import snapshot_download; import sys; "
            "snapshot_download(repo_id=sys.argv[1], revision=sys.argv[2], "
            "local_dir=sys.argv[3], allow_patterns=sys.argv[4:])",
            repo, revision, str(folder), *files)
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
    for item in ("model.int8.onnx", "tokens.txt", "voices.bin", "lexicon-zh.txt",
                 "lexicon-us-en.txt", "espeak-ng-data", "dict", "number-zh.fst"):
        if not (target / item).exists():
            raise SystemExit(f"Missing Kokoro file: {item}")
    print("Verified Kokoro layout")


def qwen_model(python, folder, check=False):
    for path,checksum in list(WEIGHTS.items()):
        if path.is_relative_to(QWEN):
            WEIGHTS[folder/path.relative_to(QWEN)] = checksum
    model(python, "Qwen/Qwen3-TTS-12Hz-0.6B-Base", "5d83992436eae1d760afd27aff78a71d676296fc",
          folder, ["model.safetensors", "config.json", "generation_config.json", "merges.txt",
                   "preprocessor_config.json", "tokenizer_config.json", "vocab.json",
                   "speech_tokenizer/config.json", "speech_tokenizer/model.safetensors",
                   "speech_tokenizer/configuration.json", "speech_tokenizer/preprocessor_config.json"],check)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--studio-only", action="store_true", help="Skip GPU packages and Qwen weights")
    parser.add_argument("--kokoro", action="store_true", help="Also install offline audio-only voices")
    parser.add_argument("--check", action="store_true", help="Verify an existing installation offline")
    args = parser.parse_args()
    if os.name != "nt" or sys.version_info[:2] != (3, 11) or sys.maxsize < 2**32:
        raise SystemExit("Run this script with 64-bit Python 3.11 on Windows.")
    python = environment(ASR, "requirements.txt", args.check)
    run(python, "-c", "import av, imageio_ffmpeg, soundfile, faster_whisper, PySide6.QtMultimedia, paramiko")
    model(python, "Systran/faster-whisper-base.en", "3d3d5dee26484f91867d81cb899cfcf72b96be6c",
          DATA, ["model.bin", "config.json", "tokenizer.json", "vocabulary.txt"], args.check)
    if args.kokoro:
        audio_model(args.check)
    if not args.studio_only:
        voice = environment(VOICE, "requirements-voice.txt", args.check)
        run(voice, "-c", "import torch, torchaudio, qwen_tts; "
            "print(torch.cuda.get_device_name(0) if torch.cuda.is_available() "
            "else 'CUDA unavailable. Video synthesis needs an NVIDIA GPU and driver.')")
        qwen_model(python, QWEN, args.check)
    print("Ready. Launch 视频配音工作台.cmd")


if __name__ == "__main__":
    main()
