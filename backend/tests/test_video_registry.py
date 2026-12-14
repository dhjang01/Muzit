import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from services.youtube_integration import find_video, preview_youtube_tracks


class RegistryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "reviewed.json"
        env = patch.dict(os.environ, MUZIT_VIDEO_REGISTRY=str(self.path), MUZIT_REGISTERED_ONLY="1")
        env.start()
        self.addCleanup(env.stop)
        self.track = dict(song_id=42, title="Song", artists=["Artist"])
        self.entry = dict(self.track, video_id="a_b-c123456", verified_on=date.today().isoformat())
        self.write([self.entry])

    def write(self, rows):
        self.path.write_text(json.dumps(rows), encoding="utf-8")

    def test_registry_rolls_over_at_korean_midnight_on_utc_hosts(self):
        self.write([dict(self.entry, verified_on="2026-12-15")])
        with patch("services.youtube_integration.datetime") as clock:
            for minute, active in [(-1, False), (0, True), (30 * 1440 - 1, True), (30 * 1440, False)]:
                utc = datetime(2026, 12, 14, 15, tzinfo=timezone.utc) + timedelta(minutes=minute)
                clock.now.side_effect = lambda tz: utc.astimezone(tz)
                video, _ = find_video(None, self.track, {}, None)
                self.assertEqual(video, self.entry["video_id"] if active else None)

    def test_preview_preserves_order_and_skips_unregistered_tracks(self):
        other = dict(self.entry, song_id=45, title="Next", video_id="abcdefghijk")
        self.write([self.entry, other])
        result = preview_youtube_tracks(None, [other, dict(self.track, song_id=44), self.track], {})
        self.assertEqual([t["song_id"] for t in result["savable_tracks"]], [45, 42])
        self.assertEqual([t["song_id"] for t in result["excluded_tracks"]], [44])

    def test_client_cannot_override_checked_id(self):
        track = dict(self.track, video_id="other000000")
        self.assertEqual(find_video(None, track, {}, None), (self.entry["video_id"], None))
        for change in (dict(artists=["Other"]), dict(title="Song (Live)")):
            self.assertIsNone(find_video(None, dict(track, **change), {}, None)[0])

    def test_bad_registry_and_expiration_never_trigger_search_in_strict_mode(self):
        expired = (date.today() - timedelta(days=30)).isoformat()
        for rows in ([dict(self.entry, verified_on=expired)], [self.entry, self.entry],
                     [dict(self.entry, video_id="bad")], [dict(self.entry, song_id=43), self.entry]):
            self.write(rows)
            self.assertIsNone(find_video(None, self.track, {}, None)[0])

    def test_normal_mode_retains_youtube_search_on_miss(self):
        os.environ["MUZIT_REGISTERED_ONLY"] = "0"
        youtube = Mock()
        youtube.search.return_value.list.return_value.execute.return_value = {"items": []}
        find_video(youtube, self.track, {}, None)
        youtube.search.assert_not_called()
        os.environ["MUZIT_VIDEO_REGISTRY"] = ""
        find_video(youtube, self.track, {}, None)
        youtube.search.assert_called()

    def test_metadata_ids_are_checked_once_before_saving(self):
        entries = [
            dict(self.track, song_id=i, video_id=f"{i:011d}", matched_on=date.today().isoformat())
            for i in range(5)
        ]
        self.write([self.entry, *entries])
        public = {"privacyStatus": "public", "uploadStatus": "processed"}
        youtube = Mock()
        videos = youtube.videos.return_value.list
        videos.return_value.execute.return_value = {"items": [
            {"id": entries[0]["video_id"], "status": public},
            {"id": entries[1]["video_id"], "status": {**public, "privacyStatus": "private"}},
            {"id": entries[2]["video_id"], "status": public,
             "contentDetails": {"regionRestriction": {"blocked": ["KR"]}}},
            {"id": entries[3]["video_id"], "status": public,
             "contentDetails": {"regionRestriction": {"allowed": ["US"]}}},
        ]}
        result = preview_youtube_tracks(youtube, [self.track, *entries], {})
        videos.assert_called_once()
        self.assertEqual(videos.call_args.kwargs["id"], ",".join(t["video_id"] for t in entries))
        self.assertEqual([x["song_id"] for x in result["savable_tracks"]], [42, 0])
        self.assertEqual([x["song_id"] for x in result["excluded_tracks"]], [1, 2, 3, 4])
        youtube.search.assert_not_called()
        os.environ["MUZIT_REGISTERED_ONLY"] = "0"
        with patch("services.youtube_integration.search_items", return_value=[]) as search:
            preview_youtube_tracks(youtube, [self.track, entries[0], entries[4]], {})
            search.assert_called_once()

    def test_mixed_list_only_searches_for_missing_songs(self):
        os.environ["MUZIT_REGISTERED_ONLY"] = "0"
        missing = dict(self.track, song_id=99, title="Unregistered")
        with patch("services.youtube_integration.search_items", return_value=[]) as search:
            preview = preview_youtube_tracks(None, [missing, self.track], {})
        self.assertTrue(search.called)
        self.assertTrue(all("Unregistered" in call.args[1] for call in search.call_args_list))
        self.assertEqual([t["song_id"] for t in preview["savable_tracks"]], [42])
        self.assertEqual([t["song_id"] for t in preview["excluded_tracks"]], [99])
