from fastapi import APIRouter
from pydantic import BaseModel

from app.storage import db

router = APIRouter(prefix="/api/profile", tags=["profile"])


class ProfileBody(BaseModel):
    company: str = ""
    job_title: str = ""
    industry: str = ""


@router.get("")
async def get_profile():
    return await db.get_profile()


@router.put("")
async def put_profile(body: ProfileBody):
    await db.set_profile(body.company.strip(), body.job_title.strip(), body.industry.strip())
    return await db.get_profile()


@router.get("/suggestions")
async def input_suggestions():
    """历史输入过的公司、岗位，用于下拉选择。"""
    return await db.list_input_suggestions()
