"""拼装带用户习惯沉淀的系统提示词。"""

from __future__ import annotations

from app.services.prompts import SYSTEM_PROMPT
from app.storage import db


def _format_lesson_line(i: int, lesson: dict) -> list[str]:
    struct = db.parse_lesson_struct(lesson.get("rule_json"))
    lines: list[str] = []
    if struct:
        scenes = "、".join(struct.get("trigger_scenes") or []) or "通用"
        lines.append(f"{i}. 场景：{scenes}")
        if struct.get("mistake_pattern"):
            lines.append(f"   勿犯：{struct['mistake_pattern']}")
        lines.append(f"   规则：{struct.get('correct_rule') or lesson.get('rule_text', '')}")
        if struct.get("example_wrong"):
            lines.append(f"   错误示例：{struct['example_wrong']}")
        if struct.get("example_right"):
            lines.append(f"   正确示例：{struct['example_right']}")
    else:
        lines.append(f"- {lesson.get('rule_text', '')}")
    return lines


async def build_system_prompt() -> str:
    lessons = await db.list_agent_lessons(limit=15)
    if not lessons:
        return SYSTEM_PROMPT
    block_lines = ["\n【用户确认的拆解习惯（划分知识点时必须遵守）】"]
    for i, lesson in enumerate(lessons, 1):
        block_lines.extend(_format_lesson_line(i, lesson))
    return SYSTEM_PROMPT + "\n".join(block_lines)
