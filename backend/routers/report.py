from collections import Counter
from typing import Literal

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

import models
from database import get_db
from services.recommender import ACTIVITY_LABELS, MOOD_LABELS, TAG_NAMES
from services.taste import catalog, legacy_songs
from team5_session import require_test_session

router = APIRouter(prefix="/report", tags=["Report"])


@router.get("/taste")
def get_taste_report(scope: Literal["session"] = "session", session_id: str = Depends(require_test_session),
                     db: Session = Depends(get_db)):
    owned = db.query(models.RecommendationOwner.recommendation_id).filter_by(session_id=session_id)
    rows = (db.query(models.Recommendation, models.RerollContext)
            .outerjoin(models.RerollContext, models.RerollContext.recommendation_id == models.Recommendation.recommendation_id)
            .filter(models.Recommendation.recommendation_id.in_(owned)).all())
    if not rows:
        return {"has_data": False, "message": "이 세션에서 먼저 플레이리스트를 추천받아 주세요."}

    activities, moods = Counter(), Counter()
    tracks = []
    for rec, ctx in rows:
        keys = [rec.activity, rec.mood, *(ctx.label_ids if ctx else [])]
        names = {TAG_NAMES[k] for k in keys if k in TAG_NAMES}
        activities.update(name for name in ACTIVITY_LABELS.values() if name in names)
        moods.update(name for name in MOOD_LABELS.values() if name in names)
        tracks.extend(rec.recommended_tracks or [])

    saved = db.query(models.ExportLog).filter(models.ExportLog.recommendation_id.in_(owned)).all()
    saved_ids = [int(sid) for log in saved for sid in (log.saved_song_ids or [])]
    track_artists = {int(t["song_id"]): t.get("artists", []) for t in tracks}
    songs = catalog()[0]
    artists, genres = Counter(), Counter()
    for sid in saved_ids or [int(t["song_id"]) for t in tracks]:
        song = songs.get(sid) or legacy_songs().get(sid, {})
        artists.update(song.get("artist") or track_artists.get(sid, []))
        genres.update(song.get("genre") or [])

    activity = activities.most_common(1)[0][0] if activities else "일상"
    mood = moods.most_common(1)[0][0] if moods else "다채로운"
    personas = {
        ("운동", "신나는"): ("🔥 에너제틱 러너 타입", "운동할 때 신나는 음악을 자주 선택했어요."),
        ("집중", "차분한"): ("📚 딥 포커스 몰입형", "집중할 때 차분한 음악을 자주 선택했어요."),
        ("휴식", "차분한"): ("🌙 감성 힐링 리스너", "쉴 때 차분한 음악을 자주 선택했어요."),
    }
    title, desc = personas.get((activity, mood), (f"🎧 {activity}에 진심인 {mood} 리스너",
                                                   f"주로 '{activity}' 상황에서 '{mood}' 분위기를 선택했어요."))
    return {
        "has_data": True, "total_recommendations": len(rows), "total_saved_playlists": len(saved),
        "total_saved_songs": len(saved_ids), "activities": dict(activities), "moods": dict(moods),
        "top_artists": [{"아티스트": name, "선택/저장 횟수": n} for name, n in artists.most_common(5)],
        "top_tags": dict(genres.most_common(5)), 
        "persona_title": title, "persona_desc": desc,
        "activity": activity, "mood": mood,   # 추가
    }
