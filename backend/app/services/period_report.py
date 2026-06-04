"""个人复盘周/月报：按时间区间聚合，输出工作、知识概述、能力重点。"""

from __future__ import annotations

import json
import re
from collections import Counter
from typing import Any

import httpx

from app.services.llm import parse_json_content
from app.services.runtime_config import api_base, api_key, chat_model
from app.storage import db

REPORT_SYSTEM = """你是职场成长复盘助手。根据用户在一段时间内多条「每日复盘」记录，生成一份周/月报摘要。

你必须只输出合法 JSON：
{
  "work_summary": "一段话概括这段时间主要做了什么工作（合并去重，职场书面语）",
  "knowledge_overview": "一段话概括这段时间学到/沉淀了哪类业务与方法知识（只讲主题与方向，不要逐条列出具体知识点原文）",
  "capability_focus": "一段话指出最需要优先提升的能力方向（结合记录里反复出现的短板/建议，说明为何迫切）",
  "capability_items": [
    {"name": "能力名称（2～8字，统一表述）", "count": 2, "note": "可选，一句话说明为何需要提升"}
  ]
}

要求：
1）work_summary / knowledge_overview / capability_focus 各 80～200 字，简洁可读。
2）knowledge_overview 只做类型/方向概述，禁止罗列具体知识点条目。
3）capability_items：仅从【短板】【建议】中归纳个人可提升的能力/技能；禁止使用【标签】或当日工作主题词（如品牌分析、比稿策略等业务关键词）；语义相同合并，count 为跨天累计提及次数。
4）capability_items 按 count 降序，最多 15 条；name 用简短名词短语（如「数据分析」「跨部门沟通」）。
5）若记录很少，如实说明依据有限。"""


async def _chat_report(user_blob: str) -> dict[str, Any]:
    if not api_key():
        raise RuntimeError("未配置 API Key，请在「模型配置」页填写")
    url = api_base() + "/chat/completions"
    headers = {"Authorization": f"Bearer {api_key()}", "Content-Type": "application/json"}
    body = {
        "model": chat_model(),
        "messages": [
            {"role": "system", "content": REPORT_SYSTEM},
            {"role": "user", "content": user_blob},
        ],
        "temperature": 0.35,
        "max_tokens": 2048,
    }
    async with httpx.AsyncClient(timeout=120.0) as client:
        r = await client.post(url, json=body, headers=headers)
        r.raise_for_status()
        content = r.json()["choices"][0]["message"]["content"]
    if not content or not str(content).strip():
        raise RuntimeError("模型返回空内容")
    data = parse_json_content(str(content))
    for key in ("work_summary", "knowledge_overview", "capability_focus"):
        data.setdefault(key, "")
    raw_items = data.get("capability_items")
    if not isinstance(raw_items, list):
        raw_items = []
    data["capability_items"] = [
        {
            "name": str(it.get("name", "")).strip(),
            "count": max(1, int(it.get("count") or 1)),
            "note": str(it.get("note") or "").strip(),
        }
        for it in raw_items
        if isinstance(it, dict) and str(it.get("name", "")).strip()
    ]
    return data


def _tags_from_growth(g: dict[str, Any]) -> list[str]:
    sj = g.get("structured_json") if isinstance(g.get("structured_json"), dict) else {}
    tags = sj.get("tags") if isinstance(sj, dict) else None
    if isinstance(tags, list):
        return [str(x).strip() for x in tags if str(x).strip()]
    raw = g.get("module5_tags") or ""
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    return [x.strip() for x in str(raw).replace("，", ",").replace("、", ",").split(",") if x.strip()]


