"""解析用户输入中的工作日期表述。"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta


def parse_work_date(text: str, reference: date | None = None) -> date | None:
    ref = reference or date.today()
    t = (text or "").strip()
    if not t:
        return None

    # 显式 ISO / 中文日期
    m = re.search(r"(20\d{2})[-/年](\d{1,2})[-/月](\d{1,2})", t)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    m = re.search(r"(\d{4})[.](\d{1,2})[.](\d{1,2})", t)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass

    if re.search(r"前天|前日", t):
        return ref - timedelta(days=2)
    if re.search(r"昨天|昨日", t):
        return ref - timedelta(days=1)
    if re.search(r"今天|今日|当天", t):
        return ref
    if re.search(r"明天|明日", t):
        return ref + timedelta(days=1)

    # 仅日期字段行：日期：2024-01-15
    m = re.search(r"日期[：:]\s*(\d{4}-\d{2}-\d{2})", t)
    if m:
        try:
            return datetime.strptime(m.group(1), "%Y-%m-%d").date()
        except ValueError:
            pass

    return None


def format_chinese_date(d: date) -> str:
    return f"{d.year}年{d.month:02d}月{d.day:02d}日"
