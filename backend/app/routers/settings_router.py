from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import runtime_config

router = APIRouter(prefix="/api/settings", tags=["settings"])


class LlmSettingsBody(BaseModel):
    api_key: str = ""
    base_url: str = Field(default="https://api.siliconflow.cn/v1")
    chat_model: str = Field(default="Qwen/Qwen2.5-7B-Instruct")
    embed_model: str = Field(default="BAAI/bge-small-zh-v1.5")


class LlmTestBody(BaseModel):
    api_key: str = ""
    base_url: str = ""
    chat_model: str = ""


@router.get("/llm")
async def get_llm_settings():
    return runtime_config.public_view()


@router.put("/llm")
async def put_llm_settings(body: LlmSettingsBody):
    try:
        return runtime_config.save_ui_settings(
            api_key_new=body.api_key,
            base_url_new=body.base_url,
            chat_model_new=body.chat_model,
            embed_model_new=body.embed_model,
        )
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


@router.post("/llm/test")
async def test_llm_settings(body: LlmTestBody | None = None):
    b = body or LlmTestBody()
    try:
        return await runtime_config.test_connection(
            api_key_override=b.api_key or None,
            base_url_override=b.base_url or None,
            chat_model_override=b.chat_model or None,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
