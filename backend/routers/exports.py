import hashlib
import os
import time
from pathlib import Path
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from google.oauth2.credentials import Credentials
from google.auth import api_key
from google.auth.exceptions import GoogleAuthError, RefreshError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from database import SessionLocal, get_db
import models
from services.youtube_server import VERIFIED_CHANNELS, YouTubeExports, start_youtube_auth, finish_youtube_auth
from services.youtube_integration import find_video, search_candidates
from services.taste import catalog
from services.recommender import TAG_NAMES
from team5_session import require_test_session

router = APIRouter(tags=["YouTube Exports"])

BASE_DIR = Path(__file__).resolve().parent.parent
yt_exports = YouTubeExports(SessionLocal)
CLIENT_SECRETS_FILE = Path(os.getenv("YOUTUBE_CLIENT_FILE", BASE_DIR / "services" / "client_secret.json"))
REDIRECT_URI = os.getenv("YOUTUBE_REDIRECT_URI", "http://localhost:8000/auth/youtube/callback")

pending_auth_states = {}
pending_auth_lock = Lock()


def get_youtube_token(db: Session, session_id: str):
    token_row = db.get(models.YoutubeToken, session_id)
    if not token_row or not token_row.access_token:
        raise HTTPException(status_code=401, detail="유튜브 계정이 연결되어 있지 않습니다. 먼저 로그인해 주세요.")
    return token_row


def connected_preview_owner(session_id, token_row):
    # A new YouTube connection requires its own preview, even in the same browser session.
    return hashlib.sha256(f"{session_id}:{token_row.access_token}".encode()).hexdigest()


def get_youtube_client(token_row):
    private = token_row.credentials()
    creds = Credentials(
        token=private["access_token"],
        refresh_token=private["refresh_token"],
        token_uri=token_row.token_uri or "https://oauth2.googleapis.com/token",
        client_id=token_row.client_id,
        client_secret=private["client_secret"],
        scopes=token_row.scopes,
    )
    return build("youtube", "v3", credentials=creds)


NO_CHANNEL = "연결한 계정에서 YouTube 채널을 찾지 못했어요. YouTube에서 채널을 만들거나 채널이 있는 계정으로 다시 로그인해 주세요."


def youtube_failure(error):
    """Do not forward Google request URLs, credentials or raw error payloads."""
    status = getattr(getattr(error, "resp", None), "status", None)
    details = getattr(error, "error_details", None) or []
    reasons = {item.get("reason") for item in details if isinstance(item, dict)}
    if "youtubeSignupRequired" in reasons:
        return HTTPException(409, NO_CHANNEL)
    if status == 401 or isinstance(error, RefreshError):
        return HTTPException(401, "YouTube 인증을 확인할 수 없어요. 뮤짓에서 로그아웃한 뒤 Google로 다시 로그인해 주세요.")
    if reasons & {"quotaExceeded", "dailyLimitExceeded", "dailyLimitExceededUnreg"}:
        return HTTPException(429, "YouTube API 할당량을 모두 사용했어요. 한도가 초기화된 후 다시 시도해 주세요.")
    if status == 429 or reasons & {"rateLimitExceeded", "userRateLimitExceeded"}:
        return HTTPException(429, "YouTube 요청이 많아요. 잠시 후 다시 시도해 주세요.")
    if status == 403:
        return HTTPException(403, "YouTube가 요청을 허용하지 않았어요. 연결한 채널과 앱 권한을 확인해 주세요.")
    return HTTPException(502, "YouTube 응답을 확인하지 못했어요. 저장 중이었다면 내 채널에서 결과를 먼저 확인해 주세요.")


def destination_channel(youtube):
    response = youtube.channels().list(
        part="snippet", mine=True, fields="items(id,snippet/title)", maxResults=2
    ).execute()
    channels = response.get("items", [])
    if not channels:
        raise HTTPException(409, NO_CHANNEL)
    if len(channels) != 1:
        raise HTTPException(409, "저장할 채널을 확인할 수 없어요. 사용할 YouTube 채널을 선택해 다시 로그인해 주세요.")
    channel = channels[0]
    return channel["snippet"]["title"] or channel["id"]