def _build_context_blob(
    sessions: list[dict[str, Any]],
    knowledge_themes: list[str],
    shortage_snippets: list[str],
) -> str:
    lines = [f"共 {len(sessions)} 个工作日复盘记录。\n"]
    for s in sessions:
        day = s.get("day") or ""
        job = s.get("job_title") or ""
        g = s.get("growth_review") or {}
        lines.append(f"\n--- {day} {job} ---")
        if g.get("module1_today_refine"):
            lines.append(f"【工作】{g['module1_today_refine']}")
        if g.get("module2_summary"):
            lines.append(f"【收获】{g['module2_summary']}")
        if g.get("module3_shortage"):
            lines.append(f"【短板】{g['module3_shortage']}")
        if g.get("module4_suggest"):
            lines.append(f"【建议】{g['module4_suggest']}")
        tags = _tags_from_growth(g)
        if tags:
            lines.append(f"【标签】{', '.join(tags)}")
    if knowledge_themes:
        lines.append("\n【同期业务知识主题词（仅供概述参考，勿逐条输出）】")
        lines.append(", ".join(knowledge_themes[:40]))
    if shortage_snippets:
        lines.append("\n【短板/建议原文摘录（用于判断提及频率）】")
        for sn in shortage_snippets[:15]:
            lines.append(f"- {sn[:200]}")
    return "\n".join(lines)


def _norm_cap_name(name: str) -> str:
    return str(name or "").strip().lower().replace(" ", "")


def _clean_shortage_raw(raw: str) -> str:
    s = str(raw or "").strip()
    s = re.sub(r"^[、，,;；.·\-*\s]+", "", s)
    s = re.sub(r"[、，,;；.·\-*\s]+$", "", s)
    return s


def _split_into_clauses(text: str) -> list[str]:
    clauses: list[str] = []
    for block in re.split(r"[\n\r]+", text):
        block = block.strip()
        if not block:
            continue
        m = re.match(r"^[·•\-*]\s*(.+)$", block) or re.match(r"^\d+[\.\)、]\s*(.+)$", block)
        if m:
            block = m.group(1)
        for piece in re.split(r"[；;]", block):
            for seg in re.split(r"、", piece):
                seg = _clean_shortage_raw(seg)
                if len(seg) >= 2:
                    clauses.append(seg)
    return clauses


def _is_work_goal_not_ability(text: str) -> bool:
    """过滤纯业务目标句（非能力短板）。"""
    s = str(text or "").strip()
    if not s:
        return True
    if _looks_like_shortage_phrase(s):
        return False
    if re.match(r"^(提高|提升|优化|加强|推进|完善|深入|做好|开展)", s):
        return True
    return len(s) > 28 and not _looks_like_shortage_phrase(s)


_SHORTAGE_MARKERS = (
    "不足", "不够", "不熟悉", "待提升", "有待", "薄弱", "缺乏", "欠缺",
    "需加强", "需提升", "短板", "快速学习", "要加强", "待加强", "偏弱",
)


def _looks_like_shortage_phrase(text: str) -> bool:
    return any(m in text for m in _SHORTAGE_MARKERS)


def _extract_shortage_items(text: str) -> list[str]:
    """仅从「能力短板 & 待提升拆解」类文本提取需提升项。"""
    if not text or not str(text).strip():
        return []
    text = str(text).strip()
    items: list[str] = []
    seen: set[str] = set()

    def _add(raw: str, *, require_marker: bool = False) -> None:
        cleaned = _clean_shortage_raw(raw)
        key = _norm_cap_name(cleaned)
        if len(cleaned) < 2 or len(key) < 2 or key in seen:
            return
        if _is_work_goal_not_ability(cleaned):
            return
        if require_marker and not _looks_like_shortage_phrase(cleaned):
            return
        seen.add(key)
        items.append(cleaned)

    for seg in _split_into_clauses(text):
        if len(seg) >= 4:
            _add(seg, require_marker=True)
    for m in re.finditer(r"对(.{2,40}?)(?:还不够|不足|不熟悉|待提升|有待加强|较薄弱|缺乏|有待)", text):
        _add(m.group(1))
    for m in re.finditer(r"(.{2,24}?)能力(?:不足|有待|待提升|偏弱|欠缺)", text):
        _add(m.group(1).strip() + "能力")
    for m in re.finditer(r"(?:需|需要)(?:要)?(?:进一步)?提升(.{2,30})", text):
        _add(m.group(1).strip())
    for m in re.finditer(r"缺乏(.{2,32})", text):
        _add("缺乏" + m.group(1).strip())
    return items[:12]


