"""Duration-aware batching and lightweight GPU feedback for local synthesis."""

import ctypes
import os
import re
import time
from pathlib import Path


def seconds(text, source_duration):
    # Estimate spoken time, before adapting playback to the original time slot.
    # Latin initialisms and punctuation also take time to pronounce or pause.
    spoken = len(re.findall(r"[\u3400-\u9fff\d]", text))
    pauses = len(re.findall(r"[，。！？、：；…,.?!]", text))
    latin = sum(
        len(w) if w.isupper() else min(len(w), 1 + len(w) / 3) for w in re.findall("[a-zA-Z]+", text)
    )
    return max(0.4, 0.17 * spoken + 0.18 * pauses + 0.24 * latin + 0.095 * min(9, source_duration))


def _bucket(limit):
    return next(b for b in (16, 12, 8, 6, 4, 2, 1) if b <= max(1, limit))


def batch_limit(duration, maximum, available=None):
    # Keep fewer simultaneous waveform decodes for long sentences.
    limit = (
        16
        if duration <= 1.8
        else 12
        if duration <= 3.1
        else 8
        if duration <= 4.8
        else 6
        if duration <= 6.5
        else 4
    )
    if available is not None:
        # MiB. Reserve space for display, the graph pools and codec workspaces.
        limit = min(limit, (available - 820) / (55 + 48 * duration))
    return _bucket(min(limit, maximum))


