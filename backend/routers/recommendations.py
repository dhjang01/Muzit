from fastapi import APIRouter, Depends, HTTPException, Response
from services.label_runtime import runtime
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from database import get_db
import models
from services.recommender import engine, recommend, resolve_conditions, RecommendationError
from routers.exports import connected_preview_owner
from typing import Literal
from services.playlist_labels import analyze_brief, label_catalog
from team5_session import require_test_session
from routers.preferences import read_profile

router = APIRouter(tags=["Recommendations"])


class PlaylistBrief(BaseModel):
    text: str = Field(min_length=1, max_length=500)


@router.get("/recommendations/labels", dependencies=[Depends(require_test_session)])
def list_labels():
    return label_catalog()


@router.post("/recommendations/labels")
async def suggest_labels(req: PlaylistBrief, response: Response, session_id: str = Depends(require_test_session)):
    brief = req.text.strip()
    if not brief:
        raise HTTPException(422, "분석할 문장을 입력해 주세요.")
    return await runtime.analyze(session_id, brief, response, analyze_brief)


class RecommendationRequest(BaseModel):
    favorite_song_ids: list[int]
    activity: str | None = None
    mood: str | None = None
    favorite_mode: str = "mix"  # "mix" 또는 "exclude"
    label_ids: list[str] = Field(default_factory=list, max_length=54)
    limit: int = Field(default=3, ge=1, le=30)

@router.post("/recommendations")
def create_recommendation(
    req: RecommendationRequest, db: Session = Depends(get_db), session_id: str = Depends(require_test_session),
):
    profile = read_profile(db, session_id)
    return build_recommendation(req, db, session_id, profile if any(profile.values()) else None)


def review_owner(db, session_id):
    token = db.get(models.YoutubeToken, session_id)
    return connected_preview_owner(session_id, token) if token and token.access_token else None


def feedback_state(db, session_id):
    # Replay the latest version of each rating. Re-saving or editing cannot double-count it.
    rec = engine()
    user = rec.new_user()
    owner = review_owner(db, session_id)
    if owner:
        rows = (db.query(models.PlaylistReview, models.Recommendation, models.RerollContext)
                .join(models.Recommendation, models.Recommendation.recommendation_id == models.PlaylistReview.recommendation_id)
                .join(models.RerollContext, models.RerollContext.recommendation_id == models.Recommendation.recommendation_id)
                .filter(models.PlaylistReview.owner == owner, models.PlaylistReview.rating.isnot(None))
                .order_by(models.PlaylistReview.created_at, models.PlaylistReview.preview_id))
        for review, original, ctx in rows:
            tags, _, _ = resolve_conditions(original.activity, original.mood, ctx.label_ids)
            rec.submit_feedback(user, review.song_ids, tags, review.rating, review.dislikes)
    history = (db.query(models.Recommendation.recommended_tracks).join(models.RecommendationOwner)
               .filter(models.RecommendationOwner.session_id == session_id))
    for (tracks,) in history:
        user.seen.update(t["song_id"] for t in tracks)
    return user


class Dislike(BaseModel):
    song_id: int
    reason: Literal["context", "song"]
    rating: int = Field(default=1, ge=1, le=2)


class Feedback(BaseModel):
    rating: int = Field(ge=1, le=5)
    dislikes: list[Dislike] = Field(default_factory=list)


@router.put("/playlists/{review_id}/feedback")
def save_feedback(review_id: str, req: Feedback, db: Session = Depends(get_db),
                  session_id: str = Depends(require_test_session)):
    review = db.get(models.PlaylistReview, review_id, with_for_update=True)
    if not review or review.owner != review_owner(db, session_id):
        raise HTTPException(404, "저장한 플레이리스트를 찾을 수 없어요.")
    ids = [d.song_id for d in req.dislikes]
    if len(set(ids)) != len(ids) or set(ids) - set(review.song_ids):
        raise HTTPException(400, "저장된 곡마다 평가 이유를 하나만 골라 주세요.")
    if any(d.reason == "context" for d in req.dislikes):
        original = db.get(models.Recommendation, review.recommendation_id)
        ctx = db.get(models.RerollContext, review.recommendation_id)
        tags, _, _ = resolve_conditions(original.activity, original.mood, ctx.label_ids if ctx else [])
        if not tags:
            raise HTTPException(400, "활동·분위기 태그가 있는 목록에서 맥락을 평가할 수 있어요.")
    review.rating, review.dislikes = req.rating, [d.model_dump() for d in req.dislikes]
    db.commit()
    return {"saved": True}


def build_recommendation(req, db, session_id, profile, *, current_tracks=None, pinned=(), seen=()):
    try:
        result = recommend(
            favorite_song_ids=req.favorite_song_ids,
            activity=req.activity,
            mood=req.mood,
            favorite_mode=req.favorite_mode,
            label_ids=req.label_ids,
            limit=req.limit, user=feedback_state(db, session_id),
            profile=profile, current_tracks=current_tracks, pinned_song_ids=pinned, seen_ids=seen,
        )
    except RecommendationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except KeyError as e:
        raise HTTPException(status_code=400, detail=f"지원하지 않는 태그 값입니다: {e}")

    db_rec = models.Recommendation(
        recommendation_id=result["recommendation_id"],
        activity=req.activity,
        mood=req.mood,
        favorite_mode=req.favorite_mode,
        favorite_song_ids=req.favorite_song_ids,
        recommended_tracks=result["tracks"],
    )
    db.add(db_rec)
    db.flush()
    db.add(models.RecommendationOwner(recommendation_id=db_rec.recommendation_id, session_id=session_id))
    db.add(models.RerollContext(recommendation_id=db_rec.recommendation_id, label_ids=req.label_ids,
                                profile=profile, seen_ids=sorted(set(seen) | {t["song_id"] for t in result["tracks"]})))
    db.commit()

    return result


class RerollRequest(BaseModel):
    pinned_song_ids: list[int] = Field(default_factory=list, max_length=30)


@router.post("/recommendations/{recommendation_id}/reroll")
def reroll(recommendation_id: str, req: RerollRequest, db: Session = Depends(get_db),
           session_id: str = Depends(require_test_session)):
    owner = db.get(models.RecommendationOwner, recommendation_id)
    if not owner or owner.session_id != session_id:
        raise HTTPException(404, "추천 목록을 찾지 못했어요.")
    context = db.get(models.RerollContext, recommendation_id)
    if not context:
        raise HTTPException(409, "처음 추천 조건을 확인할 수 없어요. 음악 추천받기를 다시 눌러 주세요.")
    rec = db.get(models.Recommendation, recommendation_id)
    original = RecommendationRequest(favorite_song_ids=rec.favorite_song_ids, activity=rec.activity,
                                     mood=rec.mood, favorite_mode=rec.favorite_mode, label_ids=context.label_ids,
                                     limit=len(rec.recommended_tracks))
    return build_recommendation(original, db, session_id, context.profile,
                                current_tracks=rec.recommended_tracks, pinned=req.pinned_song_ids, seen=context.seen_ids)
