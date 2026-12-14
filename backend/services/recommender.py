import os
import uuid
from functools import lru_cache

from services.melon_classifier import BY_ID
from services.team_recommender import ACTIVITY_LABELS, MOOD_LABELS, Recommender, TAG_IDX
from services.taste import catalog, load_songs, profile_signals
from services.youtube_integration import load_video_registry

TAG_NAMES = {**ACTIVITY_LABELS, **MOOD_LABELS}
TAG_NAMES.update(study="집중", work="집중", drive="이동")
GENRES = {"ost": ["OST"], "hiphop": ["랩/힙합"], "rock": ["록/메탈"], "rnb": ["R&B/Soul"], "soul": ["R&B/Soul"],
          "indie": ["인디음악"], "electronic": ["일렉트로니카", "EDM"], "pop": ["POP"]}
# Labels without their own song score, applied through the score tag that their source tags were
# folded into when songs.json was built (make_sample.py TAG_MAP). Rule: at least two of the label's
# source tags fall into exactly one score tag. Evidence (source tags in that score tag / all):
# walk→운동 4/5, sleep→휴식 10/12, read→집중 3/4, cafe→집중 2/8, warm→차분한 2/7,
# relaxed→차분한 2/6, breakup→슬픈 2/5. Split or single-tag cases (comfort, refreshing, uplift)
# and labels with no folded tags (time, season, weather, ...) stay as replacement questions.
LABEL_PROXY = {"walk": "exercise", "sleep": "rest", "read": "focus", "cafe": "focus",
               "warm": "calm", "relaxed": "calm", "breakup": "sad"}


class RecommendationError(ValueError):
    pass


@lru_cache(maxsize=1)
def engine():
    return Recommender(load_songs())


def resolve_conditions(activity, mood, label_ids):
    rec = engine()
    tags, groups, unmatched = [], [], []
    if (activity and activity not in ACTIVITY_LABELS and activity not in {"study", "work", "drive", "cafe"}) or (
        mood and mood not in MOOD_LABELS and mood not in {"emotional", "sentimental", "flutter"}
    ):
        raise RecommendationError("지원하지 않는 활동 또는 분위기예요.")
    for key in dict.fromkeys(k for k in [activity, mood, *(label_ids or [])] if k):
        if key == "emotional":
            key = "sentimental"
        if key not in BY_ID:
            raise RecommendationError("지원하지 않는 추천 라벨이에요.")
        tag = TAG_NAMES.get(LABEL_PROXY.get(key, key))
        if tag:
            if tag not in tags:
                tags.append(tag)
            continue
        row = BY_ID[key]
        names = GENRES.get(key, [row["label"]] if row["dimension"] == "장르" else [])
        group = [len(TAG_IDX) + rec.genre_list.index(g) for g in names if g in rec.genre_list]
        if group and group not in groups:
            groups.append(group)
        elif not group:
            unmatched.append(row["label"])
    return tags, groups, unmatched


def prefer_registered_exploration():
    mode = os.getenv("MUZIT_PREFER_REGISTERED_EXPLORATION", "0")
    # Temporary presentation rollout. Explicit 0/1 still overrides the deployment default.
    return mode == "1" or (
        mode == "public-demo"
        and os.getenv("YOUTUBE_REDIRECT_URI") == "https://muzit.duckdns.org/auth/youtube/callback"
    )


def recommend(favorite_song_ids, activity, mood, favorite_mode, limit=3, profile=None,
              label_ids=None, current_tracks=None, pinned_song_ids=(), seen_ids=(), user=None):
    rec = engine()
    songs = catalog()[0]
    user = user or rec.new_user()
    user.seen.update(seen_ids)
    favorites = list(dict.fromkeys(favorite_song_ids))
    if (current_tracks is None and set(favorites) - songs.keys()) or favorite_mode not in {"mix", "exclude"}:
        raise RecommendationError("선택한 곡이나 선호곡 반영 방식을 확인해 주세요.")
    required = favorites if favorite_mode == "mix" else []
    if len(required) > limit:
        raise RecommendationError(f"포함할 선호곡은 최대 {limit}곡이에요.")
    if user.excluded.intersection(required):
        raise RecommendationError("비선호로 평가한 곡이 포함되어 있어요. 곡 선택이나 이전 평가를 수정해 주세요.")
    tags, groups, unmatched = resolve_conditions(activity, mood, label_ids)
    current = current_tracks or []
    current_ids = {int(t["song_id"]) for t in current}
    pinned = set(pinned_song_ids)
    if pinned - current_ids:
        raise RecommendationError("현재 추천 목록에 있는 곡만 고정할 수 있어요.")
    fixed = set(required) | pinned
    if fixed & user.excluded:
        raise RecommendationError("비선호로 평가한 곡의 고정을 해제해 주세요.")
    needed = limit - len(fixed)
    if current and not needed:
        raise RecommendationError("모든 곡이 고정되었거나 포함할 선호곡이에요.")
    blocked = current_ids | fixed
    if current:
        blocked.update(seen_ids)
    if favorite_mode == "exclude":
        blocked.update(favorites)
    signals = profile_signals(profile) if profile else {}
    if profile:
        user.seen.update(profile["song_ids"])
    preferred = set()
    if needed and prefer_registered_exploration():
        preferred = {
            sid for sid, title, artists in load_video_registry()
            if sid in songs and songs[sid]["title"] == title and tuple(songs[sid]["artist"]) == artists
        }
    ranked = rec.recommend(user, tags, n=needed, remember=False, genre_groups=groups,
                           blocked=blocked, signals=signals, fixed_ids=fixed, reroll=bool(current),
                           preferred_exploration_ids=preferred) if needed else []
    if len(ranked) < needed:
        raise RecommendationError("조건에 맞는 곡이 부족해요. 곡 선택이나 추천 조건을 바꿔 주세요.")
    generated = []
    for row in ranked:
        sid = row["song_id"]
        reasons = []
        if sid in signals:
            reasons.extend(signals[sid][1])
        reasons.extend(f"{tag} 적합도 {value}점" for tag in tags
                       if (value := songs[sid]["activity_scores"].get(tag, songs[sid]["mood_scores"].get(tag))) is not None)
        if groups:
            matched_genres = [g for g in row["genre"] if any(len(TAG_IDX) + rec.genre_list.index(g) in grp for grp in groups)]
            if matched_genres:
                reasons.append("장르 일치 · " + ", ".join(matched_genres))
        if row["source"] == "explore":
            reasons.append("다양한 곡을 들어볼 수 있도록 탐색 추천")
            if sid in preferred:
                reasons.append("YouTube 영상이 등록된 곡 우선")
        elif row["source"] == "registered_alternative":
            reasons.append("같은 조건에서 YouTube 영상이 등록된 곡으로 보충")
        elif row["source"] == "genre_balance":
            reasons.append("두 장르를 고르게 담기 위해 YouTube 영상이 등록된 곡으로 보충")
        generated.append({"song_id": sid, "title": row["title"], "artists": row["artist"],
                          "score": round(row["score"], 4), "recommendation_reason": reasons or ["플레이리스트 인기도와 취향을 반영"]})
    if current:
        pool = iter(generated)
        tracks = [t if t["song_id"] in fixed else next(pool) for t in current]
    else:
        tracks = [{"song_id": sid, "title": songs[sid]["title"], "artists": songs[sid]["artist"],
                   "score": 1.0, "recommendation_reason": ["사용자가 선택한 선호곡을 포함"]} for sid in required] + generated
    return {"recommendation_id": f"rec_{uuid.uuid4().hex[:12]}", "tracks": tracks, "unmatched_labels": unmatched}