class Planner:
    def __init__(self, maximum):
        self.maximum = maximum
        self.limit = maximum
        self.window = {}
        self.recover = 0

    def choose(self, lengths, offset, available, temperature):
        maximum = self.limit
        if temperature is not None:
            if temperature >= 84:
                maximum = min(maximum, 4)
            elif temperature >= 82:
                maximum = min(maximum, 8)
        size = min(len(lengths) - offset, maximum)
        while size > 1:
            longest = lengths[offset + size - 1]
            shortest = lengths[offset]
            allowed = batch_limit(longest, maximum, available)
            if size <= allowed and longest <= max(shortest * 1.6, shortest + 0.8):
                break
            # A shorter candidate may allow a larger batch than the last
            # sentence of the rejected group (e.g. 12 short + 4 long).
            size = _bucket(size - 1)
        return size

    def failed(self, size):
        # Retry the same pending lines in smaller batches. Keep the lower ceiling.
        self.maximum = min(self.maximum, _bucket(size // 2))
        self.limit = min(self.limit, self.maximum)
        self.recover = 0

    def completed(self, size, longest, audio_seconds, elapsed, hot):
        # Compare like-sized groups. A single anomalously slow sentence or
        # the first graph capture is not enough to trigger a downshift.
        key = (size, round(longest))
        rate = audio_seconds / max(0.01, elapsed)
        previous, slow = self.window.get(key, (rate, 0))
        slow = slow + 1 if rate < previous * 0.72 else 0
        self.window[key] = (0.8 * previous + 0.2 * rate, slow)
        if hot or slow >= 2:
            # A warm laptop benefits from shorter bursts, but cutting all the
            # way to serial inference only prolongs sustained GPU work.
            reduced = max(6, _bucket(size - 1)) if hot else _bucket(size - 1)
            self.limit = min(self.limit, reduced)
            self.recover = 0
            self.window.pop(key, None)
        elif self.limit < self.maximum:
            self.recover += 1
            if self.recover >= 4:
                self.limit = _bucket(min(self.maximum, max(2, 2 * self.limit)))
                self.recover = 0


class CoolingError(RuntimeError):
    pass


def bounded_codec(decode, feedback):
    """Cap padded waveform memory while retaining parallel token generation."""

    def decode_batch(encoded):
        if (
            not isinstance(encoded, list)
            or not encoded
            or not all(isinstance(row, dict) and "audio_codes" in row for row in encoded)
        ):
            return decode(encoded)
        # Keep complete sentences. Only split the batch dimension, never audio.
        feedback.tick(force=True)
        frames = [len(row["audio_codes"]) for row in encoded]
        # 12.5 frames/s for this codec. Limit each call to around 12 s of
        # padded waveform on 8 GB laptops, less under memory pressure.
        cap = 96 if feedback.hot or (feedback.temp or 0) >= 78 else 160
        limit = max(48, min(cap, int((feedback.available() - 650) / 12)))
        if max(frames) * len(frames) <= limit:
            return decode(encoded)
        order = sorted(range(len(frames)), key=frames.__getitem__, reverse=True)
        results = [None] * len(order)
        start = 0
        while start < len(order):
            feedback.tick(force=True)
            if (feedback.temp or 0) >= 80:
                limit = min(limit, 96)
            count = max(1, limit // max(1, frames[order[start]]))
            group = order[start : start + count]
            wavs, rate = decode([encoded[i] for i in group])
            if len(wavs) != len(group):
                raise ValueError("解码语音数量与任务不匹配")
            for i, wav in zip(group, wavs):
                results[i] = wav
            start += len(group)
        return results, rate

    return decode_batch


class _Memory(ctypes.Structure):
    _fields_ = [(name, ctypes.c_ulonglong) for name in ("total", "free", "used")]


class GpuFeedback:
    """Optional driver telemetry. Memory-based scheduling works without NVML."""

    def __init__(self, cuda):
        self.cuda = cuda
        self.driver = None
        self.temp = None
        self.hot = False
        self.next_read = 0.0
        try:
            lib = (
                str(Path(os.environ["SystemRoot"]) / "System32" / "nvml.dll")
                if os.name == "nt"
                else "libnvidia-ml.so.1"
            )
            driver = ctypes.CDLL(lib)
            if driver.nvmlInit_v2() != 0:
                return
            self.driver = driver
            self.device = ctypes.c_void_p()
            uuid = str(cuda.get_device_properties(0).uuid).removeprefix("GPU-")
            if driver.nvmlDeviceGetHandleByUUID(("GPU-" + uuid).encode(), ctypes.byref(self.device)):
                count = ctypes.c_uint()
                if (
                    driver.nvmlDeviceGetCount_v2(ctypes.byref(count))
                    or count.value != 1
                    or driver.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(self.device))
                ):
                    self.close()
        except (OSError, AttributeError, KeyError):
            self.close()

    def close(self):
        if self.driver is not None:
            self.driver.nvmlShutdown()
            self.driver = None

    def available(self):
        free, total = self.cuda.mem_get_info()
        # On Windows, CUDA can include a system-memory budget in its free count.
        memory = _Memory()
        if self.driver and not self.driver.nvmlDeviceGetMemoryInfo(self.device, ctypes.byref(memory)):
            free = min(free, memory.free)
        reusable = self.cuda.memory_reserved() - self.cuda.memory_allocated()
        return min(total, free + 0.85 * reusable) / 2**20

    def temperature(self):
        t = ctypes.c_uint()
        if self.driver is not None and not self.driver.nvmlDeviceGetTemperature(
            self.device, 0, ctypes.byref(t)
        ):
            return t.value
        return None

    def tick(self, force=False):
        if self.driver is None or (not force and time.monotonic() < self.next_read):
            return
        self.next_read = time.monotonic() + 0.1
        self.temp = self.temperature()
        if self.temp is None:
            return
        if 81 <= self.temp < 84:
            time.sleep(0.04 if force else 0.015)
        if self.temp < 84:
            return
        self.hot = True
        self.cuda.synchronize()
        start = time.monotonic()
        announced = False
        while self.temp is not None and self.temp > 82:
            elapsed = time.monotonic() - start
            if elapsed >= 1 and not announced:
                print("COOLING", self.temp, flush=True)
                announced = True
            if elapsed >= 30:
                if self.temp >= 85:
                    raise CoolingError("显卡温度持续偏高，请待显卡降温后继续。已完成的语句已保存。")
                break
            time.sleep(0.25)
            self.temp = self.temperature()
        if announced:
            print("COOLED", self.temp, flush=True)
