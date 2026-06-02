"""知识点划分修改建议：多轮对话 + 确认后写回知识库并沉淀用户习惯。"""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

import httpx

from app.config import settings
from app.services import source_segments, vectorstore
from app.services.knowledge_expand import expand_knowledge_from_segments
from app.services.llm import parse_json_content
from app.services.normalize import KNOWLEDGE_CATEGORIES, normalize_agent_output
from app.services.runtime_config import api_base, api_key, chat_model
from app.storage import db

CATEGORY_LABELS: dict[str, str] = {
    "business_rules": "业务规则层",
    "optimization_methods": "优化方法层",
    "evaluation": "效果评估层",
    "communication": "沟通技巧层",
}

REFINE_SYSTEM = """你是「知识点拆解顾问」。用户认为当前选中的知识点划分不合理，会说明希望「合并为一条总括」或「拆成多条分点」。

你必须只输出合法 JSON：
{
  "assistant_message": "给用户的中文回复，说明你的拆分方案并提问确认",
  "proposed_knowledge": {
    "business_rules": [{"text":"", "source_index": 5, "source_quote":"对应原文摘录", "topic_tags": []}],
    "optimization_methods": [],
    "evaluation": [],
    "communication": []
  },
  "remove_item_ids": ["要删除的旧知识点 id"],
  "lesson_draft": "一条可写入长期记忆的拆解规则（一句话）",
  "ready_to_confirm": false
}

规则：
1）结合【选中知识点】【相关原文分段】【对话历史】理解用户意图。
2）同一段原文里并列多个案例/警示/分点：要么拆成多条（每条独立 text+source_quote），要么一条总括且 topic_tags 含「综合复盘」——按用户建议执行。
3）proposed_knowledge 只写本次调整后的完整四层数组（可空数组），每条必须有 source_index、source_quote。
4）remove_item_ids 列出被替换掉的旧条目 id。
5）用户明确说「可以」「确认」「就按这个」时设 ready_to_confirm=true。
6）lesson_draft 总结本次教训，便于以后自动拆解（如：失败分析段按每条警示拆成独立知识点）。
"""


async def _chat_json(messages: list[dict[str, str]]) -> dict[str, Any]:
    if not api_key():
        raise RuntimeError("未配置 API Key，请在「模型配置」页填写")
    url = api_base() + "/chat/completions"
    headers = {"Authorization": f"Bearer {api_key()}", "Content-Type": "application/json"}
    base = {
        "model": chat_model(),
        "messages": messages,
        "temperature": 0.4,
        "max_tokens": 4096,
    }
    attempts: list[dict[str, Any]] = []
    if "api.openai.com" in api_base():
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
                    raise RuntimeError("模型返回空内容，请重试或换更稳定的对话模型")
                return parse_json_content(str(content))
            except (json.JSONDecodeError, RuntimeError, httpx.HTTPStatusError) as e:
                last_err = e
                continue
    raise RuntimeError(f"模型返回无法解析为 JSON：{last_err}") from last_err


def _load_segments(row: dict) -> list[dict]:
    seg_raw = row.get("source_segments_json") or "[]"
    try:
        segments = json.loads(seg_raw) if isinstance(seg_raw, str) else seg_raw
    except json.JSONDecodeError:
        segments = []
    if not segments and (row.get("source_text") or "").strip():
        segments = source_segments.build_source_segments(row.get("source_text") or "")
    return segments if isinstance(segments, list) else []


def build_context_display(session_row: dict, items: list[dict]) -> dict[str, Any]:
    session_id = session_row.get("id") or ""
    segments = _load_segments(session_row)
    if session_id:
        source_segments.attach_image_urls(segments, session_id)
    idxs = {it.get("source_index") for it in items if it.get("source_index")}
    related = [s for s in segments if s.get("index") in idxs] if idxs else list(segments)

    return {
        "day": session_row.get("day"),
        "session_id": session_id,
        "selected_items": [
            {
                "id": it["id"],
                "category": it.get("category"),
                "category_label": CATEGORY_LABELS.get(it.get("category") or "", it.get("category")),
                "text": it.get("text") or "",
                "source_index": it.get("source_index"),
                "source_quote": it.get("source_quote") or "",
            }
            for it in items
        ],
        "source_segments": related,
    }


