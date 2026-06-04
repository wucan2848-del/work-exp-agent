"""周/月报与能力统计（独立路由，避免与 /api/history/{session_id} 冲突）。"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services import period_report

router = APIRouter(prefix="/api/reports", tags=["reports"])


class PeriodReportBody(BaseModel):
    day_from: str = Field(min_length=8)
    day_to: str = Field(min_length=8)


@router.get("/capability-stats")
async def get_capability_stats():
    return await period_report.aggregate_capability_stats()


@router.post("/period-report")
async def create_period_report(body: PeriodReportBody):
    try:
        return await period_report.generate_period_report(body.day_from.strip(), body.day_to.strip())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=502, detail=str(e)) from e