def _capability_items_for_session(g: dict[str, Any]) -> set[str]:
    """单日复盘内去重后的「需提升能力」（仅 module3 短板，不含工作标签）。"""
    names: set[str] = set()
    sj = g.get("structured_json") if isinstance(g.get("structured_json"), dict) else {}
    shortage = sj.get("shortage") if isinstance(sj, dict) else ""
    sources = [g.get("module3_shortage") or ""]
    if shortage and str(shortage).strip() != str(g.get("module3_shortage") or "").strip():
        sources.append(shortage)
    for src in sources:
        for item in _extract_shortage_items(str(src)):
            names.add(item)
    return names


async def aggregate_capability_stats(limit: int = 500) -> dict[str, Any]:
    """统计全部历史复盘中的需提升能力（不按日期筛选）。"""
    rows = await db.list_sessions_in_range("1970-01-01", "9999-12-31", limit=limit)

    cap_counter: Counter[str] = Counter()
    session_days: list[str] = []

    for row in rows:
        day = row.get("day") or ""
        if day:
            session_days.append(day)
        raw = row.get("result_json") or "{}"
        try:
            result = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError:
            result = {}
        g = result.get("growth_review") or {}
        for name in _capability_items_for_session(g):
            cap_counter[name] += 1

    merged: list[dict[str, Any]] = []
    for name, count in cap_counter.most_common():
        idx = None
        key = _norm_cap_name(name)
        for i, row in enumerate(merged):
            existing = _norm_cap_name(row["name"])
            if key == existing or key in existing or existing in key:
                idx = i
                break
        if idx is None:
            merged.append({"name": name, "count": count})
        else:
            merged[idx]["count"] += count

    merged.sort(key=lambda x: (-x["count"], x["name"]))
    stats = merged[:25]
    days = sorted(set(session_days))
    return {
        "session_count": len(rows),
        "capability_stats": stats,
        "day_from": days[0] if days else "",
        "day_to": days[-1] if days else "",
    }


