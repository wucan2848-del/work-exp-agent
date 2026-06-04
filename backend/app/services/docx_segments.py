"""从 Word 按空行拆成知识点单元，并提取段内图片。"""

from __future__ import annotations

import io
import re
from pathlib import Path
from typing import Any

from docx import Document as DocxDocument
from docx.oxml.ns import qn

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
A_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def _paragraph_has_image(paragraph) -> bool:
    el = paragraph._element
    return bool(el.findall(f".//{{{W_NS}}}drawing") or el.findall(f".//{{{W_NS}}}pict"))


def _extract_paragraph_images(paragraph, doc: DocxDocument, media_dir: Path, counter: list[int]) -> list[dict[str, Any]]:
    images: list[dict[str, Any]] = []
    media_dir.mkdir(parents=True, exist_ok=True)
    for blip in paragraph._element.findall(f".//{{{A_NS}}}blip"):
        embed = blip.get(qn("r:embed"))
        if not embed:
            continue
        try:
            part = doc.part.related_parts[embed]
        except KeyError:
            continue
        counter[0] += 1
        ext = part.content_type.split("/")[-1].replace("jpeg", "jpg")
        if ext not in ("png", "jpg", "gif", "bmp", "webp"):
            ext = "png"
        fname = f"img_{counter[0]:03d}.{ext}"
        out = media_dir / fname
        out.write_bytes(part.blob)
        images.append({"file": fname, "name": fname})
    return images


def extract_segments_from_docx_bytes(
    data: bytes,
    media_dir: Path | None = None,
    label: str = "",
) -> list[dict[str, Any]]:
    doc = DocxDocument(io.BytesIO(data))
    media_dir = media_dir or Path("_tmp_media")
    img_counter = [0]

    # 按段落遍历，空行（且无图）作为单元分隔
    units: list[list[Any]] = []
    current: list[Any] = []

    for para in doc.paragraphs:
        text = para.text.strip()
        has_img = _paragraph_has_image(para)
        if not text and not has_img:
            if current:
                units.append(current)
                current = []
            continue
        current.append((para, text, has_img))

    if current:
        units.append(current)

    segments: list[dict[str, Any]] = []
    for unit in units:
        lines: list[str] = []
        images: list[dict[str, Any]] = []
        for para, text, has_img in unit:
            if text:
                lines.append(text)
            if has_img:
                images.extend(_extract_paragraph_images(para, doc, media_dir, img_counter))
        if not lines and not images:
            continue
        segments.append(
            {
                "text": "\n".join(lines),
                "images": images,
                "label": label,
            }
        )

    # 仅含图片、无文字的单元并入上一段（常见：图在段首/段尾）
    merged: list[dict[str, Any]] = []
    for s in segments:
        if not (s.get("text") or "").strip() and s.get("images"):
            if merged:
                merged[-1]["images"] = (merged[-1].get("images") or []) + s["images"]
                continue
        merged.append(s)

    for i, s in enumerate(merged, start=1):
        s["index"] = i

    from app.services.source_segments import refine_segments

    return refine_segments(merged)


def extract_segments_from_docx_path(path: Path, media_dir: Path | None = None) -> list[dict[str, Any]]:
    return extract_segments_from_docx_bytes(path.read_bytes(), media_dir, label=path.name)
