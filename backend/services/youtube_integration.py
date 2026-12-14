import json
import logging
import os
import re
import time
import unicodedata
from collections import Counter, OrderedDict
from concurrent.futures import Future
from datetime import date, datetime, timedelta, timezone
from functools import lru_cache
from html import unescape
from pathlib import Path
from threading import Lock
from time import monotonic
from types import MappingProxyType


MV_MARKER = re.compile(r"\b(?:official\s+(?:music\s+)?video|m\s*/\s*v|mv|뮤직비디오)\b", re.I)
MV_PREFIX = re.compile(r"^\s*[\[【(]\s*(?:m\s*/\s*v|mv|뮤직비디오)\s*[\]】)]\s*", re.I)
VIDEO_LABEL = re.compile(r"\b(?:official\s+(?:music\s+)?video|official\s+audio|m\s*/\s*v|mv|뮤직비디오)\s*[)\]】]*\s*$", re.I)
ARTIST_TITLE_SEPARATOR = re.compile(r"\s+[-–—:|_]\s+")
VERSION_LABEL = re.compile(
    r"\b(?:live|cover|remix|acoustic|stripped|karaoke|instrumental|sped\s+up|slowed|"
    r"nightcore|fan\s*(?:cam|made|edit)|dance|performance|teaser|reaction|demo|"
    r"lyric(?:s|\s+video)?|reupload|remaster(?:ed)?|version|ver|edit|radio\s+mix)\b|"
    r"라이브|직캠|가사|커버|리믹스|댄스\s*버전|일본어\s*버전|한국어\s*버전",
    re.I,
)
LYRICS_LABELS = {"lyric", "lyrics", "lyric video", "가사"}
LYRICS_SUFFIX = re.compile(r"\s+[\[(]?\s*(?:가사(?:\s*포함)?|lyrics?|lyric\s+video)[)\]]?\s*$", re.I)


def load_sample_tracks(path: Path) -> list[dict]:
    songs = json.loads(path.read_text(encoding="utf-8-sig"))
    return [
        {
            "song_id": song["song_id"],
            "title": song["title"],
            "artists": song["artist"],
        }
        for song in songs
    ]

def build_preview(tracks, find_video):
    savable_tracks = []
    excluded_tracks = []

    for track in tracks:
        video_id, reason = find_video(track)
        if video_id:
            savable_tracks.append({**track, "video_id": video_id})
        else:
            excluded_tracks.append({
                "song_id": track["song_id"],
                "title": track["title"],
                "reason": reason,
            })

    return {
        "savable_tracks": savable_tracks,
        "excluded_tracks": excluded_tracks,
    }


def _track_key(track):
    return track["song_id"], track["title"], tuple(track["artists"])


_registry_lock = Lock()


def _registry_day():
    # Registry dates are Korean calendar dates, including on UTC servers.
    return datetime.now(timezone(timedelta(hours=9))).date()


def _registry_snapshot():
    """Keep one immutable snapshot per file revision and day."""
    path = os.getenv("MUZIT_VIDEO_REGISTRY", str(Path(__file__).with_name("youtube_registry.json"))).strip()
    if not path:
        return {}, frozenset()
    try:
        file = Path(path).resolve()
        stat = file.stat()
        # Multiple tracks can be previewed in parallel on a cold server.
        with _registry_lock:
            return _read_registry(file, stat.st_mtime_ns, stat.st_size, _registry_day())
    except OSError:
        logging.getLogger(__name__).warning("YouTube video registry unavailable")
        return {}, frozenset()


@lru_cache(maxsize=2)
def _read_registry(file, modified, size, today):
    try:
        rows = json.loads(file.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list):
            raise ValueError
        entries, videos, songs = {}, set(), set()
        indexed = set()
        for row in rows:
            key = _track_key(row)
            video = row["video_id"]
            if (type(key[0]) is not int or not isinstance(key[1], str)
                    or not isinstance(row["artists"], list) or not key[2]
                    or not all(isinstance(a, str) for a in key[2])
                    or not re.fullmatch(r"[A-Za-z0-9_-]{11}", video)
                    or key[0] in songs or video in videos):
                raise ValueError
            songs.add(key[0])
            videos.add(video)
            matched = "matched_on" in row
            stamp = row["matched_on" if matched else "verified_on"]
            if 0 <= (today - date.fromisoformat(stamp)).days < 30:
                entries[key] = video
                if matched:
                    indexed.add(video)
        return MappingProxyType(entries), frozenset(indexed)
    except (OSError, KeyError, ValueError, TypeError):
        logging.getLogger(__name__).warning("YouTube video registry missing or invalid")
        return {}, frozenset()


def load_video_registry():
    return _registry_snapshot()[0]