def _build_context(session_row: dict, items: list[dict], segments: list[dict]) -> str:
    parts = [
        f"沉淀批次：{session_row.get('day')} session={session_row.get('id')}",
        f"预览：{session_row.get('user_message_preview', '')[:200]}",
        "\n【选中的知识点】",
    ]
    for it in items:
        parts.append(
            f"- id={it['id']} 层={it.get('category')} [S{it.get('source_index')}] {it.get('text')}\n"
            f"  摘录：{it.get('source_quote', '')[:200]}"
        )
    idxs = {it.get("source_index") for it in items if it.get("source_index")}
    parts.append("\n【相关原文分段】")
    for s in segments:
        if s.get("index") in idxs or not idxs:
            parts.append(f"\n[S{s['index']}]\n{s.get('text', '')[:2000]}")
    return "\n".join(parts)


async def start_thread(session_id: str, item_ids: list[str]) -> dict[str, Any]:
    row = await db.get_session(session_id)
    if not row:
        raise ValueError("沉淀记录不存在")
    items = []
    for iid in item_ids:
        it = await db.get_knowledge_item(iid)
        if it and it.get("session_id") == session_id:
            items.append(it)
    if not items:
        raise ValueError("请至少选择一个有效知识点")

    segments = _load_segments(row)
    context_display = build_context_display(row, items)

    tid = str(uuid.uuid4())
    ctx = _build_context(row, items, segments)
    await db.create_refinement_thread(tid, session_id, item_ids, ctx)

    lessons = await db.list_agent_lessons(limit=12)
    lesson_block = ""
    if lessons:
        lesson_block = "\n【已学习的用户习惯】\n" + "\n".join(f"- {l['rule_text']}" for l in lessons)

    messages = [
        {"role": "system", "content": REFINE_SYSTEM + lesson_block},
        {
            "role": "user",
            "content": ctx
            + "\n\n用户已进入「修改建议」。请简要说明当前选中条目可能存在的划分问题，并邀请用户描述希望如何拆分或合并。",
        },
    ]
    data = await _chat_json(messages)
    await db.add_refinement_message(tid, "assistant", data.get("assistant_message", ""))
    await db.update_refinement_proposed(tid, data)
    return {
        "thread_id": tid,
        "session_id": session_id,
        "selected_items": items,
        "context_display": context_display,
        "assistant_message": data.get("assistant_message", ""),
        "proposed_preview": data.get("proposed_knowledge"),
        "lesson_draft": data.get("lesson_draft", ""),
        "ready_to_confirm": bool(data.get("ready_to_confirm")),
    }


async def context_for_thread(thread_id: str) -> dict[str, Any] | None:
    th = await db.get_refinement_thread(thread_id)
    if not th:
        return None
    row = await db.get_session(th["session_id"])
    if not row:
        return None
    item_ids = json.loads(th.get("item_ids_json") or "[]")
    items = []
    for iid in item_ids:
        it = await db.get_knowledge_item(iid)
        if it:
            items.append(it)
    return build_context_display(row, items)