def _merge_capability_stats(shortage_counter: Counter[str], llm_items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """合并短板规则统计与 LLM 归一化能力项。"""
    merged: list[dict[str, Any]] = []

    def _find_idx(name: str) -> int | None:
        key = _norm_cap_name(name)
        if not key:
            return None
        for i, row in enumerate(merged):
            existing = _norm_cap_name(row["name"])
            if key == existing or key in existing or existing in key:
                return i
        return None

    for name, count in shortage_counter.most_common():
        idx = _find_idx(name)
        if idx is None:
            merged.append({"name": name, "count": count, "source": "shortage"})
        else:
            merged[idx]["count"] = max(merged[idx]["count"], count)

    for it in llm_items:
        name = str(it.get("name", "")).strip()
        if not name:
            continue
        count = max(1, int(it.get("count") or 1))
        note = str(it.get("note") or "").strip()
        idx = _find_idx(name)
        if idx is None:
            merged.append({"name": name, "count": count, "source": "llm", "note": note})
        else:
            merged[idx]["count"] = max(merged[idx]["count"], count)
            if note and not merged[idx].get("note"):
                merged[idx]["note"] = note

    merged.sort(key=lambda x: (-x["count"], x["name"]))
    return merged[:20]


def _build_export_text(
    day_from: str,
    day_to: str,
    session_count: int,
    work_summary: str,
    knowledge_overview: str,
    capability_focus: str,
    capability_stats: list[dict[str, Any]],
) -> str:
    lines = [
        f"# 个人复盘周/月报",
        f"区间：{day_from} ～ {day_to} · 共 {session_count} 个工作日",
        "",
        "## 一、工作内容概述",
        work_summary or "（无）",
        "",
        "## 二、知识学习概述",
        knowledge_overview or "（无）",
        "",
        "## 三、能力优化重点",
        capability_focus or "（无）",
        "",
        "## 四、需提升能力（累计提及次数）",
    ]
    if capability_stats:
        for i, row in enumerate(capability_stats, 1):
            note = f" — {row['note']}" if row.get("note") else ""
            lines.append(f"{i}. {row['name']}（{row['count']} 次）{note}")
    else:
        lines.append("（暂无统计数据）")
    return "\n".join(lines)


async def generate_period_report(day_from: str, day_to: str) -> dict[str, Any]:
    day_from = (day_from or "").strip()[:10]
    day_to = (day_to or "").strip()[:10]
    if not day_from or not day_to:
        raise ValueError("请填写起止日期")
    if day_from > day_to:
        raise ValueError("起始日期不能晚于结束日期")

    rows = await db.list_sessions_in_range(day_from, day_to, limit=120)
    if not rows:
        raise ValueError(f"{day_from} ～ {day_to} 内无复盘记录")

    sessions: list[dict[str, Any]] = []
    shortage_snippets: list[str] = []
    shortage_counter: Counter[str] = Counter()

    for row in rows:
        raw = row.get("result_json") or "{}"
        try:
            result = json.loads(raw) if isinstance(raw, str) else raw
        except json.JSONDecodeError:
            result = {}
        g = result.get("growth_review") or {}
        sessions.append(
            {
                "day": row.get("day"),
                "job_title": row.get("job_title") or "",
                "growth_review": g,
            }
        )
        t3 = (g.get("module3_shortage") or "").strip()
        if t3:
            shortage_snippets.append(t3)
        t4 = (g.get("module4_suggest") or "").strip()
        if t4:
            shortage_snippets.append(t4)
        for name in _capability_items_for_session(g):
            shortage_counter[name] += 1

    ki_rows = await db.browse_knowledge("", day_from, day_to, None, None, limit=300)
    theme_counter: Counter[str] = Counter()
    for it in ki_rows:
        cat = it.get("category") or ""
        if cat:
            theme_counter[cat] += 1
        for tag in it.get("topic_tags") or []:
            if tag:
                theme_counter[str(tag)] += 1
    knowledge_themes = [f"{k}({v})" for k, v in theme_counter.most_common(25)]

    blob = _build_context_blob(sessions, knowledge_themes, shortage_snippets)
    shortage_lines = [f"{t}: {c}次" for t, c in shortage_counter.most_common(20)]
    blob += "\n\n【短板能力累计频次（供 capability_items 参考，勿使用工作标签）】"
    blob += "\n" + ("\n".join(shortage_lines) if shortage_lines else "无")

    llm_out = await _chat_report(blob)
    capability_stats = _merge_capability_stats(shortage_counter, llm_out.get("capability_items") or [])
    work_summary = llm_out.get("work_summary", "")
    knowledge_overview = llm_out.get("knowledge_overview", "")
    capability_focus = llm_out.get("capability_focus", "")

    return {
        "day_from": day_from,
        "day_to": day_to,
        "session_count": len(sessions),
        "session_days": [s["day"] for s in sessions],
        "work_summary": work_summary,
        "knowledge_overview": knowledge_overview,
        "capability_focus": capability_focus,
        "capability_stats": capability_stats,
        "shortage_stats": [{"name": t, "count": c} for t, c in shortage_counter.most_common(20)],
        "export_text": _build_export_text(
            day_from,
            day_to,
            len(sessions),
            work_summary,
            knowledge_overview,
            capability_focus,
            capability_stats,
        ),
    }