def _export_registry(youtube, tracks):
    """Recheck metadata-only IDs together before export. Missing videos use normal matching."""
    entries, indexed = _registry_snapshot()
    selected = {key: entries[key] for key in map(_track_key, tracks) if key in entries}
    check = [v for v in selected.values() if v in indexed]
    available = set()
    for start in range(0, len(check), 50):
        result = youtube.videos().list(
            part="status,contentDetails", id=",".join(check[start:start + 50]),
            fields="items(id,status(privacyStatus,uploadStatus),contentDetails(regionRestriction))",
        ).execute()
        for item in result.get("items", []):
            status = item.get("status", {})
            region = item.get("contentDetails", {}).get("regionRestriction", {})
            if (status.get("privacyStatus") == "public" and status.get("uploadStatus") == "processed"
                    and "KR" not in region.get("blocked", [])
                    and ("allowed" not in region or "KR" in region["allowed"])):
                available.add(item["id"])
    return {k: v for k, v in selected.items() if v not in indexed or v in available}


def preview_youtube_tracks(youtube, tracks, verified_channels, *, report=None, review=None, cache_scope=None):
    """Match tracks in input order, with optional verified channel mappings."""
    tracks = list(tracks)
    registry = _export_registry(youtube, tracks)
    return build_preview(tracks, lambda track: find_video(
        youtube, track, verified_channels, report, review, registry=registry, cache_scope=cache_scope))


def make_search_query(track):
    return " ".join([*track["artists"], track["title"]])


def make_alternate_query(track):
    # Split only titles with an explicit separator, such as "원제 / Alias (번역)".
    titles = re.split(r"\s+/\s+", track["title"], maxsplit=1)
    if len(titles) == 1:
        return None

    alternate_title = re.sub(r"\s+\([^()]*\)$", "", titles[1]).strip()
    if alternate_title:
        return " ".join([*track["artists"], alternate_title])
    return None


def normalize(text):
    text = unicodedata.normalize("NFKC", unescape(text)).casefold()
    return " ".join(re.findall(r"[^\W_]+", text))


def names_with_aliases(text):
    names = {normalize(text)}
    for part in re.split(r"\s+/\s+", text):
        names.add(normalize(part))
        if alias := re.fullmatch(r"(.+?)\s*\(([^()]+)\)\s*", part):
            names.update(normalize(name) for name in alias.groups())
    return names - {""}


def title_parts(title, artists):
    title = MV_PREFIX.sub("", title)
    title = VIDEO_LABEL.sub("", title).rstrip(" ([【-–—")
    parts = ARTIST_TITLE_SEPARATOR.split(title, maxsplit=1)
    artist_in_title = len(parts) == 2 and bool(names_with_aliases(parts[0]) & artists)
    song_title = parts[1] if artist_in_title else title
    names = {normalize(song_title)}
    base_title = normalize(LYRICS_SUFFIX.sub("", song_title))
    # Recognize romanizations such as 나팔바지(NAPAL BAJI) for automatic matching.
    if alias := re.fullmatch(r"(.+?)\s*\(([^()]+)\)\s*", song_title):
        base_title, parenthetical = map(normalize, alias.groups())
        if base_title and parenthetical and base_title.isascii() != parenthetical.isascii():
            names.add(base_title)
    return names, base_title, artist_in_title, song_title


def rank_video(item, details, artists, title_names, expected_channel, requested_versions):
    snippet = item["snippet"]
    heading = unicodedata.normalize("NFKC", unescape(snippet["title"]))
    channel = normalize(snippet["channelTitle"])
    video_titles, base_title, artist_in_title, version_text = title_parts(heading, artists)
    exact_title = bool(title_names & video_titles)
    is_mv = bool(MV_MARKER.search(heading))
    channel_names = {
        name for artist in artists
        for name in (artist, f"official {artist}", f"{artist} official",
                     f"official{artist}", f"{artist}official", f"{artist}vevo", f"{artist} vevo")
    }
    topic_channel = any(channel in (f"{artist} topic", f"topic {artist}") for artist in artists)
    configured_channel = expected_channel is not None and (
        snippet.get(expected_channel[0]) == expected_channel[1]
    )
    known_artist = channel in channel_names or topic_channel or configured_channel
    mentioned_artist = known_artist or artist_in_title
    versions = {normalize(label) for label in VERSION_LABEL.findall(version_text)}
    version_matches = versions == requested_versions
    is_on_demand = snippet.get("liveBroadcastContent", "none") == "none"
    review_version_matches = is_on_demand and (
        versions - LYRICS_LABELS == requested_versions - LYRICS_LABELS
    )
    description = details.get("snippet", {}).get("description", snippet.get("description", ""))
    auto_generated = bool(re.search(r"(?mi)^\s*auto-generated by youtube\.?\s*$", description))
    licensed = details.get("contentDetails", {}).get("licensedContent") is True

    confidence = 0
    if exact_title and version_matches and is_on_demand:
        if topic_channel and auto_generated and licensed:
            confidence = 3
        elif is_mv and configured_channel:
            confidence = 2
        elif is_mv and channel in channel_names and licensed:
            confidence = 1
    title_matches = exact_title or base_title in title_names
    topic_label = channel.endswith(" topic") or channel.startswith("topic ")
    preferred_format = exact_title and (topic_label or (is_mv and mentioned_artist)) and not (
        versions & LYRICS_LABELS
    )
    suggestable = preferred_format and (mentioned_artist or (topic_label and auto_generated))
    review_score = (title_matches, preferred_format, mentioned_artist, suggestable)
    views = int(details.get("statistics", {}).get("viewCount", 0))
    return confidence, review_version_matches, review_score, views


