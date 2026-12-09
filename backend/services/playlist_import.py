import re
from functools import lru_cache
from html import unescape
from urllib.parse import parse_qs, urlsplit

from services.taste import catalog
from services.youtube_integration import (ARTIST_TITLE_SEPARATOR, MV_PREFIX, VIDEO_LABEL, names_with_aliases, normalize, title_parts)


def playlist_id_from_url(url):
    parts = urlsplit(url.strip())
    hosts = {"youtube.com", "www.youtube.com", "music.youtube.com", "m.youtube.com", "youtu.be"}
    ids = parse_qs(parts.query).get("list", [])
    if (parts.scheme not in {"http", "https"} or parts.hostname not in hosts
            or len(ids) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", ids[0])):
        raise ValueError("YouTube 또는 YouTube Music에서 복사한 재생목록 링크를 입력해 주세요.")
    return ids[0]


@lru_cache(maxsize=1)
def title_index():
    by_title = {}
    for sid, song in catalog()[0].items():
        for name in names_with_aliases(song["title"]):
            by_title.setdefault(name, []).append(sid)
    return by_title


def match_song(snippet):
    heading = unescape(snippet.get("title", ""))
    # playlistItems.channelTitle is the playlist owner, not the video's artist.
    channel = normalize(snippet.get("videoOwnerChannelTitle", ""))
    matches = []
    cleaned = VIDEO_LABEL.sub("", MV_PREFIX.sub("", heading)).rstrip(" ([【-–—")
    parts = ARTIST_TITLE_SEPARATOR.split(cleaned, maxsplit=1)
    keys = title_parts(heading, set())[0]
    if len(parts) == 2:
        keys |= title_parts(heading, names_with_aliases(parts[0]))[0]
    candidates = {sid for key in keys for sid in title_index().get(key, ())}
    for sid in candidates:
        song = catalog()[0][sid]
        artists = set().union(*(names_with_aliases(a) for a in song["artist"]))
        if "스웨덴세탁소" in artists:
            artists.add("sweden laundry")
        titles, _, artist_in_title, _ = title_parts(heading, artists)
        artist_channel = any(channel in {a, f"{a} topic", f"official{a}", f"{a}vevo"} for a in artists)
        if (artist_in_title or artist_channel) and titles & names_with_aliases(song["title"]):
            matches.append(song["song_id"])
    return matches[0] if len(matches) == 1 else None


def read_matches(youtube, playlist_id):
    total = matched_items = 0
    matched = {}
    token = None
    while True:
        page = youtube.playlistItems().list(
            part="snippet", playlistId=playlist_id, maxResults=50, pageToken=token,
            fields="nextPageToken,items(snippet(title,videoOwnerChannelTitle))",
        ).execute()
        for item in page.get("items", []):
            total += 1
            sid = match_song(item.get("snippet", {}))
            if sid is not None:
                matched[sid] = None
                matched_items += 1
        token = page.get("nextPageToken")
        if not token:
            return list(matched), total, matched_items
