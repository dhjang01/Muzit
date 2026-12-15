"""Regression tests for Muzit's three-stage label routing.

Run from backend: python -m unittest discover -s tests
The model responses are deterministic fixtures. No API key or model download is required.
"""
import ast
import asyncio
import json
import os
import re
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from fastapi import HTTPException, Response
from services.label_runtime import LabelRuntime, skip_cache, stage

from services import label_pipeline as pipeline
from services.playlist_labels import analyze_brief, label_catalog
from services.label_replacements import RULES, replacement_groups
from services.melon_classifier import LABELS
from services.recommender import LABEL_PROXY, TAG_NAMES, resolve_conditions

MAKE_SAMPLE = Path(__file__).resolve().parents[2] / "make_sample.py"


class PlaylistLabelRoutingTests(unittest.TestCase):
    def test_explicit_music_request_with_partial_or_misclassified_extraction(self):
        # Simulate omissions, merged keywords, and spurious title/filter
        # warnings without depending on a particular model response.
        cases = [
            ("퇴근길 지하철에서 들을 힙합", ["퇴근길"], [], "commute hiphop", []),
            ("운동하면서 듣는 힙합 추천 좀 ㄱㄱ", ["운동"], [], "exercise hiphop", []),
            ("친구는 힙합 좋아하는데 나는 잔잔한 재즈가 좋아", ["힙합", "재즈"], [], "calm jazz", []),
            ("공부할 때 집중하기 좋은 잔잔한 피아노 연주곡 추천해 줘", ["공부", "잔잔한"], [],
             "study focus calm piano instrumental", ["피아노", "연주곡"]),
            ("발라드는 빼고 신나는 댄스곡만 틀어줘", ["발라드", "신나는 댄스곡"], [],
             "energetic dance", ["발라드는 빼고"]),
            ("오늘은 팝이랑 록을 섞어서 듣고 싶어", ["록"], ["오늘은", "섞어서", "듣고 싶어"], "pop rock", []),
            ("기분이 축 처질 때 듣는 슬픈 발라드", ["기분이 축 처질 때"], ["슬픈 발라드"], "sad ballad", []),
            ("운동할때 듣기좋은 신나느 힙합 추천해줘", ["운동할때", "신나느"], ["힙합 추천해줘"],
             "exercise energetic hiphop", []),
            ("재즈를 제외하고 차분한 팝과 클래식", ["차분한"], ["재즈를 제외하고"],
             "calm pop classical", ["재즈를 제외하고"]),
        ]
        with patch.object(pipeline, "get_matcher") as embed:
            for text, intents, warnings, expected, unsupported in cases:
                with self.subTest(text=text):
                    items = [dict(role=role, keyword=term, evidence=term)
                             for role, terms in [("intent", intents), ("unsupported", warnings)]
                             for term in terms]
                    response = self.analyze(text, items)
                    self.assertEqual({r["id"] for r in response["labels"]}, set(expected.split()))
                    self.assertEqual(response["unsupported_conditions"], unsupported)
                    self.assertNotIn("uplift", [r["id"] for r in response["replacements"]])
        embed.assert_not_called()

    def test_title_role_on_a_plain_genre_does_not_hide_it(self):
        response = self.analyze("신나느 힙합 추천해줘", [
            dict(role="title", evidence="힙합 추천해줘", keyword="힙합")])
        self.assertEqual(set(response["applicable_label_ids"]), {"energetic", "hiphop"})
        self.assertEqual(response["unsupported_conditions"], [])

    def test_target_repair_respects_scope_and_explicit_uplift(self):
        for text in ("제목이 슬픈 발라드", "가사에 나오는 재즈", "친구가 좋아하는 록",
                     "어제 들었던 팝", "안 듣는 힙합", "슬픈 발라드는 빼고", "케이팝", "팝콘", "기록"):
            with self.subTest(text=text):
                self.assertFalse(pipeline.explicit_target(text)[0])
        response = self.analyze("기분전환이 필요할 때 듣는 신나는 팝", [
            dict(role="intent", evidence="기분전환이 필요할 때", keyword="기분전환")])
        self.assertEqual({r["id"] for r in response["labels"]}, {"uplift", "energetic", "pop"})

    def test_other_listeners_preference_is_not_a_warning(self):
        for intro, warning in [
            ("친구는 힙합 좋아하는데 나는", "힙합 좋아하는데"),
            ("친구가 힙합을 좋아하지만, 저는", "친구가 힙합을 좋아하지만"),
            ("동생은 힙합을 선호하는데 난", "힙합"),
        ]:
            with self.subTest(intro=intro):
                response = self.analyze(intro + " 잔잔한 재즈가 좋아", [
                    {"role": "unsupported", "keyword": "힙합", "evidence": warning},
                    {"role": "intent", "keyword": "잔잔한", "evidence": "잔잔한"},
                    {"role": "intent", "keyword": "재즈", "evidence": "재즈"}])
                self.assertEqual(set(response["applicable_label_ids"]), {"calm", "jazz"})
                self.assertEqual(response["unsupported_conditions"], [])

    def test_personal_request_still_reports_real_constraints(self):
        response = self.analyze("친구는 힙합 좋아하는데 나는 힙합 제외하고 3분 이내 재즈", [
            {"role": "unsupported", "keyword": "힙합", "evidence": "힙합 좋아하는데"},
            {"role": "unsupported", "keyword": "힙합", "evidence": "힙합 제외하고"},
            {"role": "unsupported", "keyword": "3분", "evidence": "3분 이내"},
            {"role": "intent", "keyword": "재즈", "evidence": "재즈"}])
        self.assertEqual(response["applicable_label_ids"], ["jazz"])
        self.assertEqual(response["unsupported_conditions"], ["힙합 제외하고", "3분 이내"])

    def test_preserve_titles_and_requests_for_a_friend(self):
        for text, role, clause in [
            ("친구가 좋아하는 곡 중 3분 이내 재즈", "unsupported", "3분 이내"),
            ("친구는 힙합 좋아하는데 나는 제목에 힙합 들어간 재즈", "title", "제목에 힙합 들어간"),
            ("친구는 힙합 좋아하는데 나는 힙합 말고 재즈", "unsupported", "힙합 말고"),
        ]:
            with self.subTest(text=text):
                response = self.analyze(text, [
                    {"role": role, "keyword": clause, "evidence": clause},
                    {"role": "intent", "keyword": "재즈", "evidence": "재즈"}])
                self.assertEqual(response["unsupported_conditions"], [clause])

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

    def test_walking_is_applied_through_the_score_tag_it_was_folded_into(self):
        response = self.analyze("산책할 때 들을 차분한 노래", [
            {"role": "intent", "keyword": "산책", "evidence": "산책할 때"},
            {"role": "intent", "keyword": "차분한", "evidence": "차분한 노래"}])
        self.assertEqual(response["applicable_label_ids"], ["walk", "calm"])
        self.assertEqual(response["replacements"], [])
        self.assertEqual(response["approximated"], [{"id": "walk", "label": "산책", "applied_as": "운동"}])
        self.assertEqual(response["alternatives"], [])

    def test_unscored_label_keeps_its_question_with_a_preselected_option(self):
        response = self.analyze("비 오는 날 들을 신나는 노래", [
            {"role": "intent", "keyword": "비 오는 날", "evidence": "비 오는 날"},
            {"role": "intent", "keyword": "신나는", "evidence": "신나는 노래"}])
        self.assertEqual(response["applicable_label_ids"], ["energetic"])
        group, = response["replacements"]
        self.assertEqual(group["id"], "rain")
        # The explicit mood is kept, so only the non-mood option remains and is preselected.
        self.assertEqual([row["id"] for row in group["options"]], ["focus"])
        self.assertEqual(group["default"], "focus")

    def test_multiple_missing_labels_never_override_an_explicit_mood(self):
        groups = replacement_groups({"nostalgia", "piano", "energetic"}, label_catalog())
        self.assertEqual({group["id"] for group in groups}, {"nostalgia", "piano"})
        options = {g["id"]: [row["id"] for row in g["options"]] for g in groups}
        self.assertEqual(options["nostalgia"], [])
        self.assertIsNone(next(g for g in groups if g["id"] == "nostalgia")["default"])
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

    # ---- source-tag aliases (no embedding model for reviewed dictionary terms) ----
    def test_inflected_source_tags_skip_the_embedding_model(self):
        with patch.object(pipeline, "get_matcher") as embed, patch.object(pipeline, "classify_sentence") as judge:
            response = self.analyze("출근길에 잔잔하게 밤산책 느낌으로", [
                {"role": "intent", "keyword": "출근길에", "evidence": "출근길에"},
                {"role": "intent", "keyword": "잔잔하게", "evidence": "잔잔하게"},
                {"role": "intent", "keyword": "밤산책", "evidence": "밤산책"}])
        embed.assert_not_called()
        judge.assert_not_called()
        self.assertEqual(set(response["applicable_label_ids"]), {"commute", "calm", "walk"})
        self.assertEqual([g["id"] for g in response["replacements"]], ["night"])

    def test_alias_lookup_only_strips_endings_down_to_a_known_term(self):
        cases = {"운동할": ["exercise"], "새벽에": ["dawn"], "따뜻하게": ["warm"], "비오는 날에": ["rain"],
                 "신나게": ["energetic"], "피아노연주곡": ["piano", "instrumental"],
                 "비행기": [], "휴가": [], "도로": [], "똥 쌀 때": []}
        for keyword, ids in cases.items():
            with self.subTest(keyword=keyword):
                self.assertEqual(pipeline.alias_ids(keyword), ids)

    # ---- sentence scan, used only when nothing else survived ----
    def test_scan_recovers_conditions_when_extraction_returns_nothing(self):
        response = self.analyze("비 오는 날 카페에서 들을 잔잔한 노래", [])
        self.assertEqual(set(response["applicable_label_ids"]), {"cafe", "calm"})
        group, = response["replacements"]
        self.assertEqual((group["id"], group["default"]), ("rain", "focus"))

    def test_scan_stays_off_for_negation_other_people_and_titles(self):
        for sentence in ["친구가 좋아하는 신나는 노래 말고", "제목에 비가 들어가는 노래", "어제 운동할 때 들었던 곡"]:
            with self.subTest(sentence=sentence):
                self.assertEqual(self.analyze(sentence, [])["labels"], [])

    def test_scan_respects_word_boundaries_for_single_syllable_terms(self):
        self.assertEqual(pipeline.scan_aliases("비행기 안에서 들을 곡"), [])
        self.assertEqual(pipeline.scan_aliases("밤양갱 같은 노래"), [])
        self.assertEqual([h["ids"] for h in pipeline.scan_aliases("밤에 들을 록 음악")], [["night"], ["rock"]])

    def test_scan_does_not_add_to_a_successful_extraction(self):
        response = self.analyze("운동할 때 밤에 들을 곡", [
            {"role": "intent", "keyword": "운동", "evidence": "운동할 때"}])
        self.assertEqual(response["applicable_label_ids"], ["exercise"])
        self.assertEqual(response["replacements"], [])

    # ---- ④ extraction grounding ----
    def test_spacing_changed_by_the_extractor_is_not_discarded(self):
        response = self.analyze("비 오는 날 들을 신나는 노래", [
            {"role": "intent", "keyword": "비오는 날", "evidence": "비오는 날"},
            {"role": "intent", "keyword": "신나는", "evidence": "신나는 노래"}])
        self.assertEqual(response["applicable_label_ids"], ["energetic"])
        self.assertEqual([g["id"] for g in response["replacements"]], ["rain"])

    def test_evidence_spanning_two_clauses_falls_back_to_the_keyword(self):
        response = self.analyze("카페에서 들을 잔잔한 노래", [
            {"role": "intent", "keyword": "잔잔한", "evidence": "카페에서 잔잔한"}])
        self.assertIn("calm", response["applicable_label_ids"])

    def test_text_that_is_not_in_the_sentence_is_still_discarded(self):
        self.assertIsNone(pipeline.ground_item("비행기에서 들을 곡", {"evidence": "바닷가에서", "keyword": "바다"}))
        self.assertEqual(pipeline.ground_item("비 오는 날 들을 곡", {"evidence": "비오는 날", "keyword": "비오는 날"}),
                         ("비 오는 날", "비 오는 날"))

    # ---- ⑤ judge ----
    def test_malformed_judge_answer_keeps_confirmed_labels(self):
        with patch.object(pipeline, "get_matcher") as embed, patch.object(
            pipeline, "classify_sentence", side_effect=ValueError("bad answer")
        ), patch.object(pipeline, "skip_cache") as no_cache:
            embed.return_value.match.return_value = ("rest", 0.1)
            response = self.analyze("운동할 때 숨 돌릴 때 들을 곡", [
                {"role": "intent", "keyword": "운동", "evidence": "운동할 때"},
                {"role": "intent", "keyword": "숨 돌릴", "evidence": "숨 돌릴 때"}])
        self.assertEqual(response["applicable_label_ids"], ["exercise"])
        self.assertEqual(response["unsupported_conditions"], ["숨 돌릴"])
        no_cache.assert_called_once()

    def test_network_errors_from_the_judge_still_surface(self):
        import requests
        with patch.object(pipeline, "get_matcher") as embed, patch.object(
            pipeline, "classify_sentence", side_effect=requests.ConnectionError()
        ), self.assertRaises(HTTPException) as raised:
            embed.return_value.match.return_value = ("rest", 0.1)
            self.analyze("숨 돌릴 때 들을 곡", [{"role": "intent", "keyword": "숨 돌릴", "evidence": "숨 돌릴 때"}])
        self.assertEqual(raised.exception.status_code, 502)

    def test_judge_sees_the_sentence_with_only_the_title_masked(self):
        with patch.object(pipeline, "get_matcher") as embed, patch.object(
            pipeline, "classify_sentence", return_value={"숨 돌릴": ["rest"]}
        ) as judge:
            embed.return_value.match.return_value = ("rest", 0.1)
            self.analyze("제목에 바다가 들어간, 숨 돌릴 때 들을 곡", [
                {"role": "title", "keyword": "바다", "evidence": "제목에 바다가 들어간"},
                {"role": "intent", "keyword": "숨 돌릴", "evidence": "숨 돌릴 때"}])
        context = judge.call_args.args[0]
        self.assertNotIn("바다", context)
        self.assertEqual(context, pipeline.MASK + ", 숨 돌릴 때 들을 곡")


