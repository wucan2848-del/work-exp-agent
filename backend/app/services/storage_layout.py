"""E 盘数据目录布局：按「知识分层 + 沉淀批次」组织，不按每个上传文件建顶层文件夹。"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from app.config import settings
from app.services.normalize import KNOWLEDGE_CATEGORIES

# 向量库集合名：每层一个库，全量上传的业务知识点都进对应层
LAYER_COLLECTION_PREFIX = "kb_layer_"

# 90 天内视为「短期」，其余为「长期」（可在检索时筛选 pool=short|long）
SHORT_TERM_DAYS = 90


def media_rel(session_id: str) -> str:
    return f"media/{session_id}"


def generated_rel(session_id: str) -> str:
    return f"generated/{session_id}"


def media_path(session_id: str) -> Path:
    p = settings.data_dir / media_rel(session_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


def generated_path(session_id: str) -> Path:
    p = settings.data_dir / generated_rel(session_id)
    p.mkdir(parents=True, exist_ok=True)
    return p


def layer_collection(category: str) -> str:
    if category not in KNOWLEDGE_CATEGORIES:
        return f"{LAYER_COLLECTION_PREFIX}unknown"
    return f"{LAYER_COLLECTION_PREFIX}{category}"


def personal_collection() -> str:
    return f"{LAYER_COLLECTION_PREFIX}personal"


def all_layer_collections() -> list[str]:
    return [layer_collection(c) for c in KNOWLEDGE_CATEGORIES] + [personal_collection()]


def retention_pool(day_str: str) -> str:
    try:
        d = date.fromisoformat((day_str or "")[:10])
    except ValueError:
        return "long"
    if d >= date.today() - timedelta(days=SHORT_TERM_DAYS):
        return "short"
    return "long"


def media_url(session_id: str, filename: str) -> str:
    return f"/api/media/{session_id}/{filename}"
