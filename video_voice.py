"""Local Qwen3-TTS speaker-only synthesis, with resumable per-line WAVs."""
import gc
import hashlib
import json
import os
from pathlib import Path
import sys
import time

RATE = 24000


def clip(folder, z):
    return folder / (hashlib.sha256(z.encode()).hexdigest()[:24] + '.wav')


def valid(x):
    import numpy as np
    return (x.ndim == 1 and len(x) >= RATE // 12 and np.isfinite(x).all()
            and np.count_nonzero(np.abs(x) > .005) >= 96 and np.std(x) > .0008)


def cached(path):
    if not path.is_file():
        return False
    import soundfile as sf
    try:
        x, rate = sf.read(path, dtype='float32')
        return rate == RATE and valid(x)
    except (OSError, RuntimeError, ValueError):
        return False


def clean_audio(x, rate):
    import numpy as np
    if rate != RATE:
        raise ValueError('语音模型输出采样率异常')
    x = np.asarray(x, dtype='float32').reshape(-1).copy()
    if not valid(x):
        raise ValueError('语音过短或无声')
    j = np.flatnonzero(abs(x) > .005)
    x = x[max(0, j[0]-600):j[-1]+900]
    active = np.flatnonzero(abs(x) > .012)
    for k in np.flatnonzero(np.diff(active) > 7200)[::-1]:
        l = active[k] + 2160
        h = active[k+1] - 2160
        x[l-120:l] *= np.linspace(1, 0, 120)
        x[h:h+120] *= np.linspace(0, 1, 120)
        x = np.r_[x[:l], x[h:]]
    if not valid(x):
        raise ValueError('去除静音后语音过短或无声')
    return x


def save(folder, text, x):
    import soundfile as sf
    target = clip(folder, text)
    tmp = target.with_suffix(f'.{os.getpid()}.tmp.wav')
    sf.write(tmp, x, RATE)
    tmp.replace(target)


def synthesize(folder, jobs, model, prompt, torch, batch_size):
    total = len(jobs)
    pending = [(i, z, d) for i, (z, d) in enumerate(jobs, 1)
               if not cached(clip(folder, z))]
    done = total - len(pending)
    # The decoder pads each batch to its longest line.
    pending.sort(key=lambda j: len(j[1]) + min(9, j[2]) * 1.5)

    # Short lines are deliberately processed first. Estimate work from the
    # longest line of each padded batch, excluding audio already on disk.
    def weight(group):
        return 5 + max(len(z) + min(9, d)*1.5 for _,z,d in group)

    def remaining(offset):
        return sum(weight(pending[j:j+batch_size]) for j in range(offset,len(pending),batch_size))

    def generate(group, attempt=0):
        texts = [z for _, z, _ in group]
        if attempt >= 2:
            texts = [z.rstrip('，、；,; ') + '。' if not z.endswith(('。','？','！','.','?','!')) else z
                     for z in texts]
        limit = max(55, round(max(max(len(z)*6, d*24) for _,z,d in group) + 25))
        with torch.inference_mode():
            wavs, rate = model.generate_voice_clone(
                text=texts if len(texts)>1 else texts[0],
                language='Chinese', voice_clone_prompt=prompt,
                max_new_tokens=limit, temperature=.65 if attempt<2 else .75,
                top_k=32, repetition_penalty=1.08)
        if len(wavs) != len(group):
            raise ValueError('语音数量与任务不匹配')
        return wavs, rate

    def single(job, attempts=3):
        i, z, _ = job
        for n in range(attempts):
            try:
                wavs, rate = generate([job], n)
                x = clean_audio(wavs[0], rate)
            except Exception as exc:
                print(f'单句合成异常 第{i}条 第{n+1}次 {type(exc).__name__}', flush=True)
                if n == attempts-1:
                    raise RuntimeError(f'第{i}条多次合成失败，已保留其他句子的缓存。{z[:48]}') from exc
            else:
                save(folder, z, x)
                return
            gc.collect()
            torch.cuda.empty_cache()

    start = time.monotonic()
    todo = len(pending)
    k = 0
    work = 0
    budget = remaining(0)
    print('SYNTH',done,total,work,budget,flush=True)
    while k < todo:
        group = pending[k:k+batch_size]
        k += len(group)
        wavs = None
        if len(group) > 1:
            try:
                wavs, rate = generate(group)
            except Exception as exc:
                print('批量合成异常，改为逐句重试', type(exc).__name__, flush=True)
                batch_size = max(1, batch_size//2)
                budget = work + weight(group) + remaining(k)
            if wavs is None:
                gc.collect()
                torch.cuda.empty_cache()
        for j, job in enumerate(group):
            x = None
            if wavs is not None:
                try:
                    x = clean_audio(wavs[j], rate)
                except (TypeError, ValueError, IndexError):
                    print('无效语音，单独重试', job[0], flush=True)
            if x is None:
                single(job)
            else:
                save(folder, job[1], x)
            done += 1
        work += weight(group)
        print('SYNTH',done,total,work,budget,flush=True)
        print(f'C 批次已保存 {done}/{total}  本次耗时 {time.monotonic()-start:.1f} 秒', flush=True)


def main():
    folder = Path(sys.argv[1])
    jobs = json.loads((folder/'任务.json').read_text('utf-8-sig'))
    if all(cached(clip(folder,z)) for z,_ in jobs):
        return
    os.environ.update(HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    import torch
    import soundfile as sf
    from qwen_tts import Qwen3TTSModel
    if not torch.cuda.is_available():
        raise RuntimeError('找不到可用的 NVIDIA 显卡')
    torch.manual_seed(911)
    torch.set_num_threads(4)
    model = Qwen3TTSModel.from_pretrained(
        str(Path(__file__).resolve().parent/'.dub/lab/model'),
        device_map='cuda:0', dtype=torch.bfloat16, attn_implementation='sdpa')
    ref, sr = sf.read(folder/'参考音色.wav', dtype='float32')
    prompt = model.create_voice_clone_prompt(ref_audio=(ref, sr), x_vector_only_mode=True)
    size = max(1, min(32, int(os.environ.get('SHENGYING_BATCH_SIZE', '6'))))
    print('DEVICE',torch.cuda.get_device_name(0),flush=True)
    synthesize(folder, jobs, model, prompt, torch, size)


if __name__ == '__main__':
    main()
