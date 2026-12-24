"""Optional local CUDA parity test. Run with the speech worker's Python."""

import importlib.util
import os
import unittest
from pathlib import Path
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("qwen_tts"), "Run with .dub/lab/env/Scripts/python.exe")
class DecoderTests(unittest.TestCase):
    def test_predictor_frames(self):
        os.environ.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
        import torch
        from qwen_tts import Qwen3TTSModel

        from shengying.workers.voice_decode import install
        from shengying.workers.voice_schedule import GpuFeedback

        if not torch.cuda.is_available():
            self.skipTest("CUDA required")
        torch.manual_seed(911)
        torch.set_num_threads(4)
        path = Path(__file__).resolve().parents[2] / ".dub/lab/model"
        model = Qwen3TTSModel.from_pretrained(
            str(path), device_map="cuda:0", dtype=torch.bfloat16, attn_implementation="sdpa"
        )
        feedback = GpuFeedback(torch.cuda)
        self.addCleanup(feedback.close)
        decoder = install(model, "graph", feedback.tick)
        kwargs = dict(
            max_new_tokens=15,
            do_sample=True,
            top_p=1.0,
            top_k=50,
            temperature=0.9,
            output_hidden_states=True,
            return_dict_in_generate=True,
        )
        dim = model.model.talker.config.hidden_size
        with torch.inference_mode():
            outputs = []
            for n in [6, 6, 6, 2, 6, 4]:
                x = torch.randn((n, 2, dim), device="cuda:0", dtype=torch.bfloat16)
                with torch.random.fork_rng(devices=[0]):
                    expected = decoder.original(inputs_embeds=x, **kwargs).sequences
                    next_rng = torch.cuda.get_rng_state()
                actual = decoder(inputs_embeds=x, **kwargs).sequences
                self.assertEqual(decoder.mode, "graph")
                self.assertTrue(torch.equal(next_rng, torch.cuda.get_rng_state()))
                outputs.append((expected, actual))
            self.assertLessEqual(len(decoder.graphs), 2)
            for reference, result in outputs:
                self.assertTrue(torch.equal(reference, result))
            # A failed capture must leave both fallback paths usable.
            decoder.clear()
            with patch(
                "shengying.workers.voice_decode.FrameGraph",
                side_effect=RuntimeError("test capture failure"),
            ):
                decoder(inputs_embeds=x, **kwargs)
            self.assertEqual(decoder.mode, "direct")
            with patch(
                "shengying.workers.voice_decode.decode_codes",
                side_effect=RuntimeError("test dispatch failure"),
            ):
                fallback = decoder(inputs_embeds=x, **kwargs)
            self.assertEqual(decoder.mode, "stock")
            self.assertEqual(fallback.sequences.shape, (4, 15))


if __name__ == "__main__":
    unittest.main()