def matching_details(youtube, items):
    result = youtube.videos().list(
        part="snippet,contentDetails,statistics",
        id=",".join(item["id"]["videoId"] for item in items),
    ).execute()
    return {video["id"]: video for video in result.get("items", [])}


class SearchCache:
    """Share a lookup across concurrent preview/export requests, never a user's choice."""

    def __init__(self, ttl=1800, capacity=512):
        self.ttl, self.capacity = ttl, capacity
        self.lock = Lock()
        self.results = OrderedDict()
        self.pending = {}

    def get(self, key, fetch):
        with self.lock:
            now = monotonic()
            while self.results and next(iter(self.results.values()))[0] <= now:
                self.results.popitem(last=False)
            if key in self.results:
                return self.results[key][1]
            future = self.pending.get(key)
            leader = future is None
            if leader:
                future = self.pending[key] = Future()
        if not leader:
            return future.result()
        try:
            value = fetch()
            with self.lock:
                self.results[key] = (monotonic() + self.ttl, value)
                if len(self.results) > self.capacity:
                    self.results.popitem(last=False)
            future.set_result(value)
            return value
        except BaseException as exc:
            future.set_exception(exc)
            raise
        finally:
            with self.lock:
                self.pending.pop(key, None)


search_cache = SearchCache()


def search_candidates(youtube, track, report):
    query = make_search_query(track)
    items = search_items(youtube, query, report)
    if not items:
        alternate_query = make_alternate_query(track)
        if alternate_query and alternate_query != query:
            items = search_items(youtube, alternate_query, report)
    items = list({item["id"]["videoId"]: item for item in items}.values())
    return items, matching_details(youtube, items) if items else {}


def find_video(youtube, track, verified_channels, report, review=None, *, registry=None,
               cache_scope=None, lookup=None):
    if registry is None:
        registry = load_video_registry()
    if registry:
        video = registry.get(_track_key(track))
        if video:
            return video, None
    if os.getenv("MUZIT_REGISTERED_ONLY") == "1":
        return None, "사전에 확인된 영상이 없어 이번 저장에서 제외됐어요."
    artists = set().union(*(names_with_aliases(name) for name in track["artists"]))
    if not artists:
        return None, "가수 정보 없음"

    def fetch():
        return lookup(track) if lookup else search_candidates(youtube, track, report)

    if cache_scope:
        items, details = search_cache.get((cache_scope, _track_key(track)), fetch)
    else:
        items, details = fetch()
    if not items:
        return None, "검색 결과 없음"

    title = unicodedata.normalize("NFKC", unescape(track["title"]))
    title_names = names_with_aliases(title)
    requested_versions = {normalize(label) for label in VERSION_LABEL.findall(title)}
    expected_channel = verified_channels.get(track["artists"][0])
    ranked = []
    for item in items:
        video_id = item["id"]["videoId"]
        if video_id in details:
            rank = rank_video(item, details[video_id], artists, title_names, expected_channel, requested_versions)
            ranked.append((rank, item))
    ranked.sort(key=lambda entry: entry[0], reverse=True)
    if not ranked:
        return None, "검색된 영상 정보를 확인할 수 없음"

    best_confidence = ranked[0][0][0]
    tied = best_confidence > 0 and sum(rank[0] == best_confidence for rank, _ in ranked) > 1
    if best_confidence and not tied:
        return ranked[0][1]["id"]["videoId"], None

    candidates = [{**item, "view_count": rank[3]} for rank, item in ranked]
    if review is not None:
        best_rank = ranked[0][0]
        if not tied and best_rank[1] and best_rank[2][3] and (
            len(ranked) == 1 or ranked[1][0][:3] != best_rank[:3]
        ):
            candidates[0]["suggested"] = True
        video_id = review(track, candidates)
        if any(item["id"]["videoId"] == video_id for item in candidates):
            return video_id, None
    elif report is not None:
        report(f"검토할 후보: {track['title']}")
        for item in candidates:
            snippet = item["snippet"]
            report(
                f"  {unescape(snippet['title'])} | {unescape(snippet['channelTitle'])} | "
                f"{item['id']['videoId']} | 조회수 {item['view_count']:,}"
            )
    if tied:
        return None, "신뢰도가 같은 공식 영상 후보가 여러 개라 검토 필요"
    return None, "곡·가수·버전 또는 공식 근거를 확인하지 못해 검토 필요"


