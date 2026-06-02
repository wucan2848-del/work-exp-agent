from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import rag

router = APIRouter(prefix="/api/rag", tags=["rag"])


class RagChatBody(BaseModel):
    message: str = Field(min_length=1)
    thread_id: str | None = None


@router.post("/chat")
async def rag_chat(body: RagChatBody):
    try:
        return await rag.rag_reply(body.thread_id, body.message.strip())
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
