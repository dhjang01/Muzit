import os
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from google.auth import api_key
from google.auth.exceptions import GoogleAuthError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from database import get_db
from models import PublicTastePlaylist, TastePlaylist, TasteSurvey, YoutubeToken
from routers.exports import connected_preview_owner, get_youtube_client
from services.playlist_import import playlist_id_from_url, read_matches
from services.taste import artist_index, catalog, legacy_songs
from functools import lru_cache
from heapq import nsmallest
import unicodedata
from fastapi import Query
from team5_session import require_test_session

router = APIRouter(prefix="/preferences", tags=["Preferences"])
PLAYLIST_TABLES = (PublicTastePlaylist, TastePlaylist)


def read_profile(db, session_id):
    survey = db.get(TasteSurvey, session_id)
    lists = [entry for table in PLAYLIST_TABLES for entry in db.query(table).filter_by(session_id=session_id)]
    return {
        "song_ids": survey.song_ids if survey else [],
        "artists": survey.artists if survey else [],
        "playlists": [p.selected_ids for p in lists if p.selected_ids],
    }


@router.get("")
def preferences(db: Session = Depends(get_db), session_id: str = Depends(require_test_session)):
    return read_profile(db, session_id)


@router.get("/catalog")
def options():
    return [{"song_id": s["song_id"], "title": s["title"], "artist": s["artist"]}
            for s in catalog()[0].values()]


def fold(value):
    return unicodedata.normalize("NFKC", value).casefold().strip()


@lru_cache(maxsize=1)
def search_index():
    songs = catalog()[0]
    rows = []
    for sid, song in songs.items():
        rows.append(({"key": f"s:{sid}", "name": song["title"], "artists": song["artist"]},
                     fold(song["title"]), tuple(map(fold, song["artist"])), song.get("playlist_count") or 0))
    for artist, ids in artist_index().items():
        rows.append(({"key": f"a:{artist}", "name": artist, "artists": []}, fold(artist), (),
                     max(songs[i].get("playlist_count") or 0 for i in ids)))
    return rows


@lru_cache(maxsize=256)
def search_items(query, songs_only):
    def matches():
        for i, (item, name, artists, popularity) in enumerate(search_index()):
            if songs_only and item["key"].startswith("a:"):
                continue
            if query == name:
                rank = 0
            elif name.startswith(query):
                rank = 1
            elif query in name:
                rank = 2
            elif any(query in a for a in artists):
                rank = 3
            else:
                continue
            yield rank, -popularity, i
    rows = search_index()
    return [rows[i][0] for _, _, i in nsmallest(10, matches())]


@router.get("/search")
def search(q: str = Query(max_length=200), songs_only: bool = False):
    return search_items(fold(q), songs_only) if q.strip() else []


@router.post("/lookup")
def lookup(ids: list[int]):
    songs = catalog()[0]
    return [{"song_id": i, "title": song["title"], "artist": song["artist"]}
            for i in dict.fromkeys(ids) if (song := songs.get(i) or legacy_songs().get(i))]


class Survey(BaseModel):
    song_ids: list[int]
    artists: list[str]


def validate_choices(req, saved_ids=(), saved_artists=()):
    songs = catalog()[0]
    known_artists = artist_index().keys()
    ids, artists = list(dict.fromkeys(req.song_ids)), list(dict.fromkeys(req.artists))
    if set(ids).difference(songs, saved_ids) or set(artists).difference(known_artists, saved_artists):
        raise HTTPException(400, "목록에 있는 곡이나 가수를 선택해 주세요.")
    return ids, artists


@router.put("/survey")
def save_survey(req: Survey, db: Session = Depends(get_db), session_id: str = Depends(require_test_session)):
    existing = db.get(TasteSurvey, session_id)
    ids, artists = validate_choices(req, existing.song_ids if existing else (), existing.artists if existing else ())
    count = len(ids) + len(artists)
    if existing is None and not 2 <= count <= 3:
        raise HTTPException(400, "처음에는 곡이나 가수를 합쳐 2~3개 골라 주세요.")
    if not count:
        raise HTTPException(400, "한 개 이상 선택하거나 내 취향 초기화를 이용해 주세요.")
    survey = TasteSurvey(session_id=session_id, song_ids=ids, artists=artists)
    try:
        db.merge(survey)
        db.commit()
    except IntegrityError:  # Concurrent first submission for the same session.
        db.rollback()
        db.merge(survey)
        db.commit()
    return read_profile(db, session_id)


@router.put("")
def edit_preferences(req: Survey, db: Session = Depends(get_db), session_id: str = Depends(require_test_session)):
    survey = db.get(TasteSurvey, session_id, with_for_update=True)
    playlists = [entry for table in PLAYLIST_TABLES
                 for entry in db.query(table).filter_by(session_id=session_id).with_for_update()]
    imported = {sid for entry in playlists for sid in entry.selected_ids}
    if not (survey or imported):
        raise HTTPException(409, "홈에서 취향을 먼저 저장해 주세요.")

    # Keep retained imports attached to their playlist instead of promoting them to survey seeds.
    direct = set(survey.song_ids) if survey else set()
    ids, artists = validate_choices(req, direct | imported, survey.artists if survey else ())
    if not (ids or artists):
        raise HTTPException(400, "한 개 이상 선택하거나 내 취향 초기화를 이용해 주세요.")
    kept = set(ids)
    for entry in playlists:
        removed = set(entry.selected_ids) - kept
        if removed:
            entry.selected_ids = [sid for sid in entry.selected_ids if sid in kept]
            entry.omitted_ids = sorted(set(entry.omitted_ids) | removed)
            entry.preview_id = uuid4().hex  # An older preview must not restore a removed song.
    direct_ids = [sid for sid in ids if sid in direct or sid not in imported]
    if survey or direct_ids or artists:
        db.merge(TasteSurvey(session_id=session_id, song_ids=direct_ids, artists=artists))
    db.commit()
    return read_profile(db, session_id)


