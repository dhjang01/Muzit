import gzip
import json
from collections import Counter
from functools import lru_cache
from math import sqrt
from pathlib import Path

import numpy as np
from services.team_recommender import TAGS

@lru_cache(maxsize=1)
def load_songs():
    path = Path(__file__).with_name("songs.json")
    if path.is_file():
        with path.open(encoding="utf-8") as stream:
            return json.load(stream)
    with gzip.open(path.with_suffix(".json.gz"), "rt", encoding="utf-8") as stream:
        return json.load(stream)


@lru_cache(maxsize=1)
def legacy_songs():
    """Names of retired songs for previously saved selections."""
    with gzip.open(Path(__file__).with_name("legacy_song_metadata.json.gz"), "rt", encoding="utf-8") as stream:
        return {s["song_id"]: s for s in json.load(stream)}


@lru_cache(maxsize=1)
def catalog():
    # Counts are distinct Melon training playlists; each pair is counted once per list.
    path = Path(__file__).with_name("taste_catalog.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    songs = {s["song_id"]: s for s in [*data["extra_songs"], *load_songs()]}
    counts = {int(k): v for k, v in data["playlist_counts"].items()}
    pairs = {(a, b): n for a, b, n in data["pairs"]}
    return songs, counts, pairs


@lru_cache(maxsize=1)
def artist_index():
    result = {}
    for sid, song in catalog()[0].items():
        for artist in song["artist"]:
            result.setdefault(artist, []).append(sid)
    return result


@lru_cache(maxsize=1)
def content_index():
    songs = catalog()[0]
    ids = list(songs)
    rows = {sid: i for i, sid in enumerate(ids)}
    scores = np.empty((len(ids), len(TAGS)), dtype=np.float64)
    genres = []
    for i, song in enumerate(songs.values()):
        tags = {**(song.get("activity_scores") or {}), **(song.get("mood_scores") or {})}
        scores[i] = [tags.get(tag) or 0 for tag in TAGS]
        genres.append(tuple(sorted(set(song.get("genre") or []))))
    return ids, rows, scores, np.linalg.norm(scores, axis=1), genres


def content_signals(sources):
    ids, rows, scores, norms, genres = content_index()
    seeds = [rows[sid] for sid in sources if sid in rows]
    if not seeds:
        return
    # The sum points in the same direction as the mean in cosine similarity.
    total = scores[seeds].sum(axis=0)
    dots = scores @ total
    denominators = norms * np.linalg.norm(total)
    # A song must not provide evidence for itself.
    others = total - scores[seeds]
    dots[seeds] = np.einsum("ij,ij->i", scores[seeds], others)
    denominators[seeds] = norms[seeds] * np.linalg.norm(others, axis=1)
    sims = np.divide(dots, denominators, out=np.zeros_like(dots), where=denominators > 0)
    for row in np.flatnonzero(sims >= 0.60):
        yield ids[row], 0.55 * min(sims[row], 1.0), "초기 선호곡들과 분위기·상황 결이 비슷한 곡"

    counts = Counter(g for i in seeds for g in genres[i])
    seed_set = set(seeds)
    labels = {}
    for i, group in enumerate(genres):
        key = (group, i in seed_set)
        if key not in labels:
            matched = [g for g in group if counts[g] > int(key[1])]
            labels[key] = f"선호하는 {', '.join(matched)} 장르의 곡" if matched else None
        if labels[key]:
            yield ids[i], 0.40, labels[key]


def profile_signals(profile):
    songs, counts, pairs = catalog()
    index = artist_index()
    signals = {}

    def add(sid, weight, reason):
        remaining, best = signals.get(sid, (1.0, []))
        evidence = (weight, reason)
        if evidence not in best:
            best = sorted([*best, evidence], reverse=True)[:2]
        signals[sid] = (remaining * (1 - weight), best)

    sources = {sid: (1.0, "선호곡") for sid in profile["song_ids"]}
    for artist in profile["artists"]:
        for sid in index.get(artist, ()):
            add(sid, 0.95, "설문에서 고른 가수의 곡")
            sources.setdefault(sid, (0.65, "선호 가수의 곡"))
    imported = Counter()
    for playlist in profile["playlists"]:
        for sid in playlist:
            imported[sid] += 0.6 / len(playlist)
    for sid, weight in imported.items():
        sources.setdefault(sid, (min(weight, 0.8), "가져온 곡"))
    for source, (weight, origin) in sources.items():
        song = songs.get(source) or legacy_songs().get(source)
        if not song:
            continue
        related = {sid for a in song["artist"] for sid in index.get(a, ())} - {source}
        for sid in related:
            add(sid, 0.75 * weight, f"{origin} 〈{song['title']}〉와 같은 가수")
    for (a, b), count in pairs.items():
        for source, sid in ((a, b), (b, a)):
            if source in sources and sid in songs and counts.get(source, 0) > 0 and counts.get(sid, 0) > 0:
                weight, origin = sources[source]
                sim = count / sqrt(counts[a] * counts[b]) * count / (count + 3)
                add(sid, weight * sim / (sim + 0.08), f"{origin}과 멜론 플레이리스트 {count}개에 함께 등장")
    for sid, weight, reason in content_signals(sources):
        add(sid, weight, reason)
    return {sid: (1 - remaining, list(dict.fromkeys(reason for _, reason in best)))
            for sid, (remaining, best) in signals.items()}

