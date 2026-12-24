"""Local Qwen3-TTS speaker-only synthesis, with resumable per-line WAVs."""

import gc
import hashlib
import json
import os
import sys
import time
from pathlib import Path

if __package__:
    from .voice_schedule import CoolingError, GpuFeedback, Planner, bounded_codec, seconds
else:
    from voice_schedule import CoolingError, GpuFeedback, Planner, bounded_codec, seconds

RATE = 24000


def clip(folder, z):
    return folder / (hashlib.sha256(z.encode()).hexdigest()[:24] + ".wav")


def valid(x):
    import numpy as np

    return (
        x.ndim == 1
        and len(x) >= RATE // 12
        and np.isfinite(x).all()
        and np.count_nonzero(np.abs(x) > 0.005) >= 96
        and np.std(x) > 0.0008
    )


def cached(path):
    if not path.is_file():
        return False
    import soundfile as sf

    try:
        x, rate = sf.read(path, dtype="float32")
        return rate == RATE and valid(x)
    except (OSError, RuntimeError, ValueError):
        return False


def clean_audio(x, rate):
    import numpy as np

    if rate != RATE:
        raise ValueError("语音模型输出采样率异常")
    x = np.asarray(x, dtype="float32").reshape(-1).copy()
    if not valid(x):
        raise ValueError("语音过短或无声")
    j = np.flatnonzero(abs(x) > 0.005)
    x = x[max(0, j[0] - 600) : j[-1] + 900]
    active = np.flatnonzero(abs(x) > 0.012)
    for k in np.flatnonzero(np.diff(active) > 7200)[::-1]:
        l = active[k] + 2160
        h = active[k + 1] - 2160
        x[l - 120 : l] *= np.linspace(1, 0, 120)
        x[h : h + 120] *= np.linspace(0, 1, 120)
        x = np.r_[x[:l], x[h:]]
    if not valid(x):
        raise ValueError("去除静音后语音过短或无声")
    return x


def save(folder, text, x):
    import soundfile as sf

    target = clip(folder, text)
    tmp = target.with_suffix(f".{os.getpid()}.tmp.wav")
    sf.write(tmp, x, RATE)
    tmp.replace(target)


