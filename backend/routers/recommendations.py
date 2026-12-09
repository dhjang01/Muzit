from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services.playlist_labels import analyze_brief
from team5_session import require_test_session

router = APIRouter(tags=["Recommendations"])


class PlaylistBrief(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@router.post("/recommendations/labels", dependencies=[Depends(require_test_session)])
def suggest_labels(req: PlaylistBrief):
    brief = req.text.strip()
    if not brief:
        raise HTTPException(422, "분석할 문장을 입력해 주세요.")
    return analyze_brief(brief)
