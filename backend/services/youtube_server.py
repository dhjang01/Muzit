"""Server entry points for the first YouTube integration test."""

import json
import secrets
import sqlite3
import time
from contextlib import closing
from html import unescape
from pathlib import Path
from uuid import uuid4

from google_auth_oauthlib.flow import Flow

if __package__:
    from .youtube_integration import preview_youtube_tracks, save_youtube_preview
else:
    from youtube_integration import preview_youtube_tracks, save_youtube_preview


SAVE_SCOPE = "https://www.googleapis.com/auth/youtube.force-ssl"
VERIFIED_CHANNELS = json.loads(
    Path(__file__).with_name("youtube_config.json").read_text(encoding="utf-8")
)["verified_channels"]


def preview_response(preview_id, preview):
    return {
        "preview_id": preview_id,
        "savable_tracks": [
            {key: track[key] for key in ("song_id", "title", "artists")}
            for track in preview["savable_tracks"]
        ],
        "review_tracks": preview.get("review_tracks", []),
        "excluded_tracks": preview["excluded_tracks"],
    }


def start_youtube_auth(client_file, redirect_uri):
    """Return the Google login URL and state to keep in the initiating user session."""
    flow = Flow.from_client_secrets_file(
        str(client_file), scopes=[SAVE_SCOPE], redirect_uri=redirect_uri,
        autogenerate_code_verifier=True,
    )
    url, state = flow.authorization_url(access_type="offline", prompt="consent")
    return url, {"state": state, "code_verifier": flow.code_verifier, "expires_at": time.time() + 600}


def finish_youtube_auth(client_file, redirect_uri, pending, *, state, code):
    """Exchange the callback code after the server consumes pending session state."""
    if (
        not pending or not state or not code or pending["expires_at"] <= time.time()
        or not secrets.compare_digest(state, pending["state"])
    ):
        raise ValueError("YouTube 로그인 요청이 만료되었거나 일치하지 않습니다.")
    flow = Flow.from_client_secrets_file(
        str(client_file), scopes=[SAVE_SCOPE], redirect_uri=redirect_uri,
        state=pending["state"], code_verifier=pending["code_verifier"],
    )
    flow.fetch_token(code=code, timeout=20)
    return flow.credentials


