"""拼装带用户习惯沉淀的系统提示词。"""

from app.services.prompts import SYSTEM_PROMPT
from app.storage import db


async def build_system_prompt() -> str:
    lessons = await db.list_agent_lessons(limit=15)
    if not lessons:
        return SYSTEM_PROMPT
    block = "\n【用户确认的拆解习惯（必须遵守）】\n" + "\n".join(
        f"- {l['rule_text']}" for l in lessons
    )
    return SYSTEM_PROMPT + block
