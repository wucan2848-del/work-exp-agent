"""将用户输入拆成带编号的分段（知识点存储单元），供模型引用与前端/Word 跳转。"""

from __future__ import annotations

import re
from typing import Any


def build_source_segments(user_text: str) -> list[dict[str, Any]]:
    """纯文本：按空行（双换行）拆成单元；段内单换行保留。"""
    text = (user_text or "").replace("\r\n", "\n").strip()
    if not text:
        return []

    # 去掉文件头标记行，单独保留 label
    label = ""
    m = re.match(r"^【上传文件：([^】]+)】\s*\n?", text)
    body = text
    if m:
        label = m.group(1).strip()
        body = text[m.end() :].strip()

    raw_parts = re.split(r"\n\s*\n+", body)
    segments: list[dict[str, Any]] = []
    for part in raw_parts:
        part = part.strip()
        if not part:
            continue
        segments.append(
            {
                "index": len(segments) + 1,
                "label": label,
                "text": part,
                "images": [],
            }
        )
    return segments


def reindex_segments(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for i, s in enumerate(segments, start=1):
        s["index"] = i
        s.setdefault("images", [])
    return segments


def attach_image_urls(segments: list[dict[str, Any]], session_id: str) -> None:
    from app.services.storage_layout import media_url

    for s in segments:
        for img in s.get("images") or []:
            fname = img.get("file") or img.get("name")
            if fname:
                img["url"] = media_url(session_id, fname)


def format_segments_for_prompt(segments: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for s in segments:
        head = f"[S{s['index']}]"
        if s.get("label"):
            head += f"（文件：{s['label']}）"
        body = s.get("text") or ""
        if s.get("images"):
            body += "\n（本段含 " + str(len(s["images"])) + " 张图片，见原文附录）"
        lines.append(f"{head}\n{body}")
    return "\n\n".join(lines)


def segment_by_index(segments: list[dict[str, Any]], index: int | None) -> dict[str, Any] | None:
    if index is None:
        return None
    for s in segments:
        if s["index"] == index:
            return s
    return None
