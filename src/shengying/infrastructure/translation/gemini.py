from urllib.parse import quote

from shengying.domain.translation import Error, InvalidTranslation
from shengying.infrastructure.translation.config import PROMPT


def generate(cfg, data, timeout, request):
    body = {"model": cfg.model}
    gen = {"responseMimeType": "application/json"}
    if cfg.effort:
        if "gemini-2.5" in cfg.model.lower():
            gen["thinkingConfig"] = {
                "thinkingBudget": {"none": 0, "low": 1024, "medium": 4096, "high": 8192}[cfg.effort]
            }
        else:
            gen["thinkingConfig"] = {"thinkingLevel": cfg.effort.upper()}
    body = {
        "systemInstruction": {"parts": [{"text": PROMPT}]},
        "contents": [{"role": "user", "parts": [{"text": data}]}],
        "generationConfig": gen,
    }
    path = "models/" + quote(cfg.model.removeprefix("models/"), safe="") + ":generateContent"
    res = request(cfg, path, body, timeout=timeout)
    candidate = (res.get("candidates") or [{}])[0]
    reason = candidate.get("finishReason")
    if reason == "MAX_TOKENS":
        raise InvalidTranslation("译文超出模型的输出长度。")
    if reason not in ("STOP", None) or res.get("promptFeedback", {}).get("blockReason"):
        raise Error("Gemini 未完成翻译，请检查模型和内容限制。")
    parts = candidate.get("content", {}).get("parts", [])
    text = "".join(x.get("text", "") for x in parts if not x.get("thought"))
    return text
