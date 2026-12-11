"""Regression tests for Muzit's three-stage label routing.

Run from backend: python -m unittest discover -s tests
The model responses are deterministic fixtures. No API key or model download is required.
"""
import os
import unittest
from unittest.mock import patch

from services import label_pipeline as pipeline
from services.playlist_labels import analyze_brief, label_catalog
from services.label_replacements import RULES, replacement_groups


class PlaylistLabelRoutingTests(unittest.TestCase):
    def test_generic_listening_words_are_neither_embedded_nor_reported(self):
        sentence = "똥 쌀 때 듣기 좋은 노래"
        items = [
            {"role": "intent", "keyword": "똥 쌀 때", "evidence": sentence},
            {"role": "intent", "keyword": "듣기 좋은", "evidence": "듣기 좋은"},
            {"role": "unsupported", "keyword": "노래", "evidence": "듣기 좋은 노래"},
        ]
        with patch.object(pipeline, "get_matcher") as embed, patch.object(
            pipeline, "classify_sentence", return_value={"똥 쌀 때": []}
        ) as judge:
            embed.return_value.match.return_value = ("rain", 0.30)
            response = self.analyze(sentence, items)
        embed.return_value.match.assert_called_once_with("똥 쌀 때")
        self.assertEqual(judge.call_args.kwargs["pending"], ["똥 쌀 때"])
        self.assertEqual(response["labels"], [])
        self.assertEqual(response["unsupported_conditions"], ["똥 쌀 때"])
        self.assertEqual([row["id"] for row in response["alternatives"]], ["calm", "energetic", "jazz"])
        self.assertEqual(response["applicable_label_ids"], [])

    def test_generic_request_alone_and_explicit_mood(self):
        with patch.object(pipeline, "get_matcher") as embed:
            for phrase in ["노래", "듣기 좋은", "듣고 싶은 음악 추천해줘", "들을 만한 곡"]:
                with self.subTest(phrase=phrase):
                    response = self.analyze(phrase, [
                        {"role": role, "keyword": phrase, "evidence": phrase}
                        for role in ("intent", "unsupported")])
                    self.assertEqual(response["labels"], [])
                    self.assertEqual(response["unsupported_conditions"], [])
            response = self.analyze("신나는 노래", [
                {"role": "intent", "keyword": "신나는 노래", "evidence": "신나는 노래"}])
        embed.assert_not_called()
        self.assertEqual(response["applicable_label_ids"], ["energetic"])

    def test_explicit_listening_mood_survives_incomplete_extraction(self):
        items = [{"role": "intent", "keyword": "이동", "evidence": "이동"}]
        response = self.analyze("이동 중에 들을 신나는 노래", items)
        self.assertEqual(set(response["applicable_label_ids"]), {"commute", "energetic"})

    def test_mood_in_excluded_request_is_not_recovered(self):
        title = "제목에 있는 이동 중에 들을 신나는 노래"
        response = self.analyze(title, [{"role": "title", "keyword": "신나는", "evidence": title}])
        self.assertEqual(response["applicable_label_ids"], [])
        self.assertEqual(response["unsupported_conditions"], [title])

    def test_negated_mood_is_not_recovered(self):
        response = self.analyze("이동 중에 들을 신나는 노래 말고", [
            {"role": "intent", "keyword": "이동", "evidence": "이동"}])
        self.assertEqual(response["applicable_label_ids"], ["commute"])

    def test_misclassified_mood_phrase_is_not_reported_as_unsupported(self):
        response = self.analyze("이동 중에 들을 신나는 노래", [
            {"role": "intent", "keyword": "이동", "evidence": "이동"},
            {"role": "unsupported", "keyword": "신나는 노래", "evidence": "신나는 노래"}])
        self.assertEqual(set(response["applicable_label_ids"]), {"commute", "energetic"})
        self.assertEqual(response["unsupported_conditions"], [])

    def analyze(self, sentence, items):
        with patch.dict(os.environ, {"OPENAI_API_KEY": "test-only"}), patch.object(
            pipeline, "request_items", return_value=items
        ) as extract, patch("services.playlist_labels.request_array", return_value=["calm", "energetic", "jazz"]) as choices:
            response = analyze_brief(sentence)
        if response["applicable_label_ids"] or response["replacements"]:
            choices.assert_not_called()
        else:
            choices.assert_called_once()
        extract.assert_called_once()
        self.assertEqual(extract.call_args.args[3], sentence)
        return response

    def test_all_unscored_labels_have_selectable_replacements(self):
        catalog = label_catalog()
        available = {row["id"] for row in catalog if row["applicable"]}
        self.assertEqual(set(RULES), {row["id"] for row in catalog if not row["applicable"]})
        for source, (_, targets) in RULES.items():
            with self.subTest(source=source):
                group, = replacement_groups({source}, catalog)
                self.assertEqual([row["id"] for row in group["options"]], list(targets))
                self.assertTrue(set(targets) <= available)

    def test_walking_retains_calm_and_only_asks_about_walk(self):
        response = self.analyze("산책할 때 들을 차분한 노래", [
            {"role": "intent", "keyword": "산책", "evidence": "산책할 때"},
            {"role": "intent", "keyword": "차분한", "evidence": "차분한 노래"}])
        self.assertEqual(response["applicable_label_ids"], ["calm"])
        group, = response["replacements"]
        self.assertEqual(group["id"], "walk")
        self.assertEqual([row["id"] for row in group["options"]], ["rest", "exercise", "commute"])
        self.assertEqual(response["alternatives"], [])

    def test_multiple_missing_labels_never_override_an_explicit_mood(self):
        groups = replacement_groups({"breakup", "piano", "energetic"}, label_catalog())
        self.assertEqual({group["id"] for group in groups}, {"breakup", "piano"})
        options = {g["id"]: [row["id"] for row in g["options"]] for g in groups}
        self.assertEqual(options["breakup"], [])
        self.assertEqual(options["piano"], ["classical", "jazz", "new_age"])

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