@router.get("/auth/youtube/status")
def youtube_status(db: Session = Depends(get_db), session_id: str = Depends(require_test_session)):
    with pending_auth_lock:
        token_row = db.get(models.YoutubeToken, session_id)
        now = time.time()
        login_pending = any(
            entry["session_id"] == session_id and entry["expires_at"] > now
            for entry in pending_auth_states.values()
        )
    return {"connected": bool(token_row and token_row.access_token), "login_pending": login_pending}


@router.post("/auth/youtube/logout")
def youtube_logout(db: Session = Depends(get_db), session_id: str = Depends(require_test_session)):
    with pending_auth_lock:
        token_row = db.get(models.YoutubeToken, session_id)
        if token_row:
            db.delete(token_row)
            db.query(models.TastePlaylist).filter_by(session_id=session_id).delete()
            db.commit()
        for state, entry in list(pending_auth_states.items()):
            if entry["session_id"] == session_id:
                pending_auth_states.pop(state)
    return {"connected": False}


@router.get("/auth/youtube/login")
def youtube_login(redirect: bool = False, session_id: str = Depends(require_test_session)):
    if not CLIENT_SECRETS_FILE.exists():
        raise HTTPException(status_code=500, detail="YOUTUBE_CLIENT_FILE에 지정한 웹 OAuth JSON을 찾을 수 없습니다.")
    url, pending = start_youtube_auth(CLIENT_SECRETS_FILE, REDIRECT_URI)
    with pending_auth_lock:
        now = time.time()
        outdated = [state for state, entry in pending_auth_states.items()
                    if entry["expires_at"] <= now or entry["session_id"] == session_id]
        for state in outdated:
            pending_auth_states.pop(state)
        pending_auth_states[pending["state"]] = {**pending, "session_id": session_id}
    if redirect:
        return RedirectResponse(url, status_code=302, headers={"Cache-Control": "no-store"})
    return {"auth_url": url}


@router.get("/auth/youtube/callback")
def youtube_callback(state: str, code: str | None = None, db: Session = Depends(get_db)):
    with pending_auth_lock:
        pending = pending_auth_states.get(state)
        if not pending or pending.get("exchanging"):
            raise HTTPException(status_code=400, detail="YouTube 로그인 요청이 만료되었거나 일치하지 않습니다.")
        pending["exchanging"] = True

    try:
        creds = finish_youtube_auth(CLIENT_SECRETS_FILE, REDIRECT_URI, pending, state=state, code=code)
        with pending_auth_lock:
            if pending_auth_states.get(state) is not pending:
                raise HTTPException(status_code=400, detail="취소된 YouTube 로그인 요청입니다.")
            session_id = pending["session_id"]
            token_row = db.get(models.YoutubeToken, session_id)
            if not token_row:
                token_row = models.YoutubeToken(user_id=session_id)
                db.add(token_row)
            token_row.set_credentials(creds.token, creds.refresh_token, creds.client_secret)
            db.query(models.TastePlaylist).filter_by(session_id=session_id).delete()
            token_row.token_uri = creds.token_uri
            token_row.client_id = creds.client_id
            token_row.scopes = list(creds.scopes) if creds.scopes else []
            db.commit()
            pending_auth_states.pop(state)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    finally:
        with pending_auth_lock:
            if pending_auth_states.get(state) is pending:
                pending_auth_states.pop(state)

    return {"status": "success", "message": "YouTube 로그인 완료. 이 탭을 닫고 플레이리스트 화면으로 돌아가세요."}

class ExportPreviewRequest(BaseModel):
    recommendation_id: str
    selected_song_ids: list[int] | None = None


class TrackVideoRequest(BaseModel):
    song_id: int


