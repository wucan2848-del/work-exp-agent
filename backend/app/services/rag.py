"""RAG 多轮对话：意图路由 + 双库检索（先本地，再模型补充）。"""

from __future__ import annotations

import json
import uuid
from typing import Any

import httpx

from app.services import intent, llm, storage_layout, vectorstore
from app.services.normalize import KNOWLEDGE_CATEGORIES
from app.services.runtime_config import api_base, api_key, chat_model
from app.storage import db

RAG_SYSTEM = """你是「工作经验积累 Agent」助手，基于用户本地沉淀的工作记录与业务知识库回答问题。

规则：
1）优先使用【本地检索上下文】中的事实，不要编造未出现的业务细节。
2）若本地上下文不足，可标注「外部补充」并给出通用、可执行建议。
3）回答简洁、职场化，必要时列点。
4）若用户问的是某日工作内容/复盘，只依据个人复盘库材料；若问业务方法/知识点/优化意见，依据业务知识库材料。
"""


async def _chat_answer(messages: list[dict[str, str]]) -> str:
    url = api_base() + "/chat/completions"
    body = {"model": chat_model(), "messages": messages, "temperature": 0.5, "max_tokens": 1024}
    headers = {"Authorization": f"Bearer {api_key()}", "Content-Type": "application/json"}
    async with httpx.AsyncClient(timeout=120.0) as client:
        r = await client.post(url, json=body, headers=headers)
        r.raise_for_status()
        data = r.json()
    content = data["choices"][0]["message"]["content"]
    return str(content or "").strip()


async def retrieve_for_intent(query: str, it: intent.Intent, top_k: int = 5) -> dict[str, Any]:
    hits: list[dict[str, Any]] = []
    sources: list[str] = []

    if it in ("work_review", "mixed"):
        personal = await vectorstore.search_kb(storage_layout.personal_collection(), query, n=top_k)
        hits.extend(personal)
        if personal:
            sources.append("personal_kb")

    if it in ("knowledge", "mixed"):
        business: list[dict[str, Any]] = []
        for cat in KNOWLEDGE_CATEGORIES:
            col = storage_layout.layer_collection(cat)
            business.extend(await vectorstore.search_kb(col, query, n=max(2, top_k // 4 + 1)))
        hits.extend(business)
        if business:
            sources.append("business_kb_layers")

    # 去重
    seen: set[str] = set()
    uniq: list[dict[str, Any]] = []
    for h in hits:
        doc = h.get("document") or ""
        if doc in seen:
            continue
        seen.add(doc)
        uniq.append(h)

    return {"intent": it, "sources": sources, "hits": uniq[: top_k * 2]}


async def rag_reply(thread_id: str | None, user_message: str) -> dict[str, Any]:
    tid = thread_id or str(uuid.uuid4())
    await db.ensure_rag_thread(tid)
    history = await db.get_rag_messages(tid, limit=10)

    it = intent.classify_intent(user_message)
    retrieved = await retrieve_for_intent(user_message, it)

    ctx_parts = []
    for i, h in enumerate(retrieved["hits"], 1):
        ctx_parts.append(f"[本地片段{i}]\n{h.get('document', '')}")
    local_ctx = "\n\n".join(ctx_parts) if ctx_parts else "（本地未检索到相关内容）"

    messages: list[dict[str, str]] = [{"role": "system", "content": RAG_SYSTEM}]
    for m in history:
        messages.append({"role": m["role"], "content": m["content"]})
    messages.append(
        {
            "role": "user",
            "content": f"【本地检索上下文】意图={retrieved['intent']} 来源={retrieved['sources']}\n{local_ctx}\n\n【用户问题】\n{user_message}",
        }
    )

    try:
        answer = await _chat_answer(messages)
    except Exception as e:
        raise RuntimeError(f"RAG 回复失败: {e}") from e

    if retrieved["intent"] == "knowledge" and "（本地未检索到" in local_ctx:
        answer += "\n\n---\n**外部补充**：本地库暂无匹配条目，以上为通用建议，建议先将相关实践沉淀入库后再追问。"

    await db.add_rag_message(tid, "user", user_message)
    await db.add_rag_message(tid, "assistant", answer)
    return {
        "thread_id": tid,
        "intent": retrieved["intent"],
        "sources": retrieved["sources"],
        "hits": retrieved["hits"],
        "answer": answer,
    }
