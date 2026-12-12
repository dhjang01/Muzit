"""Regression tests for Muzit's three-stage label routing.

Run from backend: python -m unittest discover -s tests
The model responses are deterministic fixtures. No API key or model download is required.
"""
import asyncio
import json
import os
import unittest
from threading import Event
from unittest.mock import Mock, patch

from fastapi import HTTPException, Response
from services.label_runtime import LabelRuntime, skip_cache, stage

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


class CombinedJudgeTests(unittest.TestCase):
    def analyze(self, ids, alternatives):
        term = "똥 쌀 때"
        items = [{"role": "intent", "keyword": term, "evidence": term}]
        payload = {"matches": [{"keyword": term, "ids": ids}], "alternatives": alternatives}
        with patch.dict(os.environ, OPENAI_API_KEY="fixture", MUZIT_COMBINE_CHOICES="1"), \
                patch.object(pipeline, "request_items", return_value=items), \
                patch.object(pipeline, "get_matcher") as matcher, \
                patch("services.melon_classifier.requests.post") as post:
            matcher.return_value.match.return_value = ("walk", 0.1)
            post.return_value.json.return_value = {"choices": [
                {"finish_reason": "stop", "message": {"content": json.dumps(payload)}}]}
            result = analyze_brief(term + " 듣기 좋은 노래")
            post.assert_called_once()
            schema = post.call_args.kwargs["json"]["response_format"]["json_schema"]["schema"]
            self.assertEqual(schema["required"], ["matches", "alternatives"])
            self.assertNotIn("walk", schema["properties"]["alternatives"]["items"]["enum"])
            return result

    def test_alternatives_are_deduplicated_and_never_auto_selected(self):
        result = self.analyze([], ["calm", "calm", "pop", "jazz", "sad"])
        self.assertEqual([r["id"] for r in result["alternatives"]], ["calm", "pop", "jazz"])
        self.assertEqual(result["labels"], [])
        self.assertEqual(result["unsupported_conditions"], ["똥 쌀 때"])

    def test_confirmed_labels_take_priority(self):
        result = self.analyze(["calm"], ["pop"])
        self.assertEqual(result["applicable_label_ids"], ["calm"])
        self.assertEqual(result["alternatives"], [])

    def test_empty_choices_do_not_trigger_a_repeat_call(self):
        self.assertEqual(self.analyze([], [])["alternatives"], [])


class RuntimeTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.runtime = LabelRuntime(workers=1)
        self.addCleanup(self.runtime.pool.shutdown)

    async def run_request(self, fn, text="산책", session="one"):
        response = Response()
        result = await self.runtime.analyze(session, text, response, fn)
        return result, response.headers["X-Label-Cache"]

    async def test_exact_cache_is_session_scoped_bounded_and_expires(self):
        fn = Mock(return_value={"labels": []})
        self.runtime.capacity = 2
        self.assertEqual((await self.run_request(fn))[1], "miss")
        self.assertEqual((await self.run_request(fn))[1], "hit")
        await self.run_request(fn, session="two")
        await self.run_request(fn, text="산책 말고")
        self.assertEqual(fn.call_count, 3)
        self.assertEqual(len(self.runtime.cache), 2)
        self.runtime.ttl = 0
        self.assertEqual((await self.run_request(fn))[1], "miss")
        self.assertEqual((await self.run_request(fn))[1], "miss")

    async def test_identical_concurrent_calls_share_one_worker(self):
        fn = Mock(return_value="ok")
        first, second = await asyncio.gather(self.run_request(fn), self.run_request(fn))
        fn.assert_called_once()
        self.assertEqual((first, second), (("ok", "miss"), ("ok", "shared")))

    async def test_no_caching_partial_or_failed_results(self):
        def partial(text):
            skip_cache()
            return []
        await self.run_request(partial)
        with self.assertRaises(ValueError):
            await self.run_request(Mock(side_effect=ValueError))
        self.assertFalse(self.runtime.cache)

    async def test_timeout_ignores_late_result_and_stops_followup(self):
        self.runtime.budget = 0.05
        release = Event()
        followup = Mock()

        def slow(text):
            with stage("keywords"):
                release.wait(1)
            with stage("judge"):
                followup()
            return []

        try:
            with self.assertRaises(HTTPException) as caught:
                await self.run_request(slow)
            self.assertEqual(caught.exception.status_code, 504)
            self.assertIn("total;dur=", caught.exception.headers["Server-Timing"])
            self.assertIn(caught.exception.headers.get("X-Label-Stage"), ("queue", "keywords", None))
        finally:
            release.set()
        await asyncio.wait_for(asyncio.gather(
            *(job for _, job in self.runtime.jobs.values()), return_exceptions=True), 2)
        followup.assert_not_called()
        self.assertFalse(self.runtime.cache)
        self.runtime.budget = 2
        self.assertEqual(await self.run_request(lambda text: "retry"), ("retry", "miss"))

class WarmupTests(unittest.TestCase):
    def test_deployment_wait_is_bounded_and_optional(self):
        from services import playlist_labels as pl
        with patch.object(pl, "_warming_since", 100):
            with patch.object(pl, "monotonic", return_value=105):
                self.assertTrue(pl.warming_up())
            with patch.object(pl, "monotonic", return_value=161):
                self.assertFalse(pl.warming_up())
        with patch.dict(os.environ, OPENAI_API_KEY=""), patch.object(pl, "Thread") as thread:
            pl.warm_labels()
            thread.assert_not_called()
            self.assertFalse(pl.warming_up())