@router.post("/youtube/preview")
def preview_track(req: TrackVideoRequest, session_id: str = Depends(require_test_session)):
    song = catalog()[0].get(req.song_id)
    if song is None:
        raise HTTPException(404, "추천 곡을 찾지 못했어요.")

    def lookup(track):
        key = os.getenv("YOUTUBE_API_KEY", "").strip()
        if not key:
            raise HTTPException(503, "서버에 YOUTUBE_API_KEY를 설정해 주세요.")
        with build("youtube", "v3", credentials=api_key.Credentials(key), cache_discovery=False) as youtube:
            return search_candidates(youtube, track, None)

    def choose_candidate(_track, candidates):
        chosen = next((item for item in candidates if item.get("suggested")), candidates[0])
        return chosen["id"]["videoId"]

    track = {"song_id": req.song_id, "title": song["title"], "artists": song["artist"]}
    try:
        video_id, reason = find_video(None, track, VERIFIED_CHANNELS, None, review=choose_candidate,
                                      cache_scope=session_id, lookup=lookup)
    except HttpError as exc:
        if exc.resp.status in (403, 429):
            raise youtube_failure(exc) from None
        raise HTTPException(502, "YouTube 영상 조회에 실패했어요.") from None
    except (GoogleAuthError, OSError):
        raise HTTPException(502, "YouTube에서 영상을 불러오지 못했어요. 잠시 뒤 다시 시도해 주세요.") from None
    return {"song_id": req.song_id, "video_url": f"https://www.youtube.com/watch?v={video_id}" if video_id else None,
            "reason": reason}

@router.post("/exports/preview")
def create_export_preview(
    req: ExportPreviewRequest, db: Session = Depends(get_db), session_id: str = Depends(require_test_session),
):
    owner_row = db.get(models.RecommendationOwner, req.recommendation_id)
    if not owner_row or owner_row.session_id != session_id:
        raise HTTPException(status_code=404, detail="해당 추천 이력(recommendation_id)을 찾을 수 없습니다.")
    rec_row = db.get(models.Recommendation, req.recommendation_id)

    recommended_tracks = rec_row.recommended_tracks
    if req.selected_song_ids is not None:
        selected = set(req.selected_song_ids)
        if not selected:
            raise HTTPException(status_code=400, detail="미리보기에 포함할 곡을 한 곡 이상 선택해 주세요.")
        if selected - {int(track["song_id"]) for track in recommended_tracks}:
            raise HTTPException(status_code=400, detail="이 추천 목록에 없는 곡이 포함돼 있습니다.")
        recommended_tracks = [track for track in recommended_tracks if int(track["song_id"]) in selected]

    token_row = get_youtube_token(db, session_id)
    youtube = get_youtube_client(token_row)
    tracks = [
        {"song_id": t["song_id"], "title": t["title"], "artists": t["artists"]}
        for t in recommended_tracks
    ]
    try:
        channel = destination_channel(youtube)
        preview_result = yt_exports.preview(
            youtube, owner=connected_preview_owner(session_id, token_row),
            tracks=tracks, recommendation_id=req.recommendation_id, cache_scope=session_id,
        )
    except (HttpError, GoogleAuthError, OSError) as exc:
        raise youtube_failure(exc) from None
    return {**preview_result, "channel_title": channel}


class ExportConfirmRequest(BaseModel):
    preview_id: str
    apply_suggestions: bool
    choices: dict[int, str | None] = Field(default_factory=dict)


