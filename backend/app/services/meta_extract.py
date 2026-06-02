"""从用户输入中识别日期、岗位等元信息，并判断是否需要追问。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date

from app.services.date_parse import parse_work_date


@dataclass
class InputMeta:
    work_date: date | None
    job_title: str | None
    company: str | None
    needs_clarification: bool
    questions: list[str]


def extract_job_from_text(text: str) -> str | None:
    patterns = [
        r"岗位[是为：:]\s*([^\n，,。；;]{2,30})",
        r"职位[是为：:]\s*([^\n，,。；;]{2,30})",
        r"我是\s*([^\n，,。；;]{2,20}?)(?:的|，|,|。|$)",
    ]
    for p in patterns:
        m = re.search(p, text)
        if m:
            v = m.group(1).strip()
            if v and len(v) >= 2:
                return v
    return None


def extract_company_from_text(text: str) -> str | None:
    m = re.search(r"公司[是为：:]\s*([^\n，,。；;]{2,40})", text)
    return m.group(1).strip() if m else None


def resolve_input_meta(
    message: str,
    profile_company: str,
    profile_job: str,
    form_work_date: str | None = None,
    form_job: str | None = None,
    form_company: str | None = None,
) -> InputMeta:
    msg = (message or "").strip()
    questions: list[str] = []

    work_date: date | None = None
    if form_work_date and form_work_date.strip():
        try:
            work_date = date.fromisoformat(form_work_date.strip()[:10])
        except ValueError:
            work_date = parse_work_date(form_work_date)
    if not work_date:
        work_date = parse_work_date(msg)

    job = (form_job or "").strip() or (profile_job or "").strip() or None
    parsed_job = extract_job_from_text(msg)
    if parsed_job:
        job = parsed_job

    company = (form_company or "").strip() or (profile_company or "").strip() or None
    parsed_co = extract_company_from_text(msg)
    if parsed_co:
        company = parsed_co

    if not work_date:
        questions.append("请选择或填写工作日期（必填）。")
    if not job:
        questions.append("请选择或填写岗位（必填，可从历史下拉选择）。")

    return InputMeta(
        work_date=work_date,
        job_title=job,
        company=company,
        needs_clarification=bool(questions),
        questions=questions,
    )
