"""运行时 LLM 配置：网页保存的密钥优先，其次 backend/.env。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.config import settings

_SETTINGS_FILE = "user_llm_settings.json"
_MASK = "********"


def _path() -> Path:
    p = settings.data_dir / _SETTINGS_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def _load_file() -> dict[str, Any]:
    p = _path()
    if not p.is_file():
        return {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        return {}


def _save_file(data: dict[str, Any]) -> None:
    _path().write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def mask_api_key(key: str) -> str:
    k = (key or "").strip()
    if not k:
        return ""
    if len(k) <= 8:
        return _MASK
    return k[:4] + "…" + k[-4:]


def api_key() -> str:
    f = _load_file()
    if (f.get("api_key") or "").strip():
        return str(f["api_key"]).strip()
    return (settings.openai_api_key or "").strip()


def base_url() -> str:
    f = _load_file()
    u = (f.get("base_url") or settings.openai_base_url or "https://api.siliconflow.cn/v1").strip()
    return u.rstrip("/")


def chat_model() -> str:
    f = _load_file()
    return (f.get("chat_model") or settings.openai_chat_model or "").strip()


def embed_model() -> str:
    f = _load_file()
    return (f.get("embed_model") or settings.openai_embed_model or "").strip()


def embeddings_enabled() -> bool:
    m = embed_model().lower()
    return bool(m) and m not in ("none", "off", "disabled", "skip")


def api_base() -> str:
    return base_url()


def is_configured() -> bool:
    return bool(api_key())


def public_view() -> dict[str, Any]:
    f = _load_file()
    key = api_key()
    source = "ui" if (f.get("api_key") or "").strip() else ("env" if (settings.openai_api_key or "").strip() else "none")
    return {
        "configured": is_configured(),
        "source": source,
        "api_key_masked": mask_api_key(key),
        "base_url": base_url(),
        "chat_model": chat_model(),
        "embed_model": embed_model(),
        "embeddings_enabled": embeddings_enabled(),
    }


def save_ui_settings(
    *,
    api_key_new: str | None = None,
    base_url_new: str | None = None,
    chat_model_new: str | None = None,
    embed_model_new: str | None = None,
) -> dict[str, Any]:
    data = _load_file()
    if api_key_new is not None:
        k = api_key_new.strip()
        if k and _MASK not in k and "…" not in k:
            data["api_key"] = k
    if base_url_new is not None:
        u = base_url_new.strip() or settings.openai_base_url
        data["base_url"] = u.rstrip("/")
    if chat_model_new is not None:
        data["chat_model"] = chat_model_new.strip() or settings.openai_chat_model
    if embed_model_new is not None:
        data["embed_model"] = embed_model_new.strip() if embed_model_new.strip() else settings.openai_embed_model
    _save_file(data)
    return public_view()


async def test_connection(
    *,
    api_key_override: str | None = None,
    base_url_override: str | None = None,
    chat_model_override: str | None = None,
) -> dict[str, Any]:
    import httpx

    key = (api_key_override or "").strip() or api_key()
    if not key:
        raise ValueError("请先填写 API Key")
    url = (base_url_override or base_url()).rstrip("/") + "/chat/completions"
    model = (chat_model_override or chat_model()).strip()
    if not model:
        raise ValueError("请填写对话模型名称")
    headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "回复 OK 两个字母即可"}],
        "max_tokens": 10,
        "temperature": 0,
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        r = await client.post(url, json=body, headers=headers)
        if r.is_error:
            detail = r.text[:300]
            try:
                detail = r.json().get("error", {}).get("message", detail)
            except Exception:
                pass
            raise RuntimeError(f"连接失败 ({r.status_code}): {detail}")
        data = r.json()
        reply = data.get("choices", [{}])[0].get("message", {}).get("content", "")
    return {"ok": True, "reply_preview": str(reply)[:80]}
