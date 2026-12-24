from shengying.domain.translation import Error, InvalidTranslation
from shengying.infrastructure.translation.config import PROMPT


def responses(cfg, data, timeout, request):
    body = {"model": cfg.model}
    body.update(instructions=PROMPT, input=data, store=False)
    if cfg.effort:
        body["reasoning"] = {"effort": cfg.effort}
    res = request(cfg, "responses", body, timeout=timeout)
    if (
        res.get("status") == "incomplete"
        and (res.get("incomplete_details") or {}).get("reason") == "max_output_tokens"
    ):
        raise InvalidTranslation("译文超出模型的输出长度。")
    text = "".join(
        t.get("text", "")
        for m in res.get("output", [])
        if m.get("type") == "message"
        for t in m.get("content", [])
        if t.get("type") == "output_text"
    )
    return text


def chat(cfg, data, timeout, request):
    body = {"model": cfg.model}
    body["messages"] = [dict(role="system", content=PROMPT), dict(role="user", content=data)]
    if cfg.effort:
        body["reasoning_effort"] = cfg.effort
    res = request(cfg, "chat/completions", body, timeout=timeout)
    if res.get("choices") and res["choices"][0].get("finish_reason") == "length":
        raise InvalidTranslation("译文超出模型的输出长度。")
    try:
        text = res["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise Error("服务没有返回 Chat Completions 文本。") from None
    return text