class JudgeAnswerTests(unittest.TestCase):
    def test_partial_or_repeated_rows_are_merged_instead_of_failing(self):
        from services import melon_classifier
        rows = [{"keyword": "숨 돌릴", "ids": ["rest"]}, {"keyword": "숨 돌릴", "ids": ["calm"]}]
        trace = {}
        with patch.object(melon_classifier, "request_items", return_value=(rows, [])):
            groups = melon_classifier.classify_sentence("문장", LABELS, "k", pending=["숨 돌릴", "똥 쌀 때"],
                                                        by_keyword=True, options={"calm": {}}, trace=trace)
        self.assertEqual(groups, {"숨 돌릴": {"rest", "calm"}, "똥 쌀 때": set()})
        self.assertEqual(trace["judge_unanswered"], ["똥 쌀 때"])


class LabelProxyTests(unittest.TestCase):
    def test_proxied_labels_use_a_score_tag_and_are_catalog_applicable(self):
        tags, groups, unmatched = resolve_conditions(None, None, ["walk", "warm", "breakup", "sleep"])
        self.assertEqual((tags, groups, unmatched), (["운동", "차분한", "슬픈", "휴식"], [], []))
        applicable = {row["id"] for row in label_catalog() if row["applicable"]}
        self.assertTrue(set(LABEL_PROXY) <= applicable)
        self.assertFalse(set(LABEL_PROXY) & set(RULES))

    @unittest.skipUnless(MAKE_SAMPLE.exists(), "make_sample.py is not in this checkout")
    def test_proxy_table_matches_how_song_scores_were_built(self):
        """At least two source tags of the label were folded into exactly one score tag."""
        source = MAKE_SAMPLE.read_text(encoding="utf-8")
        start = source.index("TAG_MAP = {")
        tag_map = ast.literal_eval(source[start + len("TAG_MAP = "):source.index("\n}\n", start) + 2])
        norm = lambda t: re.sub(r"[\s_]+", "", t).lower()
        folded = {}
        for score_tag, terms in tag_map.items():
            for term in terms:
                folded.setdefault(norm(term), set()).add(score_tag)
        derived = {}
        for row in LABELS:
            if row["id"] in TAG_NAMES or row["dimension"] == "장르":
                continue
            hits = [t for term in row["source_tags"] for t in folded.get(norm(term), ())]
            if len(hits) >= 2 and len(set(hits)) == 1:
                derived[row["id"]] = hits[0]
        self.assertEqual(derived, {key: TAG_NAMES[target] for key, target in LABEL_PROXY.items()})


class CombinedJudgeTests(unittest.TestCase):
    def analyze(self, ids, alternatives):
        term = "똥 쌀 때"
        items = [{"role": "intent", "keyword": term, "evidence": term}]
        payload = {"matches": [{"keyword": term, "ids": ids}], "alternatives": alternatives}
        with patch.dict(os.environ, OPENAI_API_KEY="fixture", MUZIT_COMBINE_CHOICES="1"), \
                patch.object(pipeline, "request_items", return_value=items), \
                patch.object(pipeline, "get_matcher") as matcher, \
                patch("services.melon_classifier.requests.post") as post:
            matcher.return_value.match.return_value = ("night", 0.1)
            post.return_value.json.return_value = {"choices": [
                {"finish_reason": "stop", "message": {"content": json.dumps(payload)}}]}
            result = analyze_brief(term + " 듣기 좋은 노래")
            post.assert_called_once()
            schema = post.call_args.kwargs["json"]["response_format"]["json_schema"]["schema"]
            self.assertEqual(schema["required"], ["matches", "alternatives"])
            self.assertNotIn("night", schema["properties"]["alternatives"]["items"]["enum"])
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