@router.delete("")
def reset_preferences(db: Session = Depends(get_db), session_id: str = Depends(require_test_session)):
    for table in PLAYLIST_TABLES:
        db.query(table).filter_by(session_id=session_id).delete()
    db.query(TasteSurvey).filter_by(session_id=session_id).delete()
    db.commit()
    return {"reset": True}


class PlaylistLink(BaseModel):
    url: str


def read_public_matches(key, pid):
    youtube = build("youtube", "v3", credentials=api_key.Credentials(key))
    try:
        return read_matches(youtube, pid)
    except HttpError as exc:
        reasons = {item.get("reason") for item in exc.error_details if isinstance(item, dict)}
        if exc.resp.status == 404 or reasons & {"playlistItemsNotAccessible", "playlistForbidden"}:
            # YouTube can hide private playlists behind the same response as a missing link.
            return None
        raise


def connection(db, session_id, *, lock=False):
    query = db.query(YoutubeToken).filter_by(user_id=session_id)
    row = (query.with_for_update() if lock else query).first()
    if not row or not row.access_token:
        raise HTTPException(401, "YouTube에 먼저 로그인해 주세요.")
    return row


@router.post("/playlist/preview")
def preview(req: PlaylistLink, db: Session = Depends(get_db), session_id: str = Depends(require_test_session)):
    try:
        pid = playlist_id_from_url(req.url)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    key = os.getenv("YOUTUBE_API_KEY", "").strip()
    owner = None
    try:
        matches = read_public_matches(key, pid) if key else None
        if matches is None:
            account = db.get(YoutubeToken, session_id)
            if not account or not account.access_token:
                if not key:
                    raise HTTPException(503, "서버에 YOUTUBE_API_KEY를 설정해야 공개·일부 공개 목록을 불러올 수 있어요.")
                raise HTTPException(401, detail={
                    "code": "playlist_login_required",
                    "message": "링크로 재생목록을 찾지 못했어요. 비공개 목록이라면 볼 수 있는 YouTube 계정으로 로그인해 주세요. 링크 주소도 확인해 주세요.",
                })
            owner = connected_preview_owner(session_id, account)
            youtube = get_youtube_client(account)
            db.rollback()
            matches = read_matches(youtube, pid)
        ids, total, matched_items = matches
    except HttpError as exc:
        if exc.resp.status in (400, 403, 404, 429):
            message = ("로그인한 계정의 재생목록 접근 권한과 링크를 확인해 주세요." if owner
                       else "YouTube API 키의 설정, API 사용 설정 및 할당량을 확인해 주세요.")
            raise HTTPException(400, message) from None
        raise HTTPException(502, "YouTube에서 목록을 읽지 못했어요. 잠시 후 다시 시도해 주세요.") from exc
    except (GoogleAuthError, OSError) as exc:
        raise HTTPException(502, "YouTube 연결을 확인하고 다시 시도해 주세요.") from exc

    if owner and connected_preview_owner(session_id, connection(db, session_id, lock=True)) != owner:
        raise HTTPException(409, "YouTube 계정이 변경됐어요. 다시 가져와 주세요.")
    table = TastePlaylist if owner else PublicTastePlaylist
    pk = (session_id, pid)
    public = db.get(PublicTastePlaylist, pk, with_for_update=True)
    private = db.get(TastePlaylist, pk, with_for_update=True)
    entry, previous = (private, public) if owner else (public, private)
    if entry is None:
        entry = table(session_id=session_id, playlist_id=pid, selected_ids=[], omitted_ids=[])
        db.add(entry)
    preview_id = uuid4().hex
    entry.preview_id, entry.matched_ids = preview_id, ids
    if previous:
        previous.preview_id = uuid4().hex
    omitted = set(previous.omitted_ids if previous and previous.selected_ids else entry.omitted_ids)
    default_ids = [sid for sid in ids if sid not in omitted]
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "재생목록이 변경됐어요. 다시 불러와 주세요.") from exc
    return {"playlist_id": pid, "preview_id": preview_id, "song_ids": ids, "default_ids": default_ids,
            "total": total, "unmatched": total - matched_items, "duplicates": matched_items - len(ids)}


class PlaylistSelection(BaseModel):
    playlist_id: str
    preview_id: str
    song_ids: list[int]


@router.put("/playlist")
def apply_playlist(req: PlaylistSelection, db: Session = Depends(get_db), session_id: str = Depends(require_test_session)):
    pk = (session_id, req.playlist_id)
    private_preview = db.query(TastePlaylist.preview_id).filter_by(
        session_id=session_id, playlist_id=req.playlist_id, preview_id=req.preview_id,
    ).first()
    if private_preview:
        connection(db, session_id, lock=True)
    public = db.get(PublicTastePlaylist, pk, with_for_update=True)
    private = db.get(TastePlaylist, pk, with_for_update=True)
    if public and public.preview_id == req.preview_id:
        entry, previous = public, private
    elif private_preview and private and private.preview_id == req.preview_id:
        entry, previous = private, public
    else:
        raise HTTPException(409, "재생목록을 다시 불러와 주세요.")
    if set(req.song_ids) - set(entry.matched_ids):
        raise HTTPException(400, "이번 재생목록에서 찾은 곡만 선택할 수 있어요.")
    entry.selected_ids = list(dict.fromkeys(req.song_ids))
    entry.omitted_ids = sorted(set(entry.matched_ids) - set(req.song_ids))
    if previous:
        db.delete(previous)
    db.commit()
    return read_profile(db, session_id)

