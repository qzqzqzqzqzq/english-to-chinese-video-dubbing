"""Native translation APIs. Never put credentials in job arguments or logs."""

import json
import re
import time
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener

from shengying.domain.translation import Error, InvalidTranslation, Temporary
from shengying.infrastructure.http import NoRedirect
from shengying.infrastructure.runtime import can_retry
from shengying.infrastructure.translation import anthropic, gemini, openai
from shengying.infrastructure.translation.config import FORMATS


def billing_hint(detail):
    # Gateways can return billing errors as HTTP 403. Never echo the raw body
    # into the UI/log: some providers include account IDs and request headers.
    try:
        text = json.dumps(json.loads(detail), ensure_ascii=False).lower()
    except (ValueError, RecursionError):
        text = detail.decode("utf8", "ignore").lower()
    if re.search(
        r"insufficient[\W_]*(?:account[\W_]*)?(balance|credits?)|credit balance is too low", text
    ) or ("余额" in text and any(s in text for s in ("不足", "耗尽", "用尽", "insufficient", "为零"))):
        return "服务商提示账户余额不足。请检查余额或切换翻译服务。"
    if any(s in text for s in ("insufficient_quota", "quota_exceeded", "额度不足", "配额已用尽")):
        return "翻译额度不足，请检查可用额度或切换翻译服务。"


def service_hint(code):
    return {
        400: "请检查模型、接口及思考强度，可尝试模型默认。",
        401: "请核对 API Key。",
        402: "请检查服务商账户余额和计费状态。",
        403: "服务拒绝访问，请核对密钥权限、服务地址和访问限制。",
        404: "请核对 Base URL、接口类型和模型名称。",
        429: "请求过于频繁，请稍后再试。",
    }.get(code, "请检查服务状态和接口地址。")


def request(cfg, path, body=None, timeout=150):
    cfg.validate(path.split("?")[0] == "models")
    headers = {"Content-Type": "application/json"}
    if cfg.api == "anthropic":
        headers.update({"x-api-key": cfg.key, "anthropic-version": "2023-06-01"})
    elif cfg.api == "gemini":
        headers["x-goog-api-key"] = cfg.key
    else:
        headers["Authorization"] = "Bearer " + cfg.key
    req = Request(
        cfg.base() + "/" + path,
        headers=headers,
        data=None if body is None else json.dumps(body, ensure_ascii=False).encode(),
    )
    for attempt in range(3):
        try:
            with build_opener(NoRedirect()).open(req, timeout=timeout) as r:
                obj = json.loads(r.read())
                if not isinstance(obj, dict) or obj.get("error"):
                    raise Error("服务返回异常，请核对接口类型和模型权限。")
                return obj
        except HTTPError as e:
            try:
                detail = e.read(8192).lower()
            except (OSError, HTTPException):
                detail = b""
            finally:
                e.close()
            if e.code == 413:
                raise InvalidTranslation("请求超出服务商的长度限制。") from None
            if e.code in (400, 422):
                if any(
                    term in detail
                    for term in (
                        b"context_length_exceeded",
                        b"maximum context length",
                        b"input_too_long",
                        b"request_too_large",
                    )
                ):
                    raise InvalidTranslation("原文超出模型的上下文长度。") from None
            billing = billing_hint(detail)
            if not billing and e.code in (500, 502, 503, 504, 520, 521, 522, 523, 524, 529) and can_retry():
                raise Temporary(f"HTTP {e.code}") from None
            if not billing and e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(2**attempt)
                continue
            label = "模型列表" if body is None else FORMATS[cfg.api]
            raise Error(
                f"翻译服务 · {label} · HTTP {e.code}\n" + (billing or service_hint(e.code))
            ) from None
        except (URLError, HTTPException, OSError, ValueError):
            if can_retry():
                raise Temporary("连接中断") from None
            raise Error("请求失败，请检查网络、服务地址、证书及 JSON 响应格式。") from None


def models(cfg):
    ids = set()
    path = "models"
    seen = set()
    while path not in seen and len(seen) < 50:
        seen.add(path)
        page = request(cfg, path, timeout=18)
        gemini = cfg.api == "gemini"
        data = page.get("models" if gemini else "data")
        if not isinstance(data, list):
            raise Error("未返回模型列表，可以手动填写模型名称。")
        for item in data:
            if not isinstance(item, dict):
                continue
            if gemini and "generateContent" not in item.get(
                "supportedGenerationMethods", ["generateContent"]
            ):
                continue
            name = item.get("name" if gemini else "id")
            if isinstance(name, str) and name.strip():
                ids.add(name.removeprefix("models/") if gemini else name)
        if gemini and page.get("nextPageToken"):
            path = "models?" + urlencode({"pageToken": page["nextPageToken"]})
        elif cfg.api == "anthropic" and page.get("has_more") and page.get("last_id"):
            path = "models?" + urlencode({"after_id": page["last_id"]})
        else:
            break
    if not ids:
        raise Error("服务没有返回可见模型，请手动填写。")
    return sorted(ids)


PROVIDERS = {
    "responses": openai.responses,
    "chat": openai.chat,
    "anthropic": anthropic.messages,
    "gemini": gemini.generate,
}


def translate(cfg, items, before=None, after=None):
    cfg.validate()
    data = json.dumps(
        dict(before=before or [], items=items, after=after or []), ensure_ascii=False, separators=(",", ":")
    )
    timeout = 600 if len(data) > 5000 else 150
    text = PROVIDERS[cfg.api](cfg, data, timeout, request)
    try:
        obj = json.loads(re.sub(r"^\s*```(?:json)?\s*|\s*```\s*$", "", text, flags=re.I))
        arr = obj["translations"] if isinstance(obj, dict) else obj
        out = {int(str(a["id"])): " ".join(a["zh"].split()) for a in arr}
        if len(out) != len(items) or len(arr) != len(items) or not all(out.values()):
            raise ValueError()
        return [out[a["id"]] for a in items]
    except (ValueError, KeyError, AttributeError, TypeError, IndexError):
        raise InvalidTranslation("返回的字幕编号、译文或 JSON 格式不完整，已停止以避免错位。") from None


def test(cfg):
    return translate(cfg, [dict(id=1, duration=2.4, text="What is a neuron?")])[0]
