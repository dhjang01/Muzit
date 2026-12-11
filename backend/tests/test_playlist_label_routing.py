"""Regression tests for Muzit's three-stage label routing.

Run from backend: python -m unittest discover -s tests
The model responses are deterministic fixtures. No API key or model download is required.
"""
import os
import unittest
from unittest.mock import patch

from services import label_pipeline as pipeline
from services.playlist_labels import analyze_brief


class PlaylistLabelRoutingTests(unittest.TestCase):
    def analyze(self, sentence, items):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-only"}), patch.object(
            pipeline, "request_items", return_value=items
        ) as extract:
            response = analyze_brief(sentence)
        extract.assert_called_once()
        self.assertEqual(extract.call_args.args[3], sentence)
        return response

    def test_exact_and_unsupported_conditions_skip_both_models_after_extraction(self):
        with patch.object(pipeline, "get_matcher") as embed, patch.object(
            pipeline, "classify_sentence"
        ) as judge:
            response = self.analyze("제목에 밤이 들어가는 운동 음악", [
                {"role": "title", "evidence": "제목에 밤이 들어가는", "keyword": "밤"},
                {"role": "intent", "evidence": "운동 음악", "keyword": "운동"},
            ])
        embed.assert_not_called()
        judge.assert_not_called()
        self.assertEqual(response["applicable_label_ids"], [pipeline.LABEL_NAMES["운동"]])
        self.assertEqual(response["unsupported_conditions"], ["제목에 밤이 들어가는"])

    def test_judge_receives_only_keywords_below_the_embedding_threshold(self):
        accepted = pipeline.LABEL_NAMES["운동"]
        fallback = pipeline.LABEL_NAMES["휴식"]
        with patch.object(pipeline, "get_matcher") as embed, patch.object(
            pipeline, "classify_sentence", return_value={"숨 돌릴": [fallback]}
        ) as judge:
            embed.return_value.match.side_effect = [
                (accepted, pipeline.THRESHOLD), (accepted, pipeline.THRESHOLD - 0.01)
            ]
            response = self.analyze("뛸 때와 숨 돌릴 때 들을 곡", [
                {"role": "intent", "evidence": "뛸 때", "keyword": "뛸"},
                {"role": "intent", "evidence": "숨 돌릴 때", "keyword": "숨 돌릴"},
            ])
        judge.assert_called_once()
        self.assertEqual(judge.call_args.kwargs["pending"], ["숨 돌릴"])
        self.assertEqual(set(response["applicable_label_ids"]), {accepted, fallback})
