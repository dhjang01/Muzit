"""Offline before/after check for label coverage (no API key, no embedding model).

Run from backend: python scripts/label_coverage_report.py
1) How many dictionary labels can drive a recommendation (have a song score or a proxy).
2) How many extractor-style keywords resolve without the embedding model.
3) What the sentence scan recovers when extraction returns nothing.
The keyword and sentence lists are hand-written examples, not user logs.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from services.label_pipeline import LABEL_NAMES, alias_ids, label_key, scan_aliases  # noqa: E402
from services.melon_classifier import LABELS  # noqa: E402
from services.playlist_labels import label_catalog  # noqa: E402
from services.recommender import LABEL_PROXY  # noqa: E402

KEYWORDS = [
    "운동할", "운동", "헬스할 때", "러닝", "출근길", "출근길에", "퇴근할 때", "등하교", "공부할 때", "시험공부",
    "작업할 때", "일할때", "드라이브할 때", "운전 중", "산책할 때", "걸을 때", "잠들기 전", "자기 전", "책 읽을 때",
    "독서할 때", "카페에서", "쉴 때", "휴식", "잔잔한", "잔잔하게", "조용한", "차분하게", "신나는", "신나게", "경쾌한",
    "슬픈", "애절한", "따뜻한", "포근한", "편안하게", "여유로운", "감성적인", "설레는", "몽환적인", "청량한",
    "비 오는 날", "비오는 날에", "새벽에", "밤에", "아침에", "가을에", "겨울", "여름밤", "이별 노래", "힐링",
    "피아노 연주곡", "재즈", "록", "힙합", "발라드", "뉴에이지", "기분 전환", "스트레스 해소", "추억", "여행 갈 때",
]
SENTENCES = [
    "비 오는 날 카페에서 들을 잔잔한 노래", "출근길에 들을 신나는 음악", "새벽에 공부할 때 들을 곡",
    "밤에 드라이브하면서 들을 록 음악", "자기 전에 듣는 편안한 음악", "가을에 산책할 때 듣기 좋은 노래",
    "헬스할 때 들을 힙합", "책 읽을 때 틀어 둘 피아노 연주곡", "여름밤 감성 노래 추천", "이별 노래 추천해줘",
]


def main():
    catalog = label_catalog()
    after = sum(row["applicable"] for row in catalog)
    before = after - len(LABEL_PROXY)
    print(f"[1] recommendable labels: before {before}/{len(LABELS)} -> after {after}/{len(LABELS)}")

    old = [k for k in KEYWORDS if label_key(k) in LABEL_NAMES]
    new = [k for k in KEYWORDS if label_key(k) in LABEL_NAMES or alias_ids(k)]
    print(f"[2] keywords resolved without embedding: before {len(old)}/{len(KEYWORDS)} -> after {len(new)}/{len(KEYWORDS)}")
    print("    still sent to embedding:", [k for k in KEYWORDS if k not in new])

    print("[3] sentence scan (only used when extraction/embedding/judge give nothing):")
    for sentence in SENTENCES:
        hits = scan_aliases(sentence)
        ids = list(dict.fromkeys(i for h in hits for i in h["ids"]))
        usable = [i for i in ids if next(r for r in catalog if r["id"] == i)["applicable"]]
        print(f"    {sentence} -> {ids} (recommendable: {usable})")


if __name__ == "__main__":
    main()
