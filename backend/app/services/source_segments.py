"""将用户输入拆成带编号的分段（知识点存储单元），供模型引用与前端/Word 跳转。"""

from __future__ import annotations

import re
from typing import Any

# 单段超过此长度时尝试按行/句再拆
_MAX_SEGMENT_CHARS = 360
_MIN_LINE_CHARS = 10


def _split_long_text(text: str, label: str, images: list[dict[str, Any]]) -> list[dict[str, Any]]:
    text = (text or "").strip()
    if not text or len(text) <= _MAX_SEGMENT_CHARS:
        return [{"text": text, "label": label, "images": images}] if text else []

    lines = [ln.strip() for ln in text.split("\n") if ln.strip()]
    if len(lines) >= 2 and sum(1 for ln in lines if len(ln) >= _MIN_LINE_CHARS) >= 2:
        return [
            {"text": ln, "label": label, "images": images if i == 0 else []}
            for i, ln in enumerate(lines)
            if len(ln) >= _MIN_LINE_CHARS
        ]

    parts = re.split(r"(?<=[。！？；])\s*", text)
    parts = [p.strip() for p in parts if p.strip() and len(p.strip()) >= _MIN_LINE_CHARS]
    if len(parts) >= 2:
        chunks: list[str] = []
        buf = ""
        for p in parts:
            if len(buf) + len(p) <= _MAX_SEGMENT_CHARS:
                buf = (buf + p) if not buf else buf + p
            else:
                if buf:
                    chunks.append(buf)
                buf = p
        if buf:
            chunks.append(buf)
        if len(chunks) >= 2:
            return [
                {"text": c, "label": label, "images": images if i == 0 else []}
                for i, c in enumerate(chunks)
            ]

    return [{"text": text, "label": label, "images": images}]


def refine_segments(segments: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """把过长段落拆成更细单元，便于一条知识点对应一小段原文。"""
    refined: list[dict[str, Any]] = []
    for s in segments or []:
        refined.extend(
            _split_long_text(
                s.get("text") or "",
                s.get("label") or "",
                list(s.get("images") or []),
            )
        )
    return reindex_segments(refined)


def build_source_segments(user_text: str) -> list[dict[str, Any]]:
    """纯文本：按空行（双换行）拆成单元；过长段再按行/句细分。"""
    text = (user_text or "").replace("\r\n", "\n").strip()
    if not text:
        return []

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
    return refine_segments(segments)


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


def find_segment_for_quote(
    segments: list[dict[str, Any]],
    source_index: int | None,
    quote: str,
) -> int | None:
    """按摘录在分段中定位最匹配的 [Sx]（用于旧数据或未更新的 source_index）。"""
    q = (quote or "").strip()
    if not q or not segments:
        return source_index
    for s in segments:
        if q in (s.get("text") or ""):
            return s["index"]
    head = q[: min(24, len(q))]
    if len(head) >= 8:
        for s in segments:
            if head in (s.get("text") or ""):
                return s["index"]
    return source_index