class YouTubeExports:
    def __init__(self, database_path):
        self.database_path = database_path
        with closing(sqlite3.connect(self.database_path)) as db, db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS youtube_export_previews (
                    id TEXT PRIMARY KEY,
                    owner TEXT NOT NULL,
                    expires_at REAL NOT NULL,
                    preview TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'ready',
                    result TEXT
                )
            """)

    def preview(self, youtube, owner, tracks, *, verified_channels=None, recommendation_id=None):
        if verified_channels is None:
            verified_channels = VERIFIED_CHANNELS
        review_tracks = []

        def collect_review(track, items):
            candidates = [
                {
                    "video_id": item["id"]["videoId"],
                    "title": unescape(item["snippet"]["title"]),
                    "channel": unescape(item["snippet"]["channelTitle"]),
                    "view_count": item["view_count"],
                }
                for item in items
            ]
            review_tracks.append({
                **track,
                "candidates": candidates,
                "suggested_video_id": next(
                    (item["id"]["videoId"] for item in items if item.get("suggested")), None
                ),
            })

        preview = preview_youtube_tracks(youtube, tracks, verified_channels, review=collect_review)
        pending_ids = {track["song_id"] for track in review_tracks}
        preview["excluded_tracks"] = [
            track for track in preview["excluded_tracks"] if track["song_id"] not in pending_ids
        ]
        preview["review_tracks"] = review_tracks
        preview["track_order"] = [track["song_id"] for track in tracks]
        preview["recommendation_id"] = recommendation_id
        preview_id = uuid4().hex
        with closing(sqlite3.connect(self.database_path)) as db, db:
            db.execute(
                "INSERT INTO youtube_export_previews (id, owner, expires_at, preview) VALUES (?, ?, ?, ?)",
                (preview_id, owner, time.time() + 1800, json.dumps(preview, ensure_ascii=False)),
            )
        return preview_response(preview_id, preview)

    def confirm(self, owner, preview_id, *, apply_suggestions, choices):
        with closing(sqlite3.connect(self.database_path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT expires_at, preview, state FROM youtube_export_previews WHERE id = ? AND owner = ?",
                (preview_id, owner),
            ).fetchone()
            if row is None or row[0] <= time.time():
                raise ValueError("저장 전 확인 목록을 다시 만들어 주세요.")
            if row[2] != "ready":
                raise ValueError("저장 단계에 들어간 목록은 변경할 수 없습니다.")

            preview = json.loads(row[1])
            review_tracks = preview.get("review_tracks", [])
            if not review_tracks:
                raise ValueError("검토할 곡이 없거나 이미 확정한 목록입니다.")
            if choices.keys() - {track["song_id"] for track in review_tracks}:
                raise ValueError("이 미리보기에서 검토할 수 없는 곡이 포함되어 있습니다.")

            for track in review_tracks:
                suggestion = track["suggested_video_id"] if apply_suggestions else None
                video_id = choices.get(track["song_id"], suggestion)
                if video_id is None:
                    preview["excluded_tracks"].append({
                        "song_id": track["song_id"], "title": track["title"],
                        "reason": "미리보기에서 영상 후보를 선택하지 않음",
                    })
                    continue
                if video_id not in {candidate["video_id"] for candidate in track["candidates"]}:
                    raise ValueError(f"{track['title']}의 미리보기 후보에 없는 영상입니다.")
                preview["savable_tracks"].append({
                    "song_id": track["song_id"], "title": track["title"],
                    "artists": track["artists"], "video_id": video_id,
                })

            order = {song_id: index for index, song_id in enumerate(preview["track_order"])}
            preview["savable_tracks"].sort(key=lambda track: order[track["song_id"]])
            preview["excluded_tracks"].sort(key=lambda track: order[track["song_id"]])
            preview["review_tracks"] = []
            db.execute(
                "UPDATE youtube_export_previews SET preview = ? WHERE id = ?",
                (json.dumps(preview, ensure_ascii=False), preview_id),
            )
        return preview_response(preview_id, preview)

    def save(self, youtube, owner, preview_id, *, title="Team5 추천 재생목록", recommendation_id=None):
        with closing(sqlite3.connect(self.database_path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT expires_at, preview, state, result FROM youtube_export_previews WHERE id = ? AND owner = ?",
                (preview_id, owner),
            ).fetchone()
            if row is None or row[0] <= time.time():
                raise ValueError("저장 전 확인 목록을 다시 만들어 주세요.")
            _, raw_preview, state, raw_result = row
            preview = json.loads(raw_preview)
            if recommendation_id is not None and preview.get("recommendation_id") != recommendation_id:
                raise ValueError("미리보기와 추천 목록이 일치하지 않습니다.")
            if state == "finished":
                return json.loads(raw_result)
            if state != "ready":
                raise RuntimeError("이 목록의 저장이 진행 중이거나 결과 확인이 필요합니다.")
            if preview.get("review_tracks"):
                raise ValueError("검토할 곡을 확정하거나 제외한 뒤 저장해 주세요.")
            db.execute("UPDATE youtube_export_previews SET state = 'saving' WHERE id = ?", (preview_id,))

        # If a write has an uncertain outcome, retain the claim instead of creating
        # a second playlist when the client sends the same request again.
        result = save_youtube_preview(youtube, preview, title=title)
        with closing(sqlite3.connect(self.database_path)) as db, db:
            db.execute(
                "UPDATE youtube_export_previews SET state = 'finished', result = ? WHERE id = ?",
                (json.dumps(result, ensure_ascii=False), preview_id),
            )
        return result
