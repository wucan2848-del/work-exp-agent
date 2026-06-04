"""生成知识点与复盘 Word 文档。"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Inches, Pt, RGBColor
from docx.text.paragraph import Paragraph

from app.services.docx_links import add_bookmark, add_internal_hyperlink

FONT_NAME = "微软雅黑"
COLOR_TITLE = RGBColor(0x1D, 0x4E, 0xD8)
COLOR_HEAD = RGBColor(0x0F, 0x76, 0x6E)
COLOR_MUTED = RGBColor(0x64, 0x74, 0x8B)
COLOR_BODY = RGBColor(0x1E, 0x29, 0x3B)


def _set_run_font(
    run,
    *,
    name: str = FONT_NAME,
    size_pt: float = 11,
    bold: bool = False,
    italic: bool = False,
    color: RGBColor | None = None,
) -> None:
    run.font.name = name
    run.font.size = Pt(size_pt)
    run.bold = bold
    run.italic = italic
    if color is not None:
        run.font.color.rgb = color
    r_pr = run._element.get_or_add_rPr()
    for tag in ("w:rFonts",):
        old = r_pr.find(qn(tag))
        if old is not None:
            r_pr.remove(old)
    r_fonts = OxmlElement("w:rFonts")
    r_fonts.set(qn("w:ascii"), name)
    r_fonts.set(qn("w:hAnsi"), name)
    r_fonts.set(qn("w:eastAsia"), name)
    r_fonts.set(qn("w:cs"), name)
    r_pr.insert(0, r_fonts)


def _style_paragraph_fonts(paragraph: Paragraph, **kwargs) -> None:
    for run in paragraph.runs:
        _set_run_font(run, **kwargs)


def _shade_paragraph(paragraph: Paragraph, fill: str = "F8FAFC") -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill)
    p_pr.append(shd)


def _left_border(paragraph: Paragraph, color: str = "2563EB", width: int = 10) -> None:
    p_pr = paragraph._p.get_or_add_pPr()
    p_bdr = OxmlElement("w:pBdr")
    left = OxmlElement("w:left")
    left.set(qn("w:val"), "single")
    left.set(qn("w:sz"), str(width))
    left.set(qn("w:space"), "6")
    left.set(qn("w:color"), color)
    p_bdr.append(left)
    p_pr.append(p_bdr)


def _setup_page(doc: Document) -> None:
    for section in doc.sections:
        section.top_margin = Cm(2)
        section.bottom_margin = Cm(2)
        section.left_margin = Cm(2.4)
        section.right_margin = Cm(2.4)
    normal = doc.styles["Normal"]
    normal.font.name = FONT_NAME
    normal.font.size = Pt(11)
    normal.paragraph_format.line_spacing = 1.35
    normal.paragraph_format.space_after = Pt(4)


def chinese_date(d: date) -> str:
    return f"{d.year}年{d.month:02d}月{d.day:02d}日"


def _bookmark_name(index: int) -> str:
    return f"src_{index}"


def _add_doc_title(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_before = Pt(0)
    p.paragraph_format.space_after = Pt(14)
    run = p.add_run(text)
    _set_run_font(run, size_pt=22, bold=True, color=COLOR_TITLE)


def _add_meta_block(doc: Document, d: date, company: str, job_title: str) -> None:
    box = doc.add_paragraph()
    box.paragraph_format.space_after = Pt(10)
    _shade_paragraph(box, "EFF6FF")
    meta = [
        ("日期", chinese_date(d)),
        ("公司", company or "—"),
        ("岗位", job_title or "—"),
    ]
    for i, (label, value) in enumerate(meta):
        if i:
            box.add_run("    ")
        lr = box.add_run(f"{label}：")
        _set_run_font(lr, size_pt=10, color=COLOR_MUTED)
        vr = box.add_run(value)
        _set_run_font(vr, size_pt=10, bold=True, color=COLOR_BODY)


def _add_hint(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_after = Pt(14)
    run = p.add_run(text)
    _set_run_font(run, size_pt=9, italic=True, color=COLOR_MUTED)


def _add_section_heading(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(16)
    p.paragraph_format.space_after = Pt(8)
    run = p.add_run(text)
    _set_run_font(run, size_pt=14, bold=True, color=COLOR_HEAD)


def _add_sub_heading(doc: Document, text: str) -> None:
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(6)
    run = p.add_run(text)
    _set_run_font(run, size_pt=12, bold=True, color=COLOR_TITLE)


def _render_knowledge_item(doc: Document, i: int, item: dict[str, Any]) -> None:
    text = (item.get("text") or "").strip()
    idx = item.get("source_index")
    quote = (item.get("source_quote") or "").strip()

    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(10)
    p.paragraph_format.space_after = Pt(4)
    p.paragraph_format.line_spacing = 1.4
    num = p.add_run(f"{i}. ")
    _set_run_font(num, size_pt=12, bold=True, color=COLOR_TITLE)
    body = p.add_run(text)
    _set_run_font(body, size_pt=12, color=COLOR_BODY)

    if not idx and not quote:
        return

    ref = doc.add_paragraph()
    ref.paragraph_format.left_indent = Cm(0.5)
    ref.paragraph_format.space_before = Pt(2)
    ref.paragraph_format.space_after = Pt(4)
    label = ref.add_run("出处 ")
    _set_run_font(label, size_pt=9, color=COLOR_MUTED)
    if idx:
        add_internal_hyperlink(ref, f"跳转原文 [S{idx}]", _bookmark_name(idx))

    if quote:
        qp = doc.add_paragraph()
        qp.paragraph_format.left_indent = Cm(0.5)
        qp.paragraph_format.space_after = Pt(12)
        qp.paragraph_format.line_spacing = 1.35
        _shade_paragraph(qp, "F8FAFC")
        _left_border(qp, "93C5FD", width=8)
        qr = qp.add_run(f"「{quote}」")
        _set_run_font(qr, size_pt=10, color=COLOR_MUTED)


def _append_source_appendix(
    doc: Document,
    segments: list[dict[str, Any]],
    export_dir: Path | None = None,
    start_id: int = 1000,
) -> int:
    doc.add_page_break()
    _add_section_heading(doc, "附录：输入原文")
    _add_hint(doc, "点击正文中的蓝色链接可跳转到对应分段。")

    bid = start_id
    for s in segments:
        idx = s["index"]
        head = doc.add_paragraph()
        head.paragraph_format.space_before = Pt(12)
        head.paragraph_format.space_after = Pt(4)
        title = f"[S{idx}]"
        if s.get("label"):
            title += f"  ·  {s['label']}"
        hr = head.add_run(title)
        _set_run_font(hr, size_pt=11, bold=True, color=COLOR_HEAD)

        body = doc.add_paragraph()
        body.paragraph_format.line_spacing = 1.4
        body.paragraph_format.space_after = Pt(8)
        _shade_paragraph(body, "FAFBFF")
        add_bookmark(body, _bookmark_name(idx), bid)
        br = body.add_run(s.get("text") or "")
        _set_run_font(br, size_pt=10, color=COLOR_BODY)
        bid += 1

        if export_dir and s.get("images"):
            for img in s["images"]:
                fname = img.get("file") or img.get("name")
                if not fname:
                    continue
                img_path = export_dir / fname
                if not img_path.is_file():
                    img_path = export_dir / "media" / fname
                if img_path.is_file():
                    try:
                        cap = doc.add_paragraph("附图")
                        _style_paragraph_fonts(cap, size_pt=9, color=COLOR_MUTED)
                        doc.add_picture(str(img_path), width=Inches(5.0))
                    except Exception:
                        doc.add_paragraph(f"（图片：{fname}）")
    return bid


def _add_review_module(doc: Document, title: str, body: str) -> None:
    hp = doc.add_paragraph()
    hp.paragraph_format.space_before = Pt(14)
    hp.paragraph_format.space_after = Pt(6)
    hr = hp.add_run(title)
    _set_run_font(hr, size_pt=13, bold=True, color=COLOR_HEAD)

    bp = doc.add_paragraph(body or "—")
    bp.paragraph_format.line_spacing = 1.45
    bp.paragraph_format.space_after = Pt(4)
    bp.paragraph_format.left_indent = Cm(0.2)
    bp.paragraph_format.right_indent = Cm(0.2)
    _shade_paragraph(bp, "FAFBFF")
    _left_border(bp, "2563EB", width=8)
    _style_paragraph_fonts(bp, size_pt=11, color=COLOR_BODY)


def build_knowledge_doc(
    payload: dict[str, Any],
    company: str,
    job_title: str,
    d: date,
    source_segments: list[dict[str, Any]] | None = None,
    export_dir: Path | None = None,
) -> Document:
    doc = Document()
    _setup_page(doc)
    _add_doc_title(doc, "当日知识点沉淀")
    _add_meta_block(doc, d, company, job_title)
    _add_hint(doc, "每条知识点下方蓝色链接可在 Word 中 Ctrl+点击，跳至附录对应原文。")

    k = payload.get("knowledge") or {}
    sections = [
        ("一、业务规则层", k.get("business_rules") or []),
        ("二、优化方法层", k.get("optimization_methods") or []),
        ("三、效果评估层", k.get("evaluation") or []),
        ("四、沟通技巧层", k.get("communication") or []),
    ]
    for heading, items in sections:
        _add_section_heading(doc, heading)
        if not items:
            empty = doc.add_paragraph("（本层暂无萃取条目）")
            _style_paragraph_fonts(empty, size_pt=10, italic=True, color=COLOR_MUTED)
            continue
        for i, item in enumerate(items, 1):
            if isinstance(item, str):
                item = {"text": item, "source_index": None, "source_quote": ""}
            _render_knowledge_item(doc, i, item)

    if source_segments:
        _append_source_appendix(doc, source_segments, export_dir=export_dir)
    return doc


def build_review_doc(payload: dict[str, Any], company: str, job_title: str, d: date) -> Document:
    doc = Document()
    _setup_page(doc)
    _add_doc_title(doc, "职场工作复盘")
    _add_meta_block(doc, d, company, job_title)

    g = payload.get("growth_review") or {}
    _add_review_module(doc, "1. 今日工作精炼提炼", g.get("module1_today_refine") or "")
    _add_review_module(doc, "2. 当日复盘 & 核心收获", g.get("module2_summary") or "")
    _add_review_module(doc, "3. 能力短板 & 待提升拆解", g.get("module3_shortage") or "")
    _add_review_module(doc, "4. 下一步优化 & 落地建议", g.get("module4_suggest") or "")

    _add_sub_heading(doc, "5. 能力标签")
    tags = (g.get("module5_tags") or "—").strip()
    tp = doc.add_paragraph(tags)
    tp.paragraph_format.space_after = Pt(12)
    _shade_paragraph(tp, "ECFDF5")
    _style_paragraph_fonts(tp, size_pt=11, bold=True, color=COLOR_HEAD)

    opt = payload.get("optimization") or {}
    _add_section_heading(doc, "工作优化 & 能力提升建议")
    _add_sub_heading(doc, "一、业务知识补充")
    for i, row in enumerate(opt.get("business_supplements") or [], 1):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(2)
        t = p.add_run(f"{i}. {row.get('direction', '')}")
        _set_run_font(t, size_pt=11, bold=True, color=COLOR_BODY)
        ex = doc.add_paragraph(f"落地举例：{row.get('example', '')}")
        ex.paragraph_format.left_indent = Cm(0.5)
        ex.paragraph_format.space_after = Pt(8)
        _style_paragraph_fonts(ex, size_pt=10, color=COLOR_MUTED)

    _add_sub_heading(doc, "二、通用能力提升")
    for i, row in enumerate(opt.get("general_skills") or [], 1):
        p = doc.add_paragraph()
        p.paragraph_format.space_before = Pt(8)
        p.paragraph_format.space_after = Pt(2)
        t = p.add_run(f"{i}. {row.get('area', '')}")
        _set_run_font(t, size_pt=11, bold=True, color=COLOR_BODY)
        sug = doc.add_paragraph(f"建议：{row.get('suggestion', '')}")
        sug.paragraph_format.left_indent = Cm(0.5)
        _style_paragraph_fonts(sug, size_pt=10, color=COLOR_BODY)
        ex = doc.add_paragraph(f"落地举例：{row.get('example', '')}")
        ex.paragraph_format.left_indent = Cm(0.5)
        ex.paragraph_format.space_after = Pt(8)
        _style_paragraph_fonts(ex, size_pt=10, color=COLOR_MUTED)

    sj = g.get("structured_json") or {}
    if sj:
        doc.add_page_break()
        _add_sub_heading(doc, "附录：结构化 JSON")
        jp = doc.add_paragraph(json.dumps(sj, ensure_ascii=False, indent=2))
        jp.paragraph_format.line_spacing = 1.2
        _shade_paragraph(jp, "F1F5F9")
        _style_paragraph_fonts(jp, size_pt=9, color=COLOR_MUTED)

    return doc


def save_docs(
    export_dir: Path,
    payload: dict[str, Any],
    company: str,
    job_title: str,
    d: date,
    source_segments: list[dict[str, Any]] | None = None,
    media_dir: Path | None = None,
) -> tuple[str, str]:
    export_dir.mkdir(parents=True, exist_ok=True)
    suf = chinese_date(d)
    fn1 = f"当日知识点沉淀_{suf}.docx"
    fn2 = f"职场工作复盘_{suf}.docx"
    p1 = export_dir / fn1
    p2 = export_dir / fn2
    img_root = media_dir or export_dir
    build_knowledge_doc(payload, company, job_title, d, source_segments, img_root).save(str(p1))
    build_review_doc(payload, company, job_title, d).save(str(p2))
    return fn1, fn2
