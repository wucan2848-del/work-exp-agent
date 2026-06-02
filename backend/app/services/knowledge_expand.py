"""从密集原文（多案例/多条「警示」）补拆知识点，避免模型只保留最后一条。"""

from __future__ import annotations

import re
from typing import Any

CATEGORY_LABELS: dict[str, str] = {
    "business_rules": "业务规则层",
    "optimization_methods": "优化方法层",
    "evaluation": "效果评估层",
    "communication": "沟通技巧层",
}

# 每条警示至少对应一条知识点
_WARNING_RE = re.compile(r"警示[：:]\s*(.+?)(?=\s*警示[：:]|$)", re.DOTALL)
# 行内警示
_WARNING_LINE_RE = re.compile(r"^警示[：:]\s*(.+)$", re.MULTILINE)

_CLIENT_HINT_RE = re.compile(
    r"(五粮液|玉泽|杜蕾斯|宝宝馋了|国企|SOE|美妆|语料|叙事|比稿|打分表|客户画像)",
    re.I,
)


def _guess_category(warning_text: str, context: str) -> str:
    blob = (warning_text + " " + context).lower()
    if any(k in blob for k in ("叙事", "故事", "创意", "杜蕾斯", "画像")):
        return "communication"
    if any(k in blob for k in ("方法论", "落地", "语料", "优化", "诊断")):
        return "optimization_methods"
    if any(k in blob for k in ("打分", "国企", "比稿", "得分", "五粮液")):
        return "business_rules"
    if any(k in blob for k in ("评估", "效果", "指标")):
        return "evaluation"
    return "optimization_methods"


def _context_before(text: str, pos: int, max_lines: int = 3) -> str:
    before = text[:pos]
    lines = [ln.strip() for ln in before.split("\n") if ln.strip()]
    return "\n".join(lines[-max_lines:])


def _build_item_text(warning: str, context: str) -> str:
    warning = warning.strip().rstrip("。") + "。"
    ctx = context.strip()
    client = ""
    for name in ("五粮液", "玉泽", "杜蕾斯", "宝宝馋了"):
        if name in ctx:
            client = name
            break
    if client and client not in warning:
        return f"{warning}（案例：{client}）"
    if "失败" in ctx or "比稿" in ctx:
        if "失败案例" not in warning and "复盘" not in warning:
            return f"失败案例复盘：{warning}"
    return warning


def _similar(a: str, b: str) -> bool:
    a, b = a.strip(), b.strip()
    if not a or not b:
        return False
    if a in b or b in a:
        return True
    return len(set(a) & set(b)) / max(len(set(a)), 1) > 0.55


def _extract_warning_items_from_segment(seg: dict[str, Any]) -> list[dict[str, Any]]:
    text = (seg.get("text") or "").strip()
    if not text or "警示" not in text:
        return []

    found: list[tuple[str, str, str]] = []  # warning, context, quote line

    for m in _WARNING_LINE_RE.finditer(text):
        w = m.group(1).strip()
        ctx = _context_before(text, m.start())
        line_start = text.rfind("\n", 0, m.start()) + 1
        line_end = text.find("\n", m.end())
        quote_line = text[line_start : line_end if line_end != -1 else m.end()].strip()
        if w:
            found.append((w, ctx, quote_line or w[:120]))

    if len(found) < 2:
        for m in _WARNING_RE.finditer(text):
            w = m.group(1).strip()
            if not w or len(w) < 4:
                continue
            ctx = _context_before(text, m.start())
            found.append((w, ctx, w[:150]))

    items: list[dict[str, Any]] = []
    seen_text: set[str] = set()
    for w, ctx, quote in found:
        body = _build_item_text(w, ctx)
        if body in seen_text:
            continue
        seen_text.add(body)
        cat = _guess_category(w, ctx)
        items.append(
            {
                "text": body,
                "source_index": seg.get("index"),
                "source_quote": quote[:300],
                "knowledge_type": CATEGORY_LABELS.get(cat, cat),
                "industry": "",
                "job_role": "",
                "topic_tags": ["失败案例复盘"],
                "category": cat,
            }
        )
    return items


def _existing_covers_segment(
    items: list[dict[str, Any]], seg_index: int | None, seg_text: str
) -> int:
    """该分段已被模型覆盖的「警示」条数（粗估）。"""
    if seg_index is None:
        return 0
    n = 0
    for it in items:
        if it.get("source_index") != seg_index:
            continue
        q = (it.get("source_quote") or "") + (it.get("text") or "")
        if "警示" in q or any(_similar(it.get("text", ""), line) for line in seg_text.split("\n") if "警示" in line):
            n += 1
    return n


def expand_knowledge_from_segments(
    knowledge: dict[str, list[dict[str, Any]]],
    segments: list[dict[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """
    对含多条「警示」的分段：若模型产出条数明显不足，按警示逐条补入知识库。
    不删除模型已有条目，只追加缺失的。
    """
    out = {k: list(v) for k, v in knowledge.items()}
    all_items = [it for arr in out.values() for it in arr]

    for seg in segments:
        text = (seg.get("text") or "")
        if text.count("警示") < 2:
            continue
        idx = seg.get("index")
        warning_count = len(_WARNING_LINE_RE.findall(text)) + len(_WARNING_RE.findall(text))
        warning_count = max(text.count("警示："), text.count("警示:"))
        covered = _existing_covers_segment(all_items, idx, text)
        if covered >= warning_count:
            continue

        extras = _extract_warning_items_from_segment(seg)
        for ex in extras:
            cat = ex.pop("category", "optimization_methods")
            if cat not in out:
                cat = "optimization_methods"
            dup = False
            for existing in out[cat]:
                if _similar(existing.get("text", ""), ex["text"]):
                    dup = True
                    break
                if existing.get("source_index") == ex.get("source_index") and _similar(
                    existing.get("source_quote", ""), ex.get("source_quote", "")
                ):
                    dup = True
                    break
            if not dup:
                out[cat].append(ex)
                all_items.append(ex)

    return out
