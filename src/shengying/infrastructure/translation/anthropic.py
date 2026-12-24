from shengying.domain.translation import Error, InvalidTranslation
from shengying.infrastructure.translation.config import PROMPT


def messages(cfg, data, timeout, request):
    body = {"model": cfg.model}
    body.update(system=PROMPT, messages=[dict(role="user", content=data)], max_tokens=8192)
    if cfg.effort:
        body["output_config"] = {"effort": cfg.effort}
    res = request(cfg, "messages", body, timeout=timeout)
    if res.get("stop_reason") in ("max_tokens", "model_context_window_exceeded"):
        raise InvalidTranslation("译文超出模型的输出长度。")
    if res.get("stop_reason") == "refusal":
        raise Error("Anthropic 拒绝了翻译请求。")
    text = "".join(x.get("text", "") for x in res.get("content", []) if x.get("type") == "text")
    return text
