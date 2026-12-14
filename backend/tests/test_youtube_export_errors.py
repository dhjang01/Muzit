import json
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from google.auth.exceptions import RefreshError
from googleapiclient.errors import HttpError
from httplib2 import Response

from routers import exports


def google_error(status, reason):
    data = {"error": {"message": "private payload", "errors": [{"reason": reason}]}}
    return HttpError(Response({"status": str(status)}), json.dumps(data).encode())


class ExportTests(unittest.TestCase):
    def test_failure_messages(self):
        for error, code, message in [
            (google_error(401, "youtubeSignupRequired"), 409, "채널"),
            (google_error(401, "authError"), 401, "로그인"),
            (RefreshError("private payload"), 401, "로그인"),
            (google_error(403, "quotaExceeded"), 429, "할당량"),
            (google_error(403, "forbidden"), 403, "권한"),
            (google_error(403, "rateLimitExceeded"), 429, "잠시"),
            (OSError("private payload"), 502, "응답"),
        ]:
            with self.subTest(code=code, message=message):
                result = exports.youtube_failure(error)
                self.assertEqual(result.status_code, code)
                self.assertIn(message, result.detail)
                self.assertNotIn("private payload", result.detail)

    def preview(self, channels):
        db = MagicMock()
        db.get.side_effect = [SimpleNamespace(session_id="owner"),
                              SimpleNamespace(recommended_tracks=[]), SimpleNamespace(access_token="dummy")]
        client = MagicMock()
        client.channels.return_value.list.return_value.execute.return_value = {"items": channels}
        request = exports.ExportPreviewRequest(recommendation_id="one")
        with patch.object(exports, "get_youtube_client", return_value=client), \
                patch.object(exports.yt_exports, "preview", return_value={"preview_id": "p"}) as preview:
            if len(channels) != 1:
                with self.assertRaises(HTTPException) as raised:
                    exports.create_export_preview(request, db, "owner")
                self.assertEqual(raised.exception.status_code, 409)
                preview.assert_not_called()
            else:
                output = exports.create_export_preview(request, db, "owner")
                self.assertEqual(output, {"preview_id": "p", "channel_title": "My channel"})
                self.assertTrue(client.channels.return_value.list.call_args.kwargs["mine"])

    def test_no_channel_stops_before_search(self):
        self.preview([])

    def test_ambiguous_channel_stops_before_search(self):
        self.preview([{}, {}])

    def test_shows_destination(self):
        self.preview([{"id": "demo", "snippet": {"title": "My channel"}}])

    def test_write_rejection_is_not_retried(self):
        db = MagicMock()
        req = exports.ExportSaveRequest(recommendation_id="one", preview_id="p")
        with patch.object(exports, "get_youtube_client"), \
                patch.object(exports.yt_exports, "save", side_effect=google_error(401, "authError")) as save:
            with self.assertRaises(HTTPException) as raised:
                exports.save_export_playlist(req, db, "owner")
            self.assertEqual(raised.exception.status_code, 401)
            save.assert_called_once()
            db.commit.assert_not_called()
