import uuid
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse

from app.config import settings
from app.services import docx_segments, documents, extract_text, llm, meta_extract, normalize, source_segments, storage_layout, vectorstore
from app.services.date_parse import format_chinese_date
from app.storage import db

router = APIRouter(prefix="/api", tags=["chat"])


async def _finish_session_after_chat(
    session_id: str,
    day: str,
    company: str,
    job_title: str,
    payload: dict[str, Any],
    segments: list,
    media_dir: Path,
    work_d: date,
) -> None:
    try:
        await vectorstore.archive_session(session_id, day, company, job_title, payload)
    except Exception:
        pass
    try:
        gen_dir = storage_layout.generated_path(session_id)
        fn1, fn2 = documents.save_docs(
            gen_dir, payload, company, job_title, work_d, segments, media_dir=media_dir
        )
        if fn1 and fn2:
            await db.update_session_files(session_id, fn1, fn2)
    except Exception:
        pass


@router.post("/chat")
async def chat(
    background_tasks: BackgroundTasks,
    message: str = Form(""),
    files: list[UploadFile] = File(default=[]),
    work_date: str = Form(""),
    job_title: str = Form(""),
    company: str = Form(""),
    force: str = Form(""),
):
    message = (message or "").strip()
    if not message and not files:
        raise HTTPException(status_code=400, detail="请填写文字或上传文件")

    profile = await db.get_profile()
    meta = meta_extract.resolve_input_meta(
        message,
        profile.get("company") or "",
        profile.get("job_title") or "",
        form_work_date=work_date or None,
        form_job=job_title or None,
        form_company=company or None,
    )

    if meta.needs_clarification and force.lower() not in ("1", "true", "yes"):
        return {
            "status": "needs_clarification",
            "questions": meta.questions,
            "parsed": {
                "work_date": meta.work_date.isoformat() if meta.work_date else None,
                "job_title": meta.job_title,
                "company": meta.company,
            },
        }

    company = meta.company or profile.get("company") or ""
    job_title = meta.job_title or profile.get("job_title") or ""
    industry = profile.get("industry") or ""
    work_d = meta.work_date or date.today()
    day = work_d.isoformat()
    work_date_label = format_chinese_date(work_d)

    session_id = str(uuid.uuid4())
    media_dir = storage_layout.media_path(session_id)

    segments: list = []

    if message.strip():
        segments.extend(source_segments.build_source_segments("【用户文字】\n" + message.strip()))

    if files:
        for f in files:
            if not f.filename:
                continue
            data = await f.read()
            if not data:
                continue
            name = f.filename
            if name.lower().endswith(".docx"):
                try:
                    segs = docx_segments.extract_segments_from_docx_bytes(
                        data, media_dir=media_dir, label=name
                    )
                    segments.extend(segs)
                except Exception as e:
                    raise HTTPException(status_code=400, detail=f"解析 Word 失败: {e}") from e
            else:
                try:
                    text = extract_text.extract_text_from_bytes(name, data)
                except ValueError as e:
                    raise HTTPException(status_code=400, detail=str(e)) from e
                segments.extend(
                    source_segments.build_source_segments(f"【上传文件：{name}】\n{text}")
                )

    segments = source_segments.reindex_segments(segments)
    source_segments.attach_image_urls(segments, session_id)

    if not segments:
        raise HTTPException(status_code=400, detail="有效内容为空")

    user_text = "\n\n".join((f"【S{s['index']}】" + (s.get("text") or "")) for s in segments)
    indexed = source_segments.format_segments_for_prompt(segments)

    try:
        raw = await llm.chat_completion_json(company, job_title, indexed, work_date_label)
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"模型调用失败: {e}") from e

    payload = normalize.normalize_agent_output(
        raw, segments, default_industry=industry, default_job_role=job_title
    )

    media_rel = storage_layout.media_rel(session_id)

    try:
        await db.insert_session_with_id(
            session_id=session_id,
            day=day,
            company=company,
            job_title=job_title,
            preview=message or (files[0].filename if files and getattr(files[0], "filename", None) else ""),
            result=payload,
            export_dir=media_rel,
            file1="",
            file2="",
            source_text=user_text,
            source_segments=segments,
            industry=industry,
        )
        await db.save_knowledge_items(session_id, day, company, payload)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"写入知识点失败: {e}") from e

    knowledge_rows = await db.list_knowledge_items_for_session(session_id)
    background_tasks.add_task(
        _finish_session_after_chat,
        session_id,
        day,
        company,
        job_title,
        payload,
        segments,
        media_dir,
        work_d,
    )

    return {
        "status": "ok",
        "session_id": session_id,
        "day": day,
        "work_date_label": work_date_label,
        "company": company,
        "job_title": job_title,
        "result": payload,
        "source": {"segments": segments, "full_text": user_text},
        "downloads": None,
        "vector_index_warning": None,
        "word_warning": None,
        "word_pending": True,
        "knowledge_saved": True,
        "knowledge_rows": knowledge_rows,
    }


def _resolve_media_path(session_id: str, row: dict) -> Path:
    rel = row.get("export_dir") or storage_layout.media_rel(session_id)
    return settings.data_dir / rel


@router.get("/generated/{session_id}/{filename}")
async def download_generated(session_id: str, filename: str):
    row = await db.get_session(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="not found")
    if filename not in (row["file1"], row["file2"]):
        raise HTTPException(status_code=404, detail="file not allowed")
    gen_dir = settings.data_dir / storage_layout.generated_rel(session_id)
    path = gen_dir / filename
    if not path.is_file():
        raise HTTPException(status_code=404, detail="missing file，可在完整记录中点击「生成 Word」")
    return FileResponse(path, filename=filename)


@router.get("/exports/{session_id}/{filename}")
async def download_export_legacy(session_id: str, filename: str):
    return await download_generated(session_id, filename)


@router.get("/media/{session_id}/{filename}")
async def download_media(session_id: str, filename: str):
    row = await db.get_session(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="not found")
    if ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=404, detail="invalid file")
    media_root = _resolve_media_path(session_id, row)
    path = media_root / filename
    if not path.is_file():
        legacy = settings.data_dir / "exports" / session_id / "media" / filename
        if legacy.is_file():
            path = legacy
        else:
            raise HTTPException(status_code=404, detail="missing file")
    return FileResponse(path, filename=filename)


@router.get("/exports/{session_id}/media/{filename}")
async def download_media_legacy(session_id: str, filename: str):
    return await download_media(session_id, filename)