@router.post("/exports/preview/confirm")
def confirm_export_preview(
    req: ExportConfirmRequest, db: Session = Depends(get_db), session_id: str = Depends(require_test_session),
):
    token_row = get_youtube_token(db, session_id)
    try:
        return yt_exports.confirm(
            connected_preview_owner(session_id, token_row), req.preview_id,
            apply_suggestions=req.apply_suggestions, choices=req.choices,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


class ExportSaveRequest(BaseModel):
    recommendation_id: str
    preview_id: str
    playlist_title: str = "Team5 추천 재생목록"


@router.get("/playlists")
def saved_playlists(db: Session = Depends(get_db), session_id: str = Depends(require_test_session)):
    token = db.get(models.YoutubeToken, session_id)
    if not token or not token.access_token:
        return []
    owner = connected_preview_owner(session_id, token)
    rows = (db.query(models.PlaylistReview, models.Recommendation, models.RerollContext, models.ExportLog)
            .join(models.Recommendation, models.Recommendation.recommendation_id == models.PlaylistReview.recommendation_id)
            .outerjoin(models.RerollContext, models.RerollContext.recommendation_id == models.PlaylistReview.recommendation_id)
            .outerjoin(models.PlaylistLibraryEntry, models.PlaylistLibraryEntry.preview_id == models.PlaylistReview.preview_id)
            .outerjoin(models.ExportLog, models.ExportLog.export_id == models.PlaylistLibraryEntry.export_id)
            .filter(models.PlaylistReview.owner == owner)
            .order_by(models.PlaylistReview.created_at.desc(), models.ExportLog.export_id.desc()).all())
    # Older saves have an exact preview-to-URL link in the existing preview store.
    legacy_urls = yt_exports.saved_urls(owner) if any(log is None for _, _, _, log in rows) else {}
    library = []
    for review, rec, ctx, log in rows:
        if log is None and (url := legacy_urls.get(review.preview_id)):
            log = db.query(models.ExportLog).filter_by(recommendation_id=rec.recommendation_id, playlist_url=url).first()
        if not log or not review.song_ids:
            continue
        tracks = {int(track["song_id"]): track for track in rec.recommended_tracks}
        library.append({"review_id": review.preview_id, "title": log.playlist_title, "url": log.playlist_url,
                        "tracks": [tracks[sid] for sid in review.song_ids if sid in tracks],
                        "has_context_tags": any(k in TAG_NAMES for k in [rec.activity, rec.mood, *(ctx.label_ids if ctx else [])]),
                        "rating": review.rating, "dislikes": review.dislikes or []})
    return library

@router.post("/exports/save")
def save_export_playlist(
    req: ExportSaveRequest, db: Session = Depends(get_db), session_id: str = Depends(require_test_session),
):
    token_row = get_youtube_token(db, session_id)
    youtube = get_youtube_client(token_row)

    try:
        result = yt_exports.save(
            youtube,
            owner=connected_preview_owner(session_id, token_row),
            preview_id=req.preview_id,
            title=req.playlist_title,
            recommendation_id=req.recommendation_id,
        )
    except (HttpError, GoogleAuthError, OSError) as exc:
        raise youtube_failure(exc) from None
    except (ValueError, RuntimeError) as e:
        raise HTTPException(status_code=400, detail=str(e))

    if result.get("playlist_url"):
        # Serialize retries for the same recommendation, including cached YouTube saves.
        db.query(models.Recommendation).filter_by(recommendation_id=req.recommendation_id).with_for_update().one()
        original = db.get(models.Recommendation, req.recommendation_id)
        ctx = db.get(models.RerollContext, req.recommendation_id)
        result["has_context_tags"] = any(k in TAG_NAMES for k in
                                         [original.activity, original.mood, *(ctx.label_ids if ctx else [])])
        if db.get(models.PlaylistReview, req.preview_id, with_for_update=True) is not None:
            return {**result, "review_id": req.preview_id}
        ids = result.get("saved_song_ids", [])
        db.add(models.PlaylistReview(preview_id=req.preview_id,
                                    owner=connected_preview_owner(session_id, token_row),
                                    recommendation_id=req.recommendation_id, song_ids=ids))
        result["review_id"] = req.preview_id
        log = models.ExportLog(
            recommendation_id=req.recommendation_id,
            playlist_title=req.playlist_title,
            playlist_url=result["playlist_url"],
            saved_song_ids=ids,
            excluded_song_ids=[],
        )
        db.add(log)
        db.flush()
        db.add(models.PlaylistLibraryEntry(preview_id=req.preview_id, export_id=log.export_id))
        db.commit()

    return result
