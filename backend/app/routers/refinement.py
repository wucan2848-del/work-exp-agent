import json

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import refinement
from app.storage import db

router = APIRouter(prefix="/api/refinement", tags=["refinement"])


class StartBody(BaseModel):
    session_id: str
    item_ids: list[str] = Field(min_length=1)


class ChatBody(BaseModel):
    message: str = Field(min_length=1)


@router.get("/lessons")
async def list_lessons():
    return {"items": await db.list_agent_lessons(limit=30)}


@router.post("/start")
async def start(body: StartBody):
    try:
        return await refinement.start_thread(body.session_id, body.item_ids)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.get("/{thread_id}")
async def get_thread(thread_id: str):
    th = await db.get_refinement_thread(thread_id)
    if not th:
        raise HTTPException(status_code=404, detail="not found")
    messages = await db.get_refinement_messages(thread_id)
    prop = th.get("proposed_json") or {}
    if isinstance(prop, str):
        try:
            prop = json.loads(prop)
        except json.JSONDecodeError:
            prop = {}
    ctx = await refinement.context_for_thread(thread_id)
    return {
        "thread_id": thread_id,
        "session_id": th["session_id"],
        "status": th["status"],
        "messages": messages,
        "context_display": ctx,
        "proposed_preview": prop.get("proposed_knowledge") if isinstance(prop, dict) else None,
        "mistake_summary": prop.get("mistake_summary") if isinstance(prop, dict) else "",
        "lesson_draft": prop.get("lesson_draft") if isinstance(prop, dict) else "",
        "lesson_struct": prop.get("lesson_struct") if isinstance(prop, dict) else None,
        "remove_item_ids": prop.get("remove_item_ids") if isinstance(prop, dict) else [],
        "ready_to_confirm": bool(prop.get("ready_to_confirm")) if isinstance(prop, dict) else False,
    }


@router.post("/{thread_id}/chat")
async def chat(thread_id: str, body: ChatBody):
    try:
        return await refinement.chat_thread(thread_id, body.message.strip())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e


@router.post("/{thread_id}/confirm")
async def confirm(thread_id: str):
    try:
        return await refinement.confirm_thread(thread_id, save_lesson=True)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e)) from e
