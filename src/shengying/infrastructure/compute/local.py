"""Local accelerator process. The Qt environment never imports torch."""

import os

from shengying.infrastructure.process import run
from shengying.paths import VOICE_PYTHON, WORKERS
from shengying.workers.video_voice import cached, clip


def synthesize(voice, lines, progress):
    device = "GPU"
    state = (0, len(lines), 0.0)
    batch = 0

    def phase(line):
        nonlocal device, state, batch
        if line.startswith("DEVICE "):
            device = line[7:].replace("NVIDIA GeForce ", "").replace(" Laptop GPU", "")
        elif line.startswith("SYNTH "):
            _, i, n, work, budget = line.split()
            state = (int(i), int(n), float(work) / float(budget) if float(budget) > 0 else 1.0)
        elif line.startswith("BATCH "):
            batch = int(line.split()[1])
        elif not line.startswith(("COOLING ", "COOLED ")):
            return
        i, n, fraction = state
        detail = f"{i} / {n} 句   ·   {device}"
        if line.startswith("COOLING "):
            detail = f"{i} / {n} 句   ·   显卡 {line.split()[1]}°C，降温后自动继续"
        elif batch and i < n:
            detail += f"   ·   {batch} 句并行" if batch > 1 else "   ·   单句"
        progress("voice", i, n, detail, fraction)

    if any(not cached(clip(voice, z)) for z in lines):
        for attempt in range(3):
            try:
                run([VOICE_PYTHON, "-X", "utf8", "-u", WORKERS / "video_voice.py", voice], phase)
                break
            except RuntimeError as exc:
                if "CoolingError" in str(exc) or attempt == 2 or os.getenv("SHENGYING_UNATTENDED") != "1":
                    raise
                progress("voice", detail="恢复合成引擎")
                os.environ["SHENGYING_BATCH_SIZE"] = str([6, 2][attempt])
                os.environ["SHENGYING_VOICE_ENGINE"] = "stock"