def search_items(youtube, query, report):
    if report is not None:
        report(f"검색어: {query}")
    result = youtube.search().list(
        part="snippet",
        type="video",
        q=query,
        maxResults=5,
    ).execute()
    return result.get("items", [])


def read_playlist_video_ids(youtube, playlist_id):
    entries = []
    page_token = None
    while True:
        page = youtube.playlistItems().list(
            part="snippet", playlistId=playlist_id, maxResults=50, pageToken=page_token,
        ).execute()
        entries.extend(item["snippet"] for item in page.get("items", []))
        page_token = page.get("nextPageToken")
        if not page_token:
            break
    entries.sort(key=lambda entry: entry["position"])
    return [entry["resourceId"]["videoId"] for entry in entries]


def save_private_playlist(youtube, video_ids, *, title):
    """Save the confirmed videos in order and return the playlist and verification result."""
    if not video_ids:
        raise ValueError("저장 가능한 곡이 없습니다.")
    expected_ids = list(video_ids)

    playlist = youtube.playlists().insert(
        part="snippet,status",
        body={"snippet": {"title": title}, "status": {"privacyStatus": "private"}},
    ).execute()
    playlist_id = playlist["id"]
    url = f"https://www.youtube.com/playlist?list={playlist_id}"

    if playlist.get("status", {}).get("privacyStatus") != "private":
        raise RuntimeError(f"비공개 상태를 확인할 수 없습니다. 재생목록: {url}")

    for video_id in expected_ids:
        try:
            youtube.playlistItems().insert(
                part="snippet",
                body={"snippet": {
                    "playlistId": playlist_id,
                    "resourceId": {"kind": "youtube#video", "videoId": video_id},
                }},
            ).execute()
        except Exception:
            # A failed response can arrive after YouTube has added the video.
            # Read back the playlist before reporting the result.
            break
    try:
        for delay in (0, 1, 2, 4):
            if delay:
                time.sleep(delay)
            actual_ids = read_playlist_video_ids(youtube, playlist_id)
            if actual_ids == expected_ids:
                break
    except Exception as error:
        raise RuntimeError(f"저장 도중 오류가 발생했습니다. 재생목록을 확인하세요: {url}") from error

    return {
        "playlist_id": playlist_id,
        "playlist_url": url,
        "saved_count": len(actual_ids),
        "order_verified": actual_ids == expected_ids,
        "actual_video_ids": actual_ids,
    }


def save_youtube_preview(youtube, preview, *, title):
    """Convert a saved server-side preview into the web save response."""
    tracks = preview["savable_tracks"]
    excluded_count = len(preview["excluded_tracks"])
    if not tracks:
        return {
            "status": "failed",
            "playlist_url": None,
            "saved_count": 0,
            "excluded_count": excluded_count,
            "failed_tracks": [],
            "reason": "저장 가능한 곡이 없습니다.",
        }

    saved = save_private_playlist(youtube, [track["video_id"] for track in tracks], title=title)
    remaining_ids = Counter(saved["actual_video_ids"])
    failed_tracks = []
    matched_ids = []
    for track in tracks:
        video_id = track["video_id"]
        if remaining_ids[video_id]:
            remaining_ids[video_id] -= 1
            matched_ids.append(int(track["song_id"]))
        else:
            failed_tracks.append({
                "song_id": track["song_id"],
                "reason": "저장 후 재생목록에서 이 곡을 확인할 수 없습니다.",
            })

    result = {
        "status": "failed",
        "playlist_url": saved["playlist_url"],
        "saved_count": len(matched_ids),
        "saved_song_ids": matched_ids,
        "excluded_count": excluded_count,
        "failed_tracks": failed_tracks,
        "order_verified": saved["order_verified"],
    }
    if saved["order_verified"]:
        result["status"] = "success"
    elif 0 < len(matched_ids) < len(tracks):
        result["status"] = "partial_success"
    else:
        result["reason"] = "저장 후 재생목록이 미리보기와 일치하지 않습니다."
    return result


if __name__ == "__main__":
    sample_path = Path(__file__).with_name("10sample.json")
    tracks = load_sample_tracks(sample_path)[:3]

    def fake_find_video(track):
        if track["song_id"] == tracks[1]["song_id"]:
            return None, "테스트용 제외: 버전을 확인하기 어려움"
        return f"test-video-{track['song_id']}", None

    preview = build_preview(tracks, fake_find_video)
    print(json.dumps(preview, ensure_ascii=False, indent=2))
