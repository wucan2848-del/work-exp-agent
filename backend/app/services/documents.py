import json
from datetime import date
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Inches, Pt

from app.services.docx_links import add_bookmark, add_internal_hyperlink


def _set_doc_style(doc: Document) -> None:
    style = doc.styles["Normal"]
    style.font.name = "微软雅黑"
    style.font.size = Pt(11)


def chinese_date(d: date) -> str:
    return f"{d.year}年{d.month:02d}月{d.day:02d}日"


def _bookmark_name(index: int) -> str:
    return f"src_{index}"


def _render_knowledge_item(doc: Document, i: int, item: dict[str, Any]) -> None:
    text = item.get("text") or ""
    p = doc.add_paragraph()
    p.add_run(f"{i}. {text}")

    idx = item.get("source_index")
    quote = (item.get("source_quote") or "").strip()
    if idx:
        ref = doc.add_paragraph()
        ref.add_run("   出处：")
        add_internal_hyperlink(ref, f"跳转原文 [S{idx}]", _bookmark_name(idx))
        if quote:
            ref.add_run(f"　「{quote}」")


def _append_source_appendix(
    doc: Document,
    segments: list[dict[str, Any]],
    export_dir: Path | None = None,
    start_id: int = 1000,
) -> int:
    doc.add_page_break()
    doc.add_heading("附录：输入原文（点击文中链接可跳转到对应单元）", level=1)
    bid = start_id
    for s in segments:
        idx = s["index"]
        head = f"[S{idx}]"
        if s.get("label"):
            head += f" 文件：{s['label']}"
        para = doc.add_paragraph()
        para.add_run(head + "\n")
        body = doc.add_paragraph()
        add_bookmark(body, _bookmark_name(idx), bid)
        body.add_run(s.get("text") or "")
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
                        doc.add_paragraph("附图：")
                        doc.add_picture(str(img_path), width=Inches(5.0))
                    except Exception:
                        doc.add_paragraph(f"（图片：{fname}）")
    return bid


def build_knowledge_doc(
    payload: dict[str, Any],
    company: str,
    job_title: str,
    d: date,
    source_segments: list[dict[str, Any]] | None = None,
    export_dir: Path | None = None,
) -> Document:
    doc = Document()
    _set_doc_style(doc)
    title = doc.add_heading("当日知识点沉淀", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"日期：{chinese_date(d)}")
    doc.add_paragraph(f"公司：{company or '—'}　岗位：{job_title or '—'}")
    doc.add_paragraph("说明：每条知识点下方的蓝色「跳转原文 [Sx]」可在 Word 中 Ctrl+点击，跳到附录对应原文。")
    doc.add_paragraph("")

    k = payload.get("knowledge") or {}
    sections = [
        ("一、业务规则层", k.get("business_rules") or []),
        ("二、优化方法层", k.get("optimization_methods") or []),
        ("三、效果评估层", k.get("evaluation") or []),
        ("四、沟通技巧层", k.get("communication") or []),
    ]
    for heading, items in sections:
        doc.add_heading(heading, level=1)
        if not items:
            doc.add_paragraph("（本层暂无萃取条目）")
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
    _set_doc_style(doc)
    title = doc.add_heading("职场工作复盘", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(f"日期：{chinese_date(d)}")
    doc.add_paragraph(f"公司：{company or '—'}　岗位：{job_title or '—'}")
    doc.add_paragraph("")

    g = payload.get("growth_review") or {}
    blocks = [
        ("【1. 今日工作精炼提炼】", g.get("module1_today_refine")),
        ("【2. 当日复盘 & 核心收获】", g.get("module2_summary")),
        ("【3. 能力短板 & 待提升拆解】", g.get("module3_shortage")),
        ("【4. 下一步优化 & 落地建议】", g.get("module4_suggest")),
    ]

    for h, body in blocks:
        doc.add_heading(h, level=1)
        doc.add_paragraph(body or "—")

    doc.add_heading("【5. 能力标签】", level=1)
    doc.add_paragraph(g.get("module5_tags") or "—")

    sj = g.get("structured_json") or {}
    doc.add_heading("标准 JSON（refine / summary / shortage / suggest / tags）", level=1)
    doc.add_paragraph(json.dumps(sj, ensure_ascii=False, indent=2))

    doc.add_heading("工作优化 & 能力提升建议", level=1)
    opt = payload.get("optimization") or {}
    doc.add_heading("一、业务知识补充", level=2)
    for i, row in enumerate(opt.get("business_supplements") or [], 1):
        doc.add_paragraph(f"{i}. 方向：{row.get('direction', '')}")
        doc.add_paragraph(f"   落地举例：{row.get('example', '')}")

    doc.add_heading("二、通用能力提升", level=2)
    for i, row in enumerate(opt.get("general_skills") or [], 1):
        doc.add_paragraph(f"{i}. 领域：{row.get('area', '')}")
        doc.add_paragraph(f"   建议：{row.get('suggestion', '')}")
        doc.add_paragraph(f"   落地举例：{row.get('example', '')}")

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
