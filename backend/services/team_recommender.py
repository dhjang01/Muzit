"""
recommender.py - 선호 태그 기반 플레이리스트 추천 + 피드백 반영

설계 요약
---------
1) 초기 점수
     tag_score = (점수 있는 선택 태그의 평균) * (0.5 + 0.5 * 커버리지)
     base      = 0.8 * tag_score + 0.2 * 인기도(log 정규화)
2) 피드백 (두 종류)
     - 맥락 불일치("이 플레이리스트에는 안 어울려요")
         → adj[곡][선택된 태그]에만 감점 저장. 다른 태그 조합에는 영향 없음.
     - 곡 자체 비선호("이 곡이 싫어요")
         → 곡 영구 제외 + 같은 아티스트 -0.1 + 취향 벡터 u 갱신(-1 신호)
     - 비선호로 고르지 않은 곡: 플레이리스트 전체 평점으로 약한 가산점(최대 0.25)
3) 최종 점수
     score = base + λ * pref,  pref = (u · song_vec) / |song_vec|₁   (u의 가중 평균, -1~1)
4) 플레이리스트 구성
     MMR(다양성) + 아티스트당 최대 2곡 + 일부(15%)는 상위 50~200위에서 무작위 탐색

사용 예
-------
    rec = Recommender("sample.json", seed=0)
    user = rec.new_user()
    playlist = rec.recommend(user, ["휴식", "차분한"], n=20)
    rec.submit_feedback(
        user,
        playlist_song_ids=[s["song_id"] for s in playlist],
        selected_tags=["휴식", "차분한"],
        overall_rating=4,
        dislikes=[
            {"song_id": 123, "reason": "context", "rating": 1},   # 지금 분위기엔 안 맞음
            {"song_id": 456, "reason": "song"},                   # 곡 자체가 싫음
        ],
    )
    playlist2 = rec.recommend(user, ["휴식", "차분한"], n=20)    # 피드백이 반영된 추천
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import numpy as np

# --------------------------------------------------------------------------
# 상수
# --------------------------------------------------------------------------
ACTIVITY_LABELS = {"focus": "집중", "exercise": "운동", "rest": "휴식", "commute": "이동"}
MOOD_LABELS = {"sad": "슬픈", "energetic": "신나는", "calm": "차분한"}
TAGS = [*ACTIVITY_LABELS.values(), *MOOD_LABELS.values()]
TAG_IDX = {t: i for i, t in enumerate(TAGS)}

REASON_CONTEXT = "context"  # 맥락 불일치
REASON_SONG = "song"        # 곡 자체 비선호


# --------------------------------------------------------------------------
# 하이퍼파라미터 (튜닝용)
# --------------------------------------------------------------------------
@dataclass
class Params:
    # 1) 초기 점수
    w_tag: float = 0.8              # 태그 점수 비중
    w_pop: float = 0.2              # 인기도 비중 (0.1~0.2 권장)
    coverage_floor: float = 0.5     # (0.5 + 0.5×커버리지)의 0.5. 낮출수록 커버리지 페널티 강해짐

    # 2) 취향 벡터 u / λ
    lam_start: float = 0.2          # 피드백이 없을 때 취향 반영 비율
    lam_end: float = 0.5            # 피드백이 충분히 쌓였을 때
    lam_ramp: int = 10              # 피드백 몇 번에 lam_end에 도달할지
    lr: float = 0.1                 # 학습률
    u_clip: float = 1.0             # u 각 성분의 상한/하한
    implicit_bonus: float = 0.25    # 비선호로 안 고른 곡의 가산점 최대치 (0.2~0.3)
    dislike_weight: float = 1.5     # 곡 자체 비선호는 긍정보다 강하게 반영
    context_u_scale: float = 0.0    # 맥락 불일치가 u에 미치는 영향(0이면 u 변경 없음)

    # 3) 맥락 불일치 보정 adj
    adj_eta: float = 10.0           # 평점 1점일 때 -10점 (평점 2점은 -5점)
    adj_clip: float = 30.0          # adj 상한/하한 (±30점)
    adj_decay: float = 0.95         # 피드백 1회마다 adj가 0쪽으로 5% 감쇠

    # 4) 아티스트 감점
    artist_penalty: float = 0.1     # 곡 자체 비선호 시 같은 아티스트에 -0.1
    artist_penalty_cap: float = 0.3

    # 5) 플레이리스트 구성
    mmr_diversity: float = 0.3      # 0이면 점수만, 1이면 다양성만
    pool_factor: int = 5            # MMR 후보 풀 = n × 5 (최소 pool_min)
    pool_min: int = 100
    explore_ratio: float = 0.15     # 무작위 탐색 비율
    explore_rank_range: tuple = (50, 200)
    max_per_artist: int = 2
    exclude_seen: bool = True       # 이미 추천한 곡은 다음 추천에서 제외


# --------------------------------------------------------------------------
# 사용자 상태 (세션/DB에 저장할 수 있도록 dict 변환 지원)
# --------------------------------------------------------------------------
@dataclass
class UserState:
    u: np.ndarray                                   # 태그와 장르별 취향 벡터
    adj: dict = field(default_factory=dict)         # 곡별 태그 점수 보정
    excluded: set = field(default_factory=set)      # 곡 자체 비선호로 영구 제외된 song_id
    artist_penalty: dict = field(default_factory=dict)  # {artist: 감점}
    seen: set = field(default_factory=set)          # 이미 추천한 song_id
    n_feedback: int = 0

    def to_dict(self) -> dict:
        return {
            "u": self.u.tolist(),
            "adj": {str(k): v.tolist() for k, v in self.adj.items()},
            "excluded": sorted(self.excluded),
            "artist_penalty": self.artist_penalty,
            "seen": sorted(self.seen),
            "n_feedback": self.n_feedback,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "UserState":
        return cls(
            u=np.array(d["u"], dtype=np.float32),
            adj={int(k): np.array(v, dtype=np.float32) for k, v in d["adj"].items()},
            excluded=set(d["excluded"]),
            artist_penalty=dict(d["artist_penalty"]),
            seen=set(d["seen"]),
            n_feedback=int(d["n_feedback"]),
        )


# --------------------------------------------------------------------------
# 추천기
# --------------------------------------------------------------------------
class Recommender:
    def __init__(self, songs: str | Path | list, params: Params | None = None, seed: int | None = None):
        if isinstance(songs, (str, Path)):
            with open(songs, encoding="utf-8") as f:
                songs = json.load(f)
        self.p = params or Params()
        self.rng = np.random.default_rng(seed)

        n = len(songs)
        self.n_songs = n
        self.ids = np.array([s["song_id"] for s in songs], dtype=np.int64)
        self.id2idx = {int(sid): i for i, sid in enumerate(self.ids)}
        self.titles = [s["title"] for s in songs]
        self.artists = [list(s.get("artist") or []) for s in songs]
        self.genres = [list(s.get("genre") or []) for s in songs]

        # 곡 × 태그 점수 행렬, null → NaN
        self.tags = np.full((n, len(TAGS)), np.nan, dtype=np.float32)
        for i, s in enumerate(songs):
            for src in (s.get("activity_scores") or {}, s.get("mood_scores") or {}):
                for t, v in src.items():
                    if v is not None and t in TAG_IDX:
                        self.tags[i, TAG_IDX[t]] = v

        # 장르 multi-hot
        self.genre_list = sorted({g for gs in self.genres for g in gs})
        g_idx = {g: i for i, g in enumerate(self.genre_list)}
        genre_mat = np.zeros((n, len(self.genre_list)), dtype=np.float32)
        for i, gs in enumerate(self.genres):
            for g in gs:
                genre_mat[i, g_idx[g]] = 1.0

        # 곡 벡터 = [태그 점수/100 (null→0), 장르 multi-hot]
        self.vec = np.concatenate([np.nan_to_num(self.tags, nan=0.0) / 100.0, genre_mat], axis=1)
        self.dim = self.vec.shape[1]
        self.vec_l1 = np.abs(self.vec).sum(axis=1) + 1e-9
        self.vec_unit = self.vec / (np.linalg.norm(self.vec, axis=1, keepdims=True) + 1e-9)

        # 인기도: log(1+playlist_count)를 0~1로 정규화
        pc = np.array([s.get("playlist_count") or 0 for s in songs], dtype=np.float64)
        self.pop = (np.log1p(pc) / max(np.log1p(pc.max()), 1e-9)).astype(np.float32)

        # 아티스트 → 곡 인덱스
        self.artist2idx: dict[str, list[int]] = {}
        for i, arts in enumerate(self.artists):
            for a in arts:
                self.artist2idx.setdefault(a, []).append(i)

    # ------------------------------------------------------------------
    def new_user(self) -> UserState:
        return UserState(u=np.zeros(self.dim, dtype=np.float32))

    def _lambda(self, user: UserState) -> float:
        p = self.p
        ratio = min(1.0, user.n_feedback / max(p.lam_ramp, 1))
        return p.lam_start + (p.lam_end - p.lam_start) * ratio

    # ------------------------------------------------------------------
    # 1) 점수 계산
    # ------------------------------------------------------------------
    def _score(self, user: UserState, cols: list[int], use_seen_filter: bool, genre_groups=(), blocked=()):
        """선택한 태그에 대한 후보와 점수를 계산. (cand 인덱스, score, 세부 점수들) 반환."""
        p = self.p
        sub = self.tags[:, cols]                       # (n × k)
        if genre_groups:
            genre_scores = [np.where(self.vec[:, group].any(axis=1), 100.0, np.nan)
                            for group in genre_groups]
            sub = np.column_stack((sub, *genre_scores))
        cand_mask = (~np.isnan(sub)).any(axis=1) if sub.shape[1] else np.ones(self.n_songs, dtype=bool)       # 하나라도 점수가 있는 곡만 후보

        # 제외 곡 / 이미 추천한 곡
        block = set(user.excluded).union(blocked)
        if use_seen_filter:
            block |= user.seen
        if block:
            blocked_idx = [self.id2idx[s] for s in block if s in self.id2idx]
            cand_mask[blocked_idx] = False

        cand = np.where(cand_mask)[0]
        if len(cand) == 0:
            return cand, np.array([]), {}

        sub_c = sub[cand].copy()
        valid = ~np.isnan(sub_c)

        # 맥락 불일치 보정(adj) 적용: 원래 점수가 있는 태그에만
        if cols and user.adj:
            adj_ids = np.array([self.id2idx[s] for s in user.adj if s in self.id2idx], dtype=np.int64)
            if len(adj_ids):
                adj_rows = np.array([user.adj[int(self.ids[i])][cols] for i in adj_ids], dtype=np.float32)
                pos = np.searchsorted(cand, adj_ids)
                pos_c = np.clip(pos, 0, len(cand) - 1)
                hit = cand[pos_c] == adj_ids
                sub_c[pos_c[hit], :len(cols)] += adj_rows[hit]
                sub_c = np.where(valid, np.clip(sub_c, 0, 100), np.nan)

        # 태그 점수: 평균 × (floor + (1-floor)×커버리지)
        cnt = valid.sum(axis=1)
        mean = np.nansum(sub_c, axis=1) / np.maximum(cnt, 1)
        coverage = cnt / max(sub.shape[1], 1)
        tag_score = (mean / 100.0) * (p.coverage_floor + (1 - p.coverage_floor) * coverage)

        # 인기도
        pop = self.pop[cand]
        base = p.w_tag * tag_score + p.w_pop * pop if sub.shape[1] else pop

        # 취향 점수: u·song_vec 를 |song_vec|₁로 나눈 가중 평균 (-u_clip ~ +u_clip)
        pref = (self.vec[cand] @ user.u) / self.vec_l1[cand]

        # 아티스트 감점
        pen = np.zeros(self.n_songs, dtype=np.float32)
        for a, v in user.artist_penalty.items():
            idxs = self.artist2idx.get(a)
            if idxs:
                pen[idxs] = np.maximum(pen[idxs], v)
        score = base + self._lambda(user) * pref - pen[cand]

        return cand, score, {"tag_score": tag_score, "pop": pop, "pref": pref}

    # ------------------------------------------------------------------
    # 2) 플레이리스트 구성 (MMR + 아티스트 제한 + 무작위 탐색)
    # ------------------------------------------------------------------
    def _artist_ok(self, idx: int, counts: dict) -> bool:
        return all(counts.get(a, 0) < self.p.max_per_artist for a in self.artists[idx])

    def _artist_add(self, idx: int, counts: dict) -> None:
        for a in self.artists[idx]:
            counts[a] = counts.get(a, 0) + 1

    def recommend(self, user: UserState, selected_tags: Iterable[str], n: int = 20,
                  remember: bool = True, *, genre_groups=(), blocked=(), signals=None,
                  fixed_ids=(), reroll=False, preferred_exploration_ids=()) -> list[dict]:
        p = self.p
        selected_tags = list(dict.fromkeys(selected_tags))
        bad = [t for t in selected_tags if t not in TAG_IDX]
        if bad:
            raise ValueError(f"알 수 없는 태그: {bad}  (가능: {TAGS})")
        cols = [TAG_IDX[t] for t in selected_tags]

        filter_seen = p.exclude_seen and not reroll
        cand, score, detail = self._score(user, cols, filter_seen, genre_groups, blocked)
        if len(cand) < n * 3 and filter_seen:     # 후보가 너무 적으면 '이미 본 곡' 제외를 해제
            cand, score, detail = self._score(user, cols, False, genre_groups, blocked)
        if len(cand) == 0:
            return []
        n = min(n, len(cand))

        if signals:
            boost = np.zeros(self.n_songs, dtype=np.float32)
            for sid, (affinity, _) in signals.items():
                if sid in self.id2idx:
                    boost[self.id2idx[sid]] = 0.35 * affinity
            score += boost[cand]
        order = np.argsort(-score)                    # cand 위치 기준 내림차순
        if reroll:
            chosen = self._reroll_positions(cand, order, n)
            source = dict.fromkeys(chosen, "reroll")
        else:
            chosen, source = self._initial_positions(cand, score, order, n, fixed_ids,
                                                      preferred_exploration_ids)
        if preferred_exploration_ids:
            self._prefer_available(cand, order, chosen, source, fixed_ids,
                                   preferred_exploration_ids, cols, genre_groups)
            if len(genre_groups) == 2:
                self._balance_genre_pair(cand, order, chosen, source, fixed_ids,
                                         preferred_exploration_ids, cols, genre_groups)

        result = []
        for pos in chosen:
            idx = int(cand[pos])
            result.append({
                "song_id": int(self.ids[idx]),
                "title": self.titles[idx],
                "artist": self.artists[idx],
                "genre": self.genres[idx],
                "score": float(score[pos]),
                "tag_score": float(detail["tag_score"][pos]),
                "popularity": float(detail["pop"][pos]),
                "pref": float(detail["pref"][pos]),
                "source": source[pos],
            })
        if remember:
            user.seen.update(r["song_id"] for r in result)
        return result

    def _prefer_available(self, cand, order, chosen, source, fixed_ids, available, cols, genre_groups):
        """Fill only unresolved positions with eligible songs from the same ranking."""
        missing = [i for i, p in enumerate(chosen) if int(self.ids[cand[p]]) not in available]
        if not missing:
            return
        # Fixed songs are assembled separately by the caller. Keep the original
        # positions when no equivalent registered candidate survives the filters.
        reserved = set(chosen)
        counts = {}
        for sid in fixed_ids:
            if sid in self.id2idx:
                self._artist_add(self.id2idx[sid], counts)
        for pos in chosen:
            self._artist_add(cand[pos], counts)
        for slot in missing:
            old = cand[chosen[slot]]
            for artist in self.artists[old]:
                counts[artist] -= 1
            required = [c for c in cols if not np.isnan(self.tags[old, c])]
            groups = [g for g in genre_groups if self.vec[old, g].any()]
            for candidate in order:
                pos = int(candidate)
                idx = cand[pos]
                if pos in reserved or int(self.ids[idx]) not in available or not self._artist_ok(idx, counts):
                    continue
                if any(np.isnan(self.tags[idx, c]) for c in required):
                    continue
                if any(not self.vec[idx, g].any() for g in groups):
                    continue
                chosen[slot] = pos
                reserved.add(pos)
                source[pos] = "registered_alternative"
                break
            self._artist_add(cand[chosen[slot]], counts)

    def _balance_genre_pair(self, cand, order, chosen, source, fixed_ids, available, cols, groups):
        """After exact substitutions, balance the two requested genres across the list."""
        target = min(3, (len(chosen) + len(fixed_ids)) // 2)
        membership = np.column_stack([self.vec[:, g].any(axis=1) for g in groups])
        counts = np.zeros(2, dtype=int)
        artists = {}
        taken = set(chosen)
        for sid in fixed_ids:
            if sid in self.id2idx:
                idx = self.id2idx[sid]
                counts += membership[idx]
                self._artist_add(idx, artists)
        for pos in chosen:
            counts += membership[cand[pos]]
            self._artist_add(cand[pos], artists)

        def replace(slot, genre):
            old = cand[chosen[slot]]
            required = [c for c in cols if not np.isnan(self.tags[old, c])]
            other = 1 - genre
            keep_other = membership[old, other] and counts[other] <= target
            for artist in self.artists[old]:
                artists[artist] -= 1
            for p in order:
                idx = cand[p]
                if p in taken or not membership[idx, genre] or int(self.ids[idx]) not in available:
                    continue
                if keep_other and not membership[idx, other]:
                    continue
                if not self._artist_ok(idx, artists) or any(np.isnan(self.tags[idx, c]) for c in required):
                    continue
                counts[:] -= membership[old]
                counts[:] += membership[idx]
                chosen[slot] = int(p)
                taken.add(int(p))
                source[int(p)] = "genre_balance"
                self._artist_add(idx, artists)
                return True
            self._artist_add(old, artists)
            return False

        # An unresolved intersection may use either genre, scarcest first.
        for slot, pos in enumerate(chosen):
            idx = cand[pos]
            if int(self.ids[idx]) not in available and membership[idx].all():
                for genre in sorted((0, 1), key=counts.__getitem__):
                    if replace(slot, genre):
                        break

        # Never displace pins, mandatory tracks or a match for both genres.
        if min(counts) >= target:
            return
        rank = np.empty_like(order)
        rank[order] = np.arange(len(order))
        for genre in (0, 1):
            for slot in sorted(range(len(chosen)), key=lambda s: rank[chosen[s]], reverse=True):
                if counts[genre] >= target:
                    break
                if not membership[cand[chosen[slot]], genre]:
                    replace(slot, genre)

    def _reroll_positions(self, cand, order, n):
        # Keep the highest scoring eligible replacements. Broaden the rank window
        # before relaxing the per-artist limit, as in the team's reroll algorithm.
        for cap in (2, 3, None):
            counts, chosen = {}, []
            start = 0
            for stop in sorted({min(k, len(order)) for k in (30, 100, 300, len(order))}):
                for pos in order[start:stop]:
                    idx = cand[pos]
                    if cap is not None and any(counts.get(a, 0) >= cap for a in self.artists[idx]):
                        continue
                    chosen.append(int(pos))
                    self._artist_add(idx, counts)
                    if len(chosen) == n:
                        return chosen
                start = stop
        return chosen

    def _initial_positions(self, cand, score, order, n, fixed_ids, preferred_exploration_ids=()):
        p = self.p
        n_explore = int(round(n * p.explore_ratio)) if len(cand) > n * 2 else 0
        n_exploit = n - n_explore

        # --- (a) MMR로 상위권에서 n_exploit곡 선택 ---
        pool_size = min(len(order), max(p.pool_min, p.pool_factor * n))
        pool = order[:pool_size]
        s = score[pool]
        s_norm = (s - s.min()) / (s.max() - s.min() + 1e-9)
        V = self.vec_unit[cand[pool]]
        max_sim = np.zeros(pool_size, dtype=np.float32)
        available = np.ones(pool_size, dtype=bool)
        counts: dict = {}
        for sid in fixed_ids:
            if sid in self.id2idx:
                fixed = self.id2idx[sid]
                self._artist_add(fixed, counts)
                max_sim = np.maximum(max_sim, V @ self.vec_unit[fixed])
        chosen: list[int] = []                        # cand 위치
        source: dict[int, str] = {}

        while len(chosen) < n_exploit and available.any():
            mmr = (1 - p.mmr_diversity) * s_norm - p.mmr_diversity * max_sim
            mmr[~available] = -np.inf
            j = int(np.argmax(mmr))
            available[j] = False
            idx = int(cand[pool[j]])
            if not self._artist_ok(idx, counts):
                continue
            chosen.append(int(pool[j]))
            source[int(pool[j])] = "top"
            self._artist_add(idx, counts)
            max_sim = np.maximum(max_sim, V @ V[j])

        # --- (b) 상위 50~200위에서 무작위 탐색 ---
        lo, hi = p.explore_rank_range
        chosen_set = set(chosen)
        if n_explore > 0:
            window = [int(x) for x in order[lo:hi] if int(x) not in chosen_set]
            self.rng.shuffle(window)
            if preferred_exploration_ids:
                # Stable partition preserves random order and keeps fallback candidates.
                window.sort(key=lambda pos: int(self.ids[cand[pos]]) not in preferred_exploration_ids)
            for pos in window:
                if len(chosen) >= n:
                    break
                idx = int(cand[pos])
                if self._artist_ok(idx, counts):
                    chosen.append(pos)
                    chosen_set.add(pos)
                    source[pos] = "explore"
                    self._artist_add(idx, counts)

        # --- (c) 부족분은 점수 순으로 채움(아티스트 제한 → 안 되면 완화) ---
        for relax in (False, True):
            for pos in order:
                if len(chosen) >= n:
                    break
                pos = int(pos)
                if pos in chosen_set:
                    continue
                idx = int(cand[pos])
                if relax or self._artist_ok(idx, counts):
                    chosen.append(pos)
                    chosen_set.add(pos)
                    source[pos] = "top"
                    self._artist_add(idx, counts)

        # 탐색곡은 목록 안에 무작위로 섞어 배치
        top_part = [c for c in chosen if source[c] == "top"]
        exp_part = [c for c in chosen if source[c] == "explore"]
        for c in exp_part:
            top_part.insert(int(self.rng.integers(0, len(top_part) + 1)), c)

        return top_part, source

    # ------------------------------------------------------------------
    # 3) 피드백 반영
    # ------------------------------------------------------------------
    def submit_feedback(self, user: UserState, playlist_song_ids: Iterable[int],
                        selected_tags: Iterable[str], overall_rating: int,
                        dislikes: Iterable[dict] | None = None) -> None:
        """
        playlist_song_ids : 사용자가 받은 플레이리스트의 song_id 목록
        selected_tags     : 그 플레이리스트를 만들 때 고른 태그
        overall_rating    : 플레이리스트 전체 평점 (1~5)
        dislikes          : [{"song_id": int, "reason": "context" | "song", "rating": 1~5(선택, 기본 1)}]
        """
        p = self.p
        if not 1 <= overall_rating <= 5:
            raise ValueError("overall_rating은 1~5여야 합니다.")
        cols = [TAG_IDX[t] for t in dict.fromkeys(selected_tags)]
        dislikes = list(dislikes or [])
        flagged = {int(d["song_id"]) for d in dislikes}

        user.n_feedback += 1
        for sid in user.adj:                          # 오래된 보정은 서서히 0으로
            user.adj[sid] *= p.adj_decay

        # (A) 비선호로 고른 곡
        for d in dislikes:
            sid = int(d["song_id"])
            idx = self.id2idx.get(sid)
            if idx is None:
                continue
            reason = d.get("reason", REASON_CONTEXT)
            rating = int(d.get("rating", 1))
            if reason == REASON_SONG:
                # 곡 자체 비선호: 영구 제외 + 아티스트 감점 + u 갱신(-1 신호)
                user.excluded.add(sid)
                user.u += p.lr * (-1.0 * p.dislike_weight) * self.vec[idx]
                for a in self.artists[idx]:
                    cur = user.artist_penalty.get(a, 0.0)
                    user.artist_penalty[a] = min(p.artist_penalty_cap, cur + p.artist_penalty)
            elif reason == REASON_CONTEXT:
                # 맥락 불일치: 이 플레이리스트의 태그에만 adj 감점
                row = user.adj.setdefault(sid, np.zeros(len(TAGS), dtype=np.float32))
                delta = -p.adj_eta * (3 - rating) / 2.0
                for c in cols:
                    if not np.isnan(self.tags[idx, c]):      # 원래 점수가 있는 태그만
                        row[c] = np.clip(row[c] + delta, -p.adj_clip, p.adj_clip)
                if p.context_u_scale:
                    user.u += p.lr * p.context_u_scale * (rating - 3) / 2.0 * self.vec[idx]
            else:
                raise ValueError(f"reason은 '{REASON_CONTEXT}' 또는 '{REASON_SONG}'이어야 합니다.")

        # (B) 비선호로 고르지 않은 곡: 전체 평점으로 약한 가산점 (평점 1→0, 5→implicit_bonus)
        bonus = p.implicit_bonus * (overall_rating - 1) / 4.0
        if bonus > 0:
            for sid in playlist_song_ids:
                sid = int(sid)
                if sid in flagged:
                    continue
                idx = self.id2idx.get(sid)
                if idx is not None:
                    user.u += p.lr * bonus * self.vec[idx]

        np.clip(user.u, -p.u_clip, p.u_clip, out=user.u)


# --------------------------------------------------------------------------
# 가상 사용자 시뮬레이션 (피드백이 실제로 효과가 있는지 확인용)
# --------------------------------------------------------------------------
def simulate(rec: Recommender, tags: list[str], rounds: int = 6, n: int = 20,
             love: tuple = ("발라드", "인디음악"), hate: tuple = ("록/메탈", "랩/힙합"),
             verbose: bool = True) -> list[float]:
    """
    가상 사용자: hate 장르가 하나라도 있는 곡은 '곡 자체 비선호'로 선택.
    라운드마다 비선호 비율이 줄어드는지 확인한다.
    """
    user = rec.new_user()
    ratios = []
    for r in range(1, rounds + 1):
        pl = rec.recommend(user, tags, n=n)
        bad = [s for s in pl if set(s["genre"]) & set(hate)]
        ratio = len(bad) / len(pl)
        ratios.append(ratio)
        good = sum(1 for s in pl if set(s["genre"]) & set(love))
        if verbose:
            print(f"[라운드 {r}] 비선호 {len(bad)}/{len(pl)} ({ratio:.0%}), 선호 장르 곡 {good}곡")
        overall = max(1, min(5, round(5 - 4 * ratio)))
        rec.submit_feedback(
            user, [s["song_id"] for s in pl], tags, overall,
            dislikes=[{"song_id": s["song_id"], "reason": REASON_SONG} for s in bad],
        )
    return ratios


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="태그 기반 플레이리스트 추천 데모")
    ap.add_argument("data", nargs="?", default="sample.json")
    ap.add_argument("--tags", nargs="+", default=["휴식", "차분한"])
    ap.add_argument("--n", type=int, default=20)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--simulate", action="store_true", help="가상 사용자 피드백 시뮬레이션 실행")
    args = ap.parse_args()

    rec = Recommender(args.data, seed=args.seed)
    if args.simulate:
        simulate(rec, args.tags, n=args.n)
    else:
        user = rec.new_user()
        for i, s in enumerate(rec.recommend(user, args.tags, n=args.n), 1):
            print(f"{i:2d}. {s['title']} - {', '.join(s['artist'])} "
                  f"[{'/'.join(s['genre'])}] score={s['score']:.3f} ({s['source']})")
