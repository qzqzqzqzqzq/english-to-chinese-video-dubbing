import asyncio
import hashlib
import time
from functools import lru_cache

import numpy as np
import soundfile as sf

from shengying.infrastructure.media.ffmpeg import cmd
from shengying.paths import DATA

S = 24000


@lru_cache(None)
def voice():
    import sherpa_onnx as s

    d = (DATA / "kokoro-int8-multi-lang-v1_0").as_posix() + "/"
    k = s.OfflineTtsKokoroModelConfig(
        model=d + "model.int8.onnx",
        voices=d + "voices.bin",
        tokens=d + "tokens.txt",
        lexicon=d + "lexicon-zh.txt," + d + "lexicon-us-en.txt",
        data_dir=d + "espeak-ng-data",
        dict_dir=d + "dict",
    )
    return s.OfflineTts(
        s.OfflineTtsConfig(
            model=s.OfflineTtsModelConfig(kokoro=k, num_threads=4), rule_fsts=d + "number-zh.fst"
        )
    )


def synth(z, folder, online):
    key = hashlib.sha256((str(online) + z).encode()).hexdigest()[:20]
    p = folder / (key + ".wav")
    if not p.exists():
        if online:
            import edge_tts

            mp = folder / (key + ".mp3")
            for i in range(4):
                try:
                    asyncio.run(edge_tts.Communicate(z, "zh-CN-YunxiNeural", rate="+6%").save(str(mp)))
                    v = np.frombuffer(cmd("-i", mp, "-ar", S, "-ac", 1, "-f", "f32le", "-"), "<f4")
                    if len(v) > 100:
                        break
                except Exception:
                    if i == 3:
                        raise
                    time.sleep(2**i)
        else:
            v = np.array(voice().generate(z, sid=50, speed=1.04).samples)
        hit = np.flatnonzero(abs(v) > 0.004)
        if not len(hit):
            raise ValueError("合成无声，请校对 " + z)
        tmp = folder / "voice.tmp.wav"
        sf.write(tmp, v[max(0, hit[0] - 600) : hit[-1] + 1000], S)
        tmp.replace(p)
    return sf.read(p, dtype="float32")[0]
