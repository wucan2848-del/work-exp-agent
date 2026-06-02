from typing import Any

from app.services.knowledge_expand import expand_knowledge_from_segments
from app.services.source_segments import segment_by_index


def _item_str(x: Any) -> str:
    if isinstance(x, dict):
        if x.get("text"):
            return str(x.get("text")).strip()
        parts = [str(x.get(k, "")).strip() for k in ("rule", "direction", "title", "description", "example", "suggestion")]
        parts = [p for p in parts if p]
        return "：".join(parts) if parts else str(x)
    return str(x).strip()


def _normalize_knowledge_item(x: Any, segments: list[dict[str, Any]]) -> dict[str, Any]:
    if isinstance(x, str):
        text = x.strip()
        return {
            "text": text,
            "source_index": None,
            "source_quote": "",
            "knowledge_type": "",
            "industry": "",
            "job_role": "",
            "topic_tags": [],
        }
    if not isinstance(x, dict):
        return {
            "text": _item_str(x),
            "source_index": None,
            "source_quote": "",
            "knowledge_type": "",
            "industry": "",
            "job_role": "",
            "topic_tags": [],
        }

    text = str(x.get("text") or _item_str(x) or "").strip()
    idx = x.get("source_index")
    try:
        idx = int(idx) if idx is not None else None
    except (TypeError, ValueError):
        idx = None
    quote = str(x.get("source_quote") or "").strip()

    seg = segment_by_index(segments, idx)
    if seg and not quote:
        quote = seg["text"][:300]
    if quote and idx is None:
        for s in segments:
            if quote in s["text"] or s["text"] in quote:
                idx = s["index"]
                seg = s
                break
    if seg and quote and quote not in seg["text"]:
        # 尽量截取包含关系
        for line in seg["text"].split("\n"):
            line = line.strip()
            if line and (quote in line or line in quote):
                quote = line
                break

    topic_tags = x.get("topic_tags") if isinstance(x.get("topic_tags"), list) else []
    topic_tags = [str(t).strip() for t in topic_tags if str(t).strip()]
    return {
        "text": text,
        "source_index": idx,
        "source_quote": quote,
        "knowledge_type": str(x.get("knowledge_type") or "").strip(),
        "industry": str(x.get("industry") or "").strip(),
        "job_role": str(x.get("job_role") or "").strip(),
        "topic_tags": topic_tags,
    }


def _list_knowledge(v: Any, segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if v is None:
        return []
    if isinstance(v, list):
        return [_normalize_knowledge_item(x, segments) for x in v if _normalize_knowledge_item(x, segments).get("text")]
    if isinstance(v, str) and v.strip():
        return [_normalize_knowledge_item(v, segments)]
    return []


def _tags_array(sj: dict[str, Any]) -> list[str]:
    t = sj.get("tags")
    if isinstance(t, list):
        return [str(x).strip() for x in t if str(x).strip()]
    if isinstance(t, str) and t.strip():
        return [x.strip() for x in t.replace("，", ",").replace("、", ",").split(",") if x.strip()]
    return []


KNOWLEDGE_CATEGORIES: dict[str, str] = {
    "business_rules": "业务规则层",
    "optimization_methods": "优化方法层",
    "evaluation": "效果评估层",
    "communication": "沟通技巧层",
}


def normalize_agent_output(
    raw: dict[str, Any],
    segments: list[dict[str, Any]] | None = None,
    default_industry: str = "",
    default_job_role: str = "",
) -> dict[str, Any]:
    segments = segments or []
    k = raw.get("knowledge") if isinstance(raw.get("knowledge"), dict) else {}
    knowledge: dict[str, list[dict[str, Any]]] = {}
    for key, label in KNOWLEDGE_CATEGORIES.items():
        items = _list_knowledge(k.get(key), segments)
        for it in items:
            if not it.get("knowledge_type"):
                it["knowledge_type"] = label
            if not it.get("job_role") and default_job_role:
                it["job_role"] = default_job_role
            if not it.get("industry") and default_industry:
                it["industry"] = default_industry
        knowledge[key] = items

    knowledge = expand_knowledge_from_segments(knowledge, segments)

    g = raw.get("growth_review") if isinstance(raw.get("growth_review"), dict) else {}
    sj = g.get("structured_json") if isinstance(g.get("structured_json"), dict) else {}
    structured_json = {
        "refine": str(sj.get("refine") or g.get("module1_today_refine") or "").strip(),
        "summary": str(sj.get("summary") or g.get("module2_summary") or "").strip(),
        "shortage": str(sj.get("shortage") or g.get("module3_shortage") or "").strip(),
        "suggest": str(sj.get("suggest") or g.get("module4_suggest") or "").strip(),
        "tags": _tags_array(sj),
    }

    growth_review = {
        "module1_today_refine": str(g.get("module1_today_refine") or structured_json["refine"] or "").strip(),
        "module2_summary": str(g.get("module2_summary") or structured_json["summary"] or "").strip(),
        "module3_shortage": str(g.get("module3_shortage") or structured_json["shortage"] or "").strip(),
        "module4_suggest": str(g.get("module4_suggest") or structured_json["suggest"] or "").strip(),
        "module5_tags": str(g.get("module5_tags") or "、".join(structured_json["tags"]) or "").strip(),
        "structured_json": structured_json,
    }

    o = raw.get("optimization") if isinstance(raw.get("optimization"), dict) else {}
    biz: list[dict[str, str]] = []
    for row in o.get("business_supplements") or []:
        if isinstance(row, dict):
            biz.append(
                {
                    "direction": str(row.get("direction") or "").strip(),
                    "example": str(row.get("example") or "").strip(),
                }
            )
    gen: list[dict[str, str]] = []
    for row in o.get("general_skills") or []:
        if isinstance(row, dict):
            gen.append(
                {
                    "area": str(row.get("area") or "").strip(),
                    "suggestion": str(row.get("suggestion") or "").strip(),
                    "example": str(row.get("example") or "").strip(),
                }
            )

    return {
        "knowledge": knowledge,
        "growth_review": growth_review,
        "optimization": {"business_supplements": biz, "general_skills": gen},
    }
