import json
import re
from typing import Any

import httpx

from app.config import settings
from app.services.runtime_config import (
    api_base,
    api_key,
    chat_model,
    embed_model,
    embeddings_enabled,
)
from app.services.prompt_builder import build_system_prompt
from app.services.prompts import user_payload


def _prefer_json_response_mode() -> bool:
    """仅 OpenAI 官方对 json_object 支持稳定；国内网关多数需靠提示词约束。"""
    return "api.openai.com" in api_base()


async def chat_completion_json(
    company: str,
    job_title: str,
    indexed_source: str,
    work_date: str = "",
) -> dict[str, Any]:
    if not api_key():
        raise RuntimeError("未配置 API Key，请在「模型配置」页填写或设置 backend/.env")

    url = api_base() + "/chat/completions"
    headers = {
        "Authorization": f"Bearer {api_key()}",
        "Content-Type": "application/json",
    }
    system = await build_system_prompt()
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_payload(company, job_title, indexed_source, work_date)},
    ]
    attempts: list[dict[str, Any]] = []
    base = {
        "model": chat_model(),
        "messages": messages,
        "temperature": 0.3,
        "max_tokens": 8192,
    }
    if _prefer_json_response_mode():
        attempts.append({**base, "response_format": {"type": "json_object"}})
    attempts.append(base)

    last_err: Exception | None = None
    async with httpx.AsyncClient(timeout=120.0) as client:
        for body in attempts:
            try:
                r = await client.post(url, json=body, headers=headers)
                if r.is_error and body.get("response_format"):
                    rb = {k: v for k, v in body.items() if k != "response_format"}
                    r = await client.post(url, json=rb, headers=headers)
                r.raise_for_status()
                data = r.json()
                content = data["choices"][0]["message"]["content"]
                if content is None or not str(content).strip():
                    raise RuntimeError("模型返回空内容")
                return parse_json_content(str(content))
            except (json.JSONDecodeError, RuntimeError, httpx.HTTPStatusError) as e:
                last_err = e
                continue
    raise RuntimeError(f"模型调用失败: {last_err}") from last_err


def parse_json_content(content: str) -> dict[str, Any]:
    text = content.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    m = re.search(r"\{[\s\S]*\}", text)
    if m:
        text = m.group(0)
    return json.loads(text)


async def embed_texts(texts: list[str]) -> list[list[float]]:
    if not embeddings_enabled():
        raise RuntimeError("未配置向量模型（可设为 none 则仅关键词检索）")
    if not api_key():
        raise RuntimeError("未配置 API Key")
    url = api_base() + "/embeddings"
    body = {"model": embed_model(), "input": texts}
    headers = {
        "Authorization": f"Bearer {api_key()}",
        "Content-Type": "application/json",
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        r = await client.post(url, json=body, headers=headers)
        r.raise_for_status()
        data = r.json()
    items = sorted(data["data"], key=lambda x: x["index"])
    return [item["embedding"] for item in items]
