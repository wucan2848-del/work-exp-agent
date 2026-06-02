"""用户提问意图分类，用于双知识库检索路由。"""

from __future__ import annotations

import re
from typing import Literal

Intent = Literal["work_review", "knowledge", "mixed"]


def classify_intent(query: str) -> Intent:
    q = (query or "").strip().lower()
    if not q:
        return "mixed"

    work_kw = [
        "今天工作",
        "昨日工作",
        "做了什么",
        "工作内容",
        "复盘",
        "周报",
        "月报",
        "成长",
        "短板",
        "我那天",
        "当天",
    ]
    know_kw = [
        "知识点",
        "业务规则",
        "方法论",
        "怎么做",
        "建议",
        "优化",
        "投放",
        "策略",
        "模型",
        "竞品",
        "geo",
        "经验",
        "沉淀",
        "术语",
    ]

    w = sum(1 for k in work_kw if k in q)
    n = sum(1 for k in know_kw if k in q)

    if w >= 1 and n == 0:
        return "work_review"
    if n >= 1 and w == 0:
        return "knowledge"
    if n >= 1 and w >= 1:
        return "mixed"
    # 默认：问意见/怎么做 → 知识库
    if re.search(r"如何|怎么|怎样|吗$|？", q):
        return "knowledge"
    return "work_review"
