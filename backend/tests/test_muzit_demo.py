"""Offline demo regression. Run with unittest from backend, without cloud credentials."""
import os
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import numpy as np
from cryptography.fernet import Fernet
from googleapiclient.errors import HttpError
from httplib2 import Response
from sqlalchemy import create_engine
from sqlalchemy.dialects.mysql import LONGTEXT
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker

import models
from routers import exports, preferences, recommendations as rec, report
from services import label_pipeline, recommender
from services.playlist_labels import analyze_brief
from services.youtube_integration import load_video_registry
from services.youtube_server import YouTubeExports
from token_crypto import token_cipher


@compiles(LONGTEXT, "sqlite")
def sqlite_text(_type, _compiler, **kw):
    return "TEXT"


class OfflineDemo(unittest.TestCase):
    session = "local-demo-session"

    def setUp(self):
        # Refuse real network traffic even if a new external call is introduced.
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("network forbidden")))
        self.enterContext(patch("services.youtube_integration._registry_day", return_value=date(2026, 12, 15)))
        self.enterContext(patch.dict(os.environ, {
            "TEAM5_TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "OPENAI_API_KEY": "offline",
            "MUZIT_REGISTERED_ONLY": "0",
            "MUZIT_PREFER_REGISTERED_EXPLORATION": "0",
            "YOUTUBE_API_KEY": "offline",
            "MUZIT_VIDEO_REGISTRY": str(Path(__file__).resolve().parents[1] / "services/youtube_registry.json"),
        }))
        token_cipher.cache_clear()
        self.addCleanup(token_cipher.cache_clear)

    def labels(self, text, intents, background=None):
        # Only the external extraction response is substituted. Apply Muzit's own rules.
        items = [dict(role="intent", keyword=k, evidence=k) for k in intents]
        if background:
            items.insert(0, dict(role="unsupported", keyword="힙합", evidence=background))
        with patch.object(label_pipeline, "request_items", return_value=items) as extract:
            response = analyze_brief(text)
        self.assertEqual(extract.call_args.args[3], text)
        self.assertFalse(response["unsupported_conditions"])
        return response["applicable_label_ids"]

    def test_background_preference(self):
        self.assertCountEqual(self.labels("운동하면서 듣는 힙합 추천 좀 ㄱㄱ", ["운동", "힙합"]),
                              ["exercise", "hiphop"])
        self.assertCountEqual(self.labels("친구는 힙합 좋아하는데 나는 잔잔한 재즈가 좋아",
                                          ["잔잔한", "재즈"], "힙합 좋아하는데"), ["calm", "jazz"])

    def test_public_demo_rollout(self):
        for mode, host, enabled in (
            ("public-demo", "muzit.duckdns.org", True),
            ("public-demo", "localhost", False),
            ("0", "muzit.duckdns.org", False),
            ("1", "localhost", True),
        ):
            with patch.dict(os.environ, MUZIT_PREFER_REGISTERED_EXPLORATION=mode,
                            YOUTUBE_REDIRECT_URI=f"https://{host}/auth/youtube/callback"):
                self.assertEqual(recommender.prefer_registered_exploration(), enabled)

    def test_private_playlist_round_trip(self):
        for preference in ("0", "1"):
            for pin_count in (2, 3):
                with self.subTest(pin_count=pin_count, preference=preference), \
                        patch.dict(os.environ, MUZIT_PREFER_REGISTERED_EXPLORATION=preference):
                    self.round_trip(pin_count)

    def test_preference_preserves_top_tracks_and_falls_back(self):
        def initial(prefer, seed):
            with patch.dict(os.environ, MUZIT_PREFER_REGISTERED_EXPLORATION=prefer), \
                    patch.object(rec.engine(), "rng", np.random.default_rng(seed)):
                return recommender.recommend(
                    [], None, None, "mix", limit=10, label_ids=["commute", "hiphop"],
                    profile=dict(song_ids=[], artists=["이소라", "실리카겔"], playlists=[]),
                )["tracks"]

        def top(tracks):
            return [(i, t) for i, t in enumerate(tracks)
                    if "다양한 곡을 들어볼 수 있도록 탐색 추천" not in t["recommendation_reason"]]

        with patch.object(recommender, "load_video_registry", side_effect=AssertionError("opt-in only")):
            baseline = initial("0", 17)
        preferred = initial("1", 17)
        self.assertEqual(len(top(preferred)), 8)
        self.assertEqual(top(preferred), top(baseline))
        registered = [t for t in preferred if "YouTube 영상이 등록된 곡 우선" in t["recommendation_reason"]]
        self.assertEqual(len(registered), 2)
        with patch.object(recommender, "load_video_registry", return_value={}):
            self.assertEqual(initial("1", 17), baseline)
        track = registered[0]
        key = (track["song_id"], track["title"], tuple(track["artists"]))
        with patch.object(recommender, "load_video_registry", return_value={key: "abcdefghijk"}):
            mixed = initial("1", 17)
        self.assertEqual(len({t["song_id"] for t in mixed}), 10)
        self.assertIn(track, mixed)
        self.assertEqual(top(mixed), top(baseline))

    def test_registered_alternative_keeps_conditions_and_uses_its_own_score(self):
        songs = [
            dict(song_id=i, title=str(i), artist=[str(i)], genre=[genre],
                 activity_scores={"운동": value}, playlist_count=1)
            for i, genre, value in [(1, "힙합", 100), (2, "팝", 100), (3, "힙합", None),
                                    (4, "힙합", 85), (5, "힙합", 80), (6, "힙합", 75)]
        ]
        engine = recommender.Recommender(songs)
        group = [len(recommender.TAG_IDX) + engine.genre_list.index("힙합")]
        user = engine.new_user()
        user.excluded.add(4)

        def pick(available, reroll, blocked=()):
            return engine.recommend(user, ["운동"], n=1, remember=False, genre_groups=[group],
                                    blocked=blocked, reroll=reroll, preferred_exploration_ids=available)[0]

        for reroll in (True, False):
            original = pick(set(), reroll)
            self.assertEqual(original["song_id"], 1)
            self.assertEqual(pick({2, 3, 4}, reroll), original)
            alternative = pick({2, 3, 4, 5, 6}, reroll)
            self.assertEqual(alternative["song_id"], 5)
            self.assertEqual(alternative["score"], pick(set(), reroll, {1})["score"])
            self.assertLess(alternative["score"], original["score"])
            self.assertEqual(alternative["source"], "registered_alternative")
            self.assertEqual(pick({5, 6}, reroll, {5})["song_id"], 6)

    def test_unregistered_required_song_and_pin_survive_demo_reroll(self):
        args = dict(favorite_song_ids=[565118], activity=None, mood="calm",
                    favorite_mode="mix", limit=10, label_ids=["jazz"])
        registry = load_video_registry()
        with patch.dict(os.environ, MUZIT_PREFER_REGISTERED_EXPLORATION="1"), \
                patch.object(rec.engine(), "rng", np.random.default_rng(15)), \
                patch.object(recommender, "load_video_registry", return_value={}) as lookup:
            initial = recommender.recommend(**args)["tracks"]
            before = [t["song_id"] for t in initial]
            self.assertEqual(before[0], 565118)
            lookup.return_value = {k: v for k, v in registry.items() if k[0] not in before}
            result = recommender.recommend(**args, current_tracks=initial, pinned_song_ids=before[1:2],
                                           seen_ids=before)["tracks"]
            self.assertEqual(result[:2], initial[:2])
            self.assertEqual(len({t["song_id"] for t in result}), 10)
            self.assertTrue(all(t["song_id"] not in before for t in result[2:]))
            self.assertTrue(all((t["song_id"], t["title"], tuple(t["artists"])) in registry
                                for t in result[2:]))

    def test_pair_balance_keeps_registered_intersection_and_respects_exclusions(self):
        songs = [
            dict(song_id=i, title=str(i), artist=[str(i)], playlist_count=100-i,
                 genre=["A", "B"] if i < 2 else ["A"] if i < 15 else ["B"])
            for i in range(25)
        ]
        engine = recommender.Recommender(songs, seed=11)
        groups = [[len(recommender.TAG_IDX) + i] for i in range(2)]
        user = engine.new_user()
        user.excluded.add(15)

        def pick(n, registered):
            return engine.recommend(user, [], n=n, remember=False, genre_groups=groups,
                                    blocked={16}, reroll=True, preferred_exploration_ids=registered)

        self.assertEqual([t["song_id"] for t in pick(10, set())], list(range(10)))
        for n, target in [(3, 1), (5, 2), (10, 3), (15, 3)]:
            tracks = pick(n, set(range(1, 25)))
            ids = {t["song_id"] for t in tracks}
            self.assertEqual(len(ids), n)
            self.assertIn(1, ids)
            self.assertFalse(ids & {0, 15, 16})
            for genre in ("A", "B"):
                self.assertGreaterEqual(sum(genre in t["genre"] for t in tracks), target)

    def test_pair_demo_preserves_required_song_and_pin(self):
        args = dict(favorite_song_ids=[565118], activity=None, mood=None,
                    favorite_mode="mix", limit=10, label_ids=["ballad", "jazz"])
        engine = rec.engine()
        groups = recommender.resolve_conditions(None, None, args["label_ids"])[1]
        with patch.dict(os.environ, MUZIT_PREFER_REGISTERED_EXPLORATION="1"), \
                patch.object(engine, "rng", np.random.default_rng(15)):
            tracks = recommender.recommend(**args)["tracks"]
            seen = set()
            for turn in range(4):
                ids = [t["song_id"] for t in tracks]
                self.assertEqual(len(set(ids)), 10)
                self.assertEqual(ids[0], 565118)
                for group in groups:
                    self.assertGreaterEqual(sum(engine.vec[engine.id2idx[s], group].any() for s in ids), 3)
                if turn == 3:
                    break
                seen.update(ids)
                new = recommender.recommend(**args, current_tracks=tracks, pinned_song_ids=[ids[4]],
                                            seen_ids=seen)["tracks"]
                self.assertEqual(new[4], tracks[4])
                self.assertEqual({t["song_id"] for t in new} & seen, {ids[0], ids[4]})
                tracks = new

    def round_trip(self, pin_count):
        database = create_engine("sqlite://")
        self.addCleanup(database.dispose)
        with database.begin() as conn:
            conn.connection.create_collation("ascii_bin", lambda a,b: (a>b)-(a<b))
            models.Base.metadata.create_all(conn)
        sessions = sessionmaker(bind=database)
        db = self.enterContext(sessions())
        self.enterContext(patch.object(exports, "yt_exports", YouTubeExports(sessions)))
        yt = MagicMock()
        self.enterContext(patch.object(exports, "get_youtube_client", return_value=yt))
        build = self.enterContext(patch.object(exports, "build"))
        search = build.return_value.__enter__.return_value.search.return_value.list
        search.return_value.execute.side_effect = HttpError(
            Response({"status": "403"}),
            b'{"error":{"message":"quota exceeded","errors":[{"reason":"quotaExceeded"}]}}',
        )
        self.enterContext(patch.object(rec.engine(), "rng", np.random.default_rng(15 + pin_count)))
        yt.channels().list.return_value.execute.return_value = {"items":[{"snippet":{"title":"Offline demo"}}]}
        yt.playlists().insert.return_value.execute.return_value = {"id":"mock-list","status":{"privacyStatus":"private"}}
        sent = []

        def append_video(**kw):
            sent.append(kw["body"]["snippet"]["resourceId"]["videoId"])
            return MagicMock()

        yt.playlistItems().insert.side_effect = append_video
        yt.playlistItems().list.return_value.execute.side_effect = lambda: {
            "items":[{"snippet":{"position":i,"resourceId":{"videoId":v}}} for i,v in enumerate(sent)]}
        creds = SimpleNamespace(token="local", refresh_token="test", client_secret="mock",
                                token_uri="https://example.invalid", client_id="mock", scopes=[])
        state = {"session_id":self.session, "expires_at":float("inf")}
        with patch.dict(exports.pending_auth_states, {"offline":state}), \
                patch.object(exports, "finish_youtube_auth", return_value=creds):
            exports.youtube_callback("offline", "fake", db)
        self.assertTrue(exports.youtube_status(db, self.session)["connected"])
        preferences.save_survey(preferences.Survey(song_ids=[], artists=["이소라","실리카겔"]), db, self.session)
        labels = self.labels("퇴근길 지하철에서 들을 힙합", ["퇴근길", "힙합"])
        self.assertCountEqual(labels, ["commute","hiphop"])
        req = rec.RecommendationRequest(favorite_song_ids=[], label_ids=labels, limit=10)
        first = rec.create_recommendation(req, db, self.session)
        self.assertEqual(len(first["tracks"]), 10)
        registered = load_video_registry()
        self.assertGreaterEqual(len(registered), 115)
        misses = 0
        for track in first["tracks"]:
            video = registered.get((track["song_id"], track["title"], tuple(track["artists"])))
            request = exports.TrackVideoRequest(song_id=track["song_id"])
            if video:
                self.assertTrue(exports.preview_track(request, self.session)["video_url"].endswith(video))
            else:
                # The result page catches preview failures and still allows pinning/reroll.
                misses += 1
                with self.assertRaises(exports.HTTPException) as error:
                    exports.preview_track(request, self.session)
                self.assertEqual(error.exception.status_code, 429)
        self.assertEqual(search.call_count, misses)
        if os.environ["MUZIT_PREFER_REGISTERED_EXPLORATION"] == "1":
            self.assertEqual(misses, 0)
        pins = [565118,540030,179466][:pin_count]
        ids = [t["song_id"] for t in first["tracks"]]
        self.assertTrue(set(pins).issubset(ids))
        second = rec.reroll(first["recommendation_id"], rec.RerollRequest(pinned_song_ids=pins), db, self.session)
        final = [t["song_id"] for t in second["tracks"]]
        self.assertEqual(len(set(final)),10)
        self.assertEqual(set(ids)&set(final),set(pins))
        self.assertTrue(all(final.index(s)==ids.index(s) for s in pins))
        expected = [registered[t["song_id"],t["title"],tuple(t["artists"])] for t in second["tracks"]]
        for k,v in zip(final,expected):
            preview = exports.preview_track(exports.TrackVideoRequest(song_id=k), self.session)
            self.assertTrue(preview["video_url"].endswith("v="+v))
        rid = second["recommendation_id"]
        preview = exports.create_export_preview(exports.ExportPreviewRequest(
            recommendation_id=rid, selected_song_ids=final), db, self.session)
        self.assertEqual(len(preview["savable_tracks"]),10)
        self.assertFalse(preview["excluded_tracks"])
        save = exports.ExportSaveRequest(recommendation_id=rid, preview_id=preview["preview_id"],
                                         playlist_title="퇴근길 힙합")
        result = exports.save_export_playlist(save, db, self.session)
        self.assertTrue(result["order_verified"])
        self.assertEqual(sent,expected)
        self.assertEqual(result["saved_song_ids"],final)
        self.assertEqual(yt.playlists().insert.call_args.kwargs["body"]["status"]["privacyStatus"],"private")
        exports.save_export_playlist(save, db, self.session)
        yt.playlists().insert.assert_called_once()
        self.assertEqual(yt.playlistItems().insert.call_count,10)
        yt.search.assert_not_called()
        yt.videos.assert_not_called()
        self.assertEqual(search.call_count, misses)
        before = report.get_taste_report(session_id=self.session,db=db)
        rec.save_feedback(result["review_id"],rec.Feedback(rating=4, dislikes=[
            rec.Dislike(song_id=final[-1],reason="song",rating=1)]), db, self.session)
        saved = exports.saved_playlists(db,self.session)[0]
        self.assertEqual(saved["rating"],4)
        self.assertEqual(saved["dislikes"][0]["song_id"],final[-1])
        self.assertIn(final[-1],rec.feedback_state(db,self.session).excluded)
        after = report.get_taste_report(session_id=self.session,db=db)
        self.assertEqual(after["total_saved_playlists"],1)
        self.assertEqual(after["total_saved_songs"],10)
        self.assertEqual(after["total_recommendations"],2)
        self.assertEqual(before,after)
