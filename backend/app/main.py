from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.config import settings
from app.services import runtime_config
from app.routers import chat, history, knowledge, profile, rag_chat, refinement, reports, settings_router
from app.storage.db import init_db


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield


app = FastAPI(title="工作经验积累 Agent API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_list(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(profile.router)
app.include_router(history.router)
app.include_router(reports.router)
app.include_router(knowledge.router)
app.include_router(rag_chat.router)
app.include_router(chat.router)
app.include_router(refinement.router)
app.include_router(settings_router.router)

_static = Path(__file__).resolve().parent / "static"
if _static.is_dir():
    app.mount("/static", StaticFiles(directory=str(_static)), name="static")


@app.get("/")
async def index_page():
    index = _static / "index.html"
    if index.is_file():
        return FileResponse(
            index,
            headers={
                "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
                "Pragma": "no-cache",
            },
        )
    return {"message": "API running. Open /docs or run frontend."}


@app.get("/api/health")
async def health():
    from app.storage import db

    await db.backfill_knowledge_items()
    ki = await db.count_knowledge_items()
    return {
        "ok": True,
        "ui": (_static / "index.html").is_file(),
        "api_configured": runtime_config.is_configured(),
        "llm": runtime_config.public_view(),
        "data_dir": str(settings.data_dir),
        "knowledge_indexed": ki,
        "knowledge_browse_api": True,
        "reports_api": True,
    }
