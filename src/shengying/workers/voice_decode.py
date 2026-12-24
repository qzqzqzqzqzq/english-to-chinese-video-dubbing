"""Fast, guarded 15-code decode for the bundled Qwen3-TTS predictor.

Only the speech worker imports this module. Keep the variable-length talker,
speaker embedding and audio codec on their original paths.
"""

from collections import OrderedDict
from types import SimpleNamespace

import torch
from transformers import DynamicCache


def decode_codes(predictor, inputs, sampling, top_k, temperature):
    """One unrolled frame. Reuse KV tensors within this frame, never across frames."""
    core = predictor.model
    cache = DynamicCache(config=predictor.config)
    positions = torch.arange(len(predictor.lm_head) + 1, device=inputs.device)
    codes = []
    for i, head in enumerate(predictor.lm_head):
        # A causal two-token prefix, then single-token queries with no padding.
        pos = positions[:2] if not i else positions[i + 1 : i + 2]
        if i:
            inputs = core.codec_embedding[i - 1](codes[-1])
        hidden = core(
            inputs_embeds=predictor.small_to_mtp_projection(inputs),
            position_ids=pos.unsqueeze(0),
            cache_position=pos,
            past_key_values=cache,
            use_cache=True,
            attention_mask={"full_attention": None},
            output_attentions=False,
            output_hidden_states=False,
        ).last_hidden_state
        logits = head(hidden)[:, -1].float()
        if sampling:
            scores = logits / temperature
            if top_k:
                threshold = scores.topk(top_k).values[:, -1:]
                scores = scores.masked_fill(scores < threshold, -torch.inf)
            token = torch.multinomial(scores.softmax(-1), 1)
        else:
            token = logits.argmax(-1, keepdim=True)
        codes.append(token)
    return torch.cat(codes, dim=1)


class FrameGraph:
    def __init__(self, predictor, inputs, settings):
        self.inputs = inputs.clone()
        stream = torch.cuda.Stream(device=inputs.device)
        stream.wait_stream(torch.cuda.current_stream(inputs.device))
        with torch.cuda.stream(stream):
            for _ in range(2):
                decode_codes(predictor, self.inputs, *settings)
        stream.synchronize()
        self.graph = torch.cuda.CUDAGraph()
        with torch.cuda.graph(self.graph, stream=stream):
            self.output = decode_codes(predictor, self.inputs, *settings)

    def run(self, inputs):
        self.inputs.copy_(inputs)
        self.graph.replay()
        # The talker can retain prior frames. The next replay rewrites self.output.
        return self.output.clone()


class FrameDecoder:
    """Limited to the predictor call signature used by Qwen3-TTS 0.1.1."""

    def __init__(self, predictor, mode, tick):
        self.predictor = predictor
        self.original = predictor.generate
        self.mode = mode
        self.tick = tick
        self.graphs = OrderedDict()
        self.verified = set()

    def clear(self):
        self.graphs.clear()
        self.verified.clear()

    def supports(self, kwargs):
        x = kwargs.get("inputs_embeds")
        return (
            not self.predictor.training
            and torch.is_inference_mode_enabled()
            and x is not None
            and x.is_cuda
            and x.ndim == 3
            and x.shape[1] == 2
            and kwargs.get("max_new_tokens") == 15
            and kwargs.get("return_dict_in_generate") is True
            and kwargs.get("top_p") == 1.0
            and isinstance(kwargs.get("do_sample"), bool)
            and isinstance(kwargs.get("top_k"), int)
            and 0 <= kwargs["top_k"] <= self.predictor.config.vocab_size
            and isinstance(kwargs.get("temperature"), (float, int))
            and kwargs["temperature"] > 0
            and not kwargs.keys()
            - {
                "inputs_embeds",
                "max_new_tokens",
                "do_sample",
                "top_p",
                "top_k",
                "temperature",
                "output_hidden_states",
                "return_dict_in_generate",
            }
        )

    def _make_graph(self, x, settings):
        if len(self.graphs) >= 2:
            self.graphs.popitem(last=False)
        # Warmup must not consume the user's random draws.
        with torch.random.fork_rng(devices=[x.device.index]):
            graph = FrameGraph(self.predictor, x, settings)
        print("DECODE CUDA Graphs", x.shape[0], flush=True)
        return graph

    def __call__(self, *args, **kwargs):
        self.tick()
        if self.mode == "stock" or args or not self.supports(kwargs):
            return self.original(*args, **kwargs)
        x = kwargs["inputs_embeds"]
        settings = (kwargs["do_sample"], kwargs["top_k"], kwargs["temperature"])
        key = (x.shape, x.device, x.dtype, settings)
        try:
            if self.mode == "graph" and key not in self.graphs:
                self.graphs[key] = self._make_graph(x, settings)
                self.verified.discard(key)
            if key not in self.verified:
                # Compare all generated IDs using identical inputs and RNG state.
                with torch.random.fork_rng(devices=[x.device.index]):
                    reference = self.original(**kwargs).sequences
            if self.mode == "graph":
                self.graphs.move_to_end(key)
                tokens = self.graphs[key].run(x)
            else:
                tokens = decode_codes(self.predictor, x, *settings)
            if key not in self.verified:
                if not torch.equal(tokens, reference):
                    self.mode = "stock"
                    self.clear()
                    print("DECODE 编码校验差异，使用原生推理", flush=True)
                    tokens = reference
                else:
                    self.verified.add(key)
                    print("DECODE 已核对编码", self.mode, x.shape[0], flush=True)
            return SimpleNamespace(sequences=tokens)
        except torch.cuda.OutOfMemoryError:
            self.clear()
            raise
        except Exception as exc:
            self.clear()
            self.mode = "direct" if self.mode == "graph" else "stock"
            print("DECODE 回退", self.mode, type(exc).__name__, str(exc)[:160], flush=True)
        return self(*args, **kwargs)


def install(model, mode="graph", tick=lambda: None):
    predictor = model.model.talker.code_predictor
    cfg = predictor.config
    if (
        cfg.model_type != "qwen3_tts_talker_code_predictor"
        or len(predictor.lm_head) != 15
        or set(cfg.layer_types) != {"full_attention"}
        or cfg._attn_implementation != "sdpa"
        or predictor.generation_config.eos_token_id is not None
    ):
        raise ValueError("预测器结构不匹配")
    decoder = FrameDecoder(predictor, mode, tick)
    predictor.generate = decoder
    return decoder