async def chat_thread(thread_id: str, user_message: str) -> dict[str, Any]:
    th = await db.get_refinement_thread(thread_id)
    if not th:
        raise ValueError("对话不存在")
    if th.get("status") != "active":
        raise ValueError("该对话已结束")

    await db.add_refinement_message(thread_id, "user", user_message)
    history = await db.get_refinement_messages(thread_id)
    lessons = await db.list_agent_lessons(limit=12)
    lesson_block = ""
    if lessons:
        lesson_block = "\n【已学习的用户习惯】\n" + "\n".join(f"- {l['rule_text']}" for l in lessons)

    messages: list[dict[str, str]] = [
        {"role": "system", "content": REFINE_SYSTEM + lesson_block},
        {"role": "user", "content": th.get("context_snapshot") or ""},
    ]
    for m in history:
        messages.append({"role": m["role"], "content": m["content"]})

    data = await _chat_json(messages)
    await db.add_refinement_message(thread_id, "assistant", data.get("assistant_message", ""))
    await db.update_refinement_proposed(thread_id, data)
    return {
        "thread_id": thread_id,
        "assistant_message": data.get("assistant_message", ""),
        "proposed_preview": data.get("proposed_knowledge"),
        "remove_item_ids": data.get("remove_item_ids") or [],
        "lesson_draft": data.get("lesson_draft", ""),
        "ready_to_confirm": bool(data.get("ready_to_confirm")),
    }


async def confirm_thread(thread_id: str, save_lesson: bool = True) -> dict[str, Any]:
    th = await db.get_refinement_thread(thread_id)
    if not th:
        raise ValueError("对话不存在")
    proposed = th.get("proposed_json") or {}
    if isinstance(proposed, str):
        try:
            proposed = json.loads(proposed)
        except json.JSONDecodeError:
            proposed = {}

    session_id = th["session_id"]
    row = await db.get_session(session_id)
    if not row:
        raise ValueError("沉淀记录不存在")

    try:
        payload = json.loads(row["result_json"])
    except json.JSONDecodeError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    seg_raw = row.get("source_segments_json") or "[]"
    try:
        segments = json.loads(seg_raw) if isinstance(seg_raw, str) else seg_raw
    except json.JSONDecodeError:
        segments = []

    pk = proposed.get("proposed_knowledge") or {}
    item_ids = json.loads(th.get("item_ids_json") or "[]")
    selected_items = []
    for iid in item_ids:
        it = await db.get_knowledge_item(iid)
        if it:
            selected_items.append(it)
    touched_cats = {it.get("category") for it in selected_items if it.get("category")}

    k = payload.get("knowledge") or {}
    if not isinstance(k, dict):
        k = {}

    for cat in KNOWLEDGE_CATEGORIES:
        if cat in touched_cats:
            k[cat] = [x for x in (pk.get(cat) or []) if isinstance(x, (dict, str))]
        else:
            old = list(k.get(cat) or [])
            remove_texts = {(it.get("text") or "").strip() for it in selected_items if it.get("category") == cat}
            k[cat] = [x for x in old if _item_text(x) not in remove_texts]

    payload["knowledge"] = k
    normalized = normalize_agent_output(
        {"knowledge": k, "growth_review": payload.get("growth_review"), "optimization": payload.get("optimization")},
        segments,
        default_industry=row.get("industry") or "",
        default_job_role=row.get("job_title") or "",
    )
    payload["knowledge"] = expand_knowledge_from_segments(normalized["knowledge"], segments)

    db_path = settings.data_dir / "app.db"
    import aiosqlite

    async with aiosqlite.connect(db_path) as conn:
        await conn.execute(
            "UPDATE sessions SET result_json = ? WHERE id = ?",
            (json.dumps(payload, ensure_ascii=False), session_id),
        )
        await conn.commit()

    await db.rebuild_knowledge_items_for_session(session_id, payload)
    try:
        await vectorstore.reindex_session(
            session_id,
            row.get("day") or "",
            row.get("company") or "",
            row.get("job_title") or "",
            payload,
        )
    except Exception:
        pass

    lesson_id = None
    if save_lesson:
        draft = (proposed.get("lesson_draft") or "").strip()
        if draft:
            lesson_id = await db.add_agent_lesson(draft, thread_id)

    await db.set_refinement_status(thread_id, "confirmed")
    total = sum(len(v) for v in payload.get("knowledge", {}).values())
    return {
        "ok": True,
        "session_id": session_id,
        "knowledge_count": total,
        "lesson_id": lesson_id,
        "lesson_saved": bool(lesson_id),
    }


def _item_text(x: Any) -> str:
    if isinstance(x, dict):
        return (x.get("text") or "").strip()
    return str(x).strip()
