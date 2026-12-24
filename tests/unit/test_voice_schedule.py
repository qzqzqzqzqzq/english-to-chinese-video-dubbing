"""Offline scheduling, recovery and codec tests. No model, CUDA or API required."""

import unittest
from contextlib import nullcontext, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np

import shengying.workers.video_voice as voice
from shengying.workers.voice_schedule import CoolingError, GpuFeedback, Planner, bounded_codec, seconds


class SchedulingTests(unittest.TestCase):
    def test_limits(self):
        plan = Planner(16)
        self.assertEqual([plan.choose([d] * 32, 0, 4200, 65) for d in (1, 2, 4, 6, 9)], [16, 12, 8, 6, 4])
        self.assertEqual(plan.choose([1] * 16, 0, 4000, 83), 8)
        self.assertLess(plan.choose([1] * 16, 0, 1500, 70), 8)
        self.assertEqual(plan.choose([1] * 7 + [8] * 5, 5, 4000, 65), 2)
        self.assertEqual(plan.choose([2] * 12 + [4] * 6, 0, 4200, 65), 12)
        self.assertLess(seconds("你好。", 1), seconds("请详细说明 GPU 的工作原理。", 4))
        for _ in range(6):
            plan.completed(plan.limit, 2, 20, 6, True)
        self.assertEqual(plan.limit, 6)
        for _ in range(8):
            plan.completed(plan.limit, 2, 20, 6, False)
        self.assertEqual(plan.limit, 16)
        plan.failed(12)
        for _ in range(8):
            plan.completed(6, 1, 6, 2, False)
        self.assertEqual(plan.limit, 6)

    def test_slow_group(self):
        plan = Planner(12)
        for elapsed in (2, 5, 5):
            plan.completed(12, 2, 20, elapsed, False)
        self.assertEqual(plan.limit, 8)

    def test_codec_order(self):
        sizes = [8, 42, 38, 200, 17, 43, 16, 39, 51]
        data = [dict(audio_codes=range(n), index=i) for i, n in enumerate(sizes)]
        feedback = SimpleNamespace(tick=Mock(), temp=73, hot=False, available=lambda: 3200)

        def decode(group):
            padded = max(len(item["audio_codes"]) for item in group) * len(group)
            self.assertTrue(padded <= 160 or len(group) == 1)
            return [item["index"] for item in group], 24000

        self.assertEqual(bounded_codec(decode, feedback)(data), (list(range(len(data))), 24000))

    def test_split_retry_resume_and_progress(self):
        jobs = [("这是一个例子" + str(i), 2.0) for i in range(10)]
        calls = []
        signal = 0.1 * np.sin(np.arange(4800) * 0.12)

        def generate(text, **_):
            texts = text if isinstance(text, list) else [text]
            calls.append(texts)
            if len(texts) > 4:
                raise MemoryError("fake OOM")
            return [signal if t != jobs[3][0] or len(texts) == 1 else signal * 0 for t in texts], 24000

        model = SimpleNamespace(generate_voice_clone=generate)
        torch = SimpleNamespace(inference_mode=nullcontext, cuda=Mock())
        with TemporaryDirectory() as folder, redirect_stdout(StringIO()) as log:
            root = Path(folder)
            voice.save(root, jobs[0][0], signal)
            voice.clip(root, jobs[1][0]).write_bytes(b"broken")
            voice.synthesize(root, jobs, model, None, torch, 12)
            self.assertNotIn(jobs[0][0], sum(calls, []))
            self.assertGreater(len(calls[0]), 4)
            self.assertIn([jobs[3][0]], calls)
            self.assertTrue(all(voice.cached(voice.clip(root, z)) for z, _ in jobs))
            messages = [line.split() for line in log.getvalue().splitlines() if line.startswith("SYNTH ")]
            fractions = [float(row[3]) / float(row[4]) for row in messages]
            self.assertEqual(fractions, sorted(fractions))
            self.assertEqual(fractions[-1], 1.0)
            self.assertEqual(messages[-1][1:3], ["10", "10"])
            calls.clear()
            voice.synthesize(root, jobs, model, None, torch, 12)
            self.assertFalse(calls)

    def test_temperature_and_optional_driver(self):
        cuda = Mock()
        cuda.mem_get_info.return_value = (2**30, 8 * 2**30)
        cuda.memory_reserved.return_value = cuda.memory_allocated.return_value = 0
        with patch("shengying.workers.voice_schedule.ctypes.CDLL", side_effect=OSError):
            feedback = GpuFeedback(cuda)
        self.assertIsNone(feedback.temperature())
        self.assertEqual(feedback.available(), 1024)
        feedback.driver = Mock()
        with patch("shengying.workers.voice_schedule.time.sleep"):
            feedback.temperature = Mock(side_effect=[86, 84, 81])
            feedback.tick(force=True)
            self.assertTrue(feedback.hot)
            self.assertEqual(feedback.temp, 81)
            feedback.temperature = Mock(return_value=87)
            with patch("shengying.workers.voice_schedule.time.monotonic", side_effect=[0, 0, 31]):
                with self.assertRaises(CoolingError):
                    feedback.tick(force=True)
        feedback.close()


if __name__ == "__main__":
    unittest.main()