def synthesize(folder, jobs, model, prompt, torch, batch_size, feedback=None, decoder=None):
    total = len(jobs)
    pending = [(i, z, d) for i, (z, d) in enumerate(jobs, 1) if not cached(clip(folder, z))]
    done = total - len(pending)
    pending.sort(key=lambda job: seconds(job[1], job[2]))
    lengths = [seconds(z, d) for _, z, d in pending]
    plan = Planner(batch_size)
    # Assign an immutable share of projected batch work to each sentence.
    # Changing batch size midway can never undo reported progress.
    weights = []
    while len(weights) < len(pending):
        n = plan.choose(lengths, len(weights), None, None)
        cost = 0.4 + lengths[len(weights) + n - 1]
        weights.extend([cost / n] * n)

    def release():
        if decoder:
            decoder.clear()
        gc.collect()
        torch.cuda.empty_cache()

    def generate(group, attempt=0):
        if feedback:
            feedback.tick()
        texts = [z for _, z, _ in group]
        if attempt >= 2:
            texts = [
                z.rstrip("，、；,; ") + "。" if not z.endswith(("。", "？", "！", ".", "?", "!")) else z
                for z in texts
            ]
        limit = max(55, round(max(max(len(z) * 6, d * 24) for _, z, d in group) + 25))
        with torch.inference_mode():
            wavs, rate = model.generate_voice_clone(
                text=texts if len(texts) > 1 else texts[0],
                language="Chinese",
                voice_clone_prompt=prompt,
                max_new_tokens=limit,
                temperature=0.65 if attempt < 2 else 0.75,
                top_k=32,
                repetition_penalty=1.08,
            )
        if len(wavs) != len(group):
            raise ValueError("语音数量与任务不匹配")
        return wavs, rate

    def single(job, attempts=3):
        i, z, _ = job
        for n in range(attempts):
            try:
                wavs, rate = generate([job], n)
                x = clean_audio(wavs[0], rate)
            except CoolingError:
                raise
            except Exception as exc:
                print(f"单句合成异常 第{i}条 第{n + 1}次 {type(exc).__name__}", flush=True)
                if n == attempts - 1:
                    raise RuntimeError(f"第{i}条多次合成失败，已保留其他句子的缓存。{z[:48]}") from exc
            else:
                save(folder, z, x)
                return len(x) / RATE
            if decoder:
                decoder.mode = "stock"
            release()

    start = time.monotonic()
    todo = len(pending)
    k = 0
    work = 0
    budget = sum(weights)
    print("SYNTH", done, total, work, budget, flush=True)
    while k < todo:
        if feedback:
            feedback.hot = False
            feedback.tick(force=True)
        available = feedback.available() if feedback else None
        temperature = feedback.temp if feedback else None
        size = plan.choose(lengths, k, available, temperature)
        group = pending[k : k + size]
        print(
            "BATCH",
            size,
            "预计最长",
            round(lengths[k + size - 1], 2),
            "秒",
            "可用显存 MiB",
            int(available or 0),
            "温度",
            temperature,
            flush=True,
        )
        batch_start = time.monotonic()
        audio_seconds = 0.0
        wavs = None
        if size > 1:
            try:
                wavs, rate = generate(group)
            except CoolingError:
                raise
            except Exception as exc:
                plan.failed(size)
                print("批量合成异常，分批重试", type(exc).__name__, size, "->", plan.limit, flush=True)
            if wavs is None:
                release()
                continue
        for j, job in enumerate(group):
            x = None
            if wavs is not None:
                try:
                    x = clean_audio(wavs[j], rate)
                except (TypeError, ValueError, IndexError):
                    print("无效语音，单独重试", job[0], flush=True)
            if x is None:
                audio_seconds += single(job)
            else:
                save(folder, job[1], x)
                audio_seconds += len(x) / RATE
            done += 1
            work += weights[k + j]
        k += size
        elapsed = time.monotonic() - batch_start
        if feedback:
            feedback.tick(force=True)
        plan.completed(size, lengths[k - 1], audio_seconds, elapsed, feedback and feedback.hot)
        print("SYNTH", done, total, work, budget, flush=True)
        print(
            f"批次已保存 {done}/{total}  本批 {elapsed:.2f} 秒  语音 {audio_seconds:.2f} 秒"
            f"  本次耗时 {time.monotonic() - start:.1f} 秒",
            flush=True,
        )


def accelerate(model, feedback, engine):
    try:
        if __package__:
            from .voice_decode import install
        else:
            from voice_decode import install
        decoder = install(model, engine if engine in ("graph", "direct") else "stock", feedback.tick)
    except (ImportError, AttributeError, ValueError, TypeError) as exc:
        print("DECODE 使用原生推理", type(exc).__name__, flush=True)
        return None
    codec = model.model.speech_tokenizer
    if decoder.mode != "stock" and codec.get_model_type() == "qwen3_tts_tokenizer_12hz":
        codec.decode = bounded_codec(codec.decode, feedback)
    return decoder


def main():
    folder = Path(sys.argv[1])
    jobs = json.loads((folder / "job.json").read_text("utf-8-sig"))
    if all(cached(clip(folder, z)) for z, _ in jobs):
        return
    os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    import soundfile as sf
    import torch
    from qwen_tts import Qwen3TTSModel

    if not torch.cuda.is_available():
        raise RuntimeError("找不到可用的 NVIDIA 显卡")
    torch.manual_seed(911)
    torch.set_num_threads(4)
    model = Qwen3TTSModel.from_pretrained(
        os.environ.get("SHENGYING_MODEL") or str(Path(__file__).resolve().parents[3] / ".dub/lab/model"),
        device_map="cuda:0",
        dtype=torch.bfloat16,
        attn_implementation="sdpa",
    )
    ref, sr = sf.read(folder / "reference.wav", dtype="float32")
    prompt = model.create_voice_clone_prompt(ref_audio=(ref, sr), x_vector_only_mode=True)
    size = max(1, min(16, int(os.environ.get("SHENGYING_BATCH_SIZE", "16"))))
    print("DEVICE", torch.cuda.get_device_name(0), flush=True)
    feedback = GpuFeedback(torch.cuda)
    engine = os.environ.get("SHENGYING_VOICE_ENGINE", "graph").lower()
    try:
        decoder = accelerate(model, feedback, engine)
        synthesize(folder, jobs, model, prompt, torch, size, feedback, decoder)
    finally:
        feedback.close()


if __name__ == "__main__":
    main()
