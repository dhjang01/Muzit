"""Run sentences through the real label pipeline (OpenAI API + KoSimCSE) and save the results.

Run from the backend folder:
  python scripts/run_label_check.py --tag after                 # built-in sentences
  python scripts/run_label_check.py --file my.txt --tag after   # one sentence per line
  python scripts/run_label_check.py --compare before after      # compare two saved runs
  python scripts/run_label_check.py --report before after       # Markdown tables for the report
  python scripts/run_label_check.py --file scripts/eval_sentences_v7_100.json --tag after100
  python scripts/run_label_check.py --score scripts/eval_sentences_v7_100.json before100 after100
  # Baseline from another checkout (works whether or not the changes are committed):
  #   git worktree add ../muzit-baseline b631eb2
  #   python scripts/run_label_check.py --backend ../muzit-baseline/backend --file ... --tag before100
Results are written to scripts/results/label_check_<tag>.json (no API key is saved).
"""
import argparse
import hashlib
import json
import statistics
import os
import sys
import time
from collections import Counter
from getpass import getpass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RESULTS = Path(__file__).resolve().parent / "results"
sys.path.insert(0, str(ROOT))

DEFAULT_SENTENCES = [
    "비 오는 날 카페에서 들을 잔잔한 노래",
    "출근길에 들을 신나는 음악",
    "새벽에 공부할 때 들을 곡 추천해줘",
    "밤에 드라이브하면서 들을 록 음악",
    "자기 전에 듣는 편안한 음악",
    "가을에 산책할 때 듣기 좋은 노래",
    "헬스할 때 들을 힙합",
    "책 읽을 때 틀어 둘 피아노 연주곡",
    "여름밤 감성 노래 추천",
    "이별하고 나서 들을 노래",
    "퇴근하고 집에서 쉬면서 들을 따뜻한 노래",
    "스트레스 풀리는 신나는 노래",
    "주말 아침에 청소하면서 들을 노래",
    "시험 기간에 집중 잘 되는 음악",
    "친구들이랑 여행 갈 때 차에서 들을 노래",
    "우울할 때 위로가 되는 노래",
    "설레는 봄 노래 추천해줘",
    "조용한 재즈 틀어줘",
    "제목에 바다가 들어간 신나는 노래",
    "발라드 말고 잔잔한 인디 음악",
]
OUTCOMES = {
    "applied": "적용 라벨 있음",
    "replacement_default": "적용 라벨 없음, 대체 질문 기본값 있음",
    "question_only": "대체 질문만 있음 (기본값 없음)",
    "none": "라벨 없음",
    "error": "오류",
}


def run(sentences, tag):
    import requests
    from services import label_pipeline as pipeline
    from services.label_replacements import replacement_groups
    from services.melon_classifier import LABELS
    from services.playlist_labels import applicable_options, label_catalog
    from services.recommender import resolve_conditions
    try:
        from services.recommender import LABEL_PROXY  # absent before the change
    except ImportError:
        LABEL_PROXY = {}

    key = os.getenv("OPENAI_API_KEY", "").strip() or getpass("OPENAI_API_KEY (화면에 표시되지 않음): ").strip()
    if not key:
        raise SystemExit("OPENAI_API_KEY가 없습니다.")
    name = {row["id"]: row["label"] for row in LABELS}
    print(f"[{tag}] 실행 코드: {Path(pipeline.__file__).resolve().parents[1]}")
    print(f"[{tag}] KoSimCSE 모델을 불러오는 중... (처음에는 다운로드 때문에 몇 분 걸릴 수 있음)")
    pipeline.get_matcher()
    combine = os.getenv("MUZIT_COMBINE_CHOICES", "1") == "1"

    rows = []
    for number, sentence in enumerate(sentences, 1):
        trace, calls = {}, []
        start = time.monotonic()
        error = None
        try:
            ids = pipeline.analyze_sentence(sentence, key, calls=calls, trace=trace, report_unsupported=True,
                                            choice_provider=applicable_options if combine else None)
        except requests.HTTPError as exc:
            status = exc.response.status_code
            hints = {401: "API 키가 잘못됐습니다.", 403: "키에 권한이 없습니다.",
                     404: "모델 이름을 이 키로 쓸 수 없습니다. OPENAI_KEYWORD_MODEL / OPENAI_LABEL_MODEL을 확인하세요.",
                     429: "사용 한도 또는 결제 잔액을 확인하세요."}
            if status in hints:
                raise SystemExit(f"OpenAI 오류 {status}: {hints[status]}")
            ids, error = set(), f"HTTP {status}"
        except Exception as exc:  # keep going; one bad sentence should not stop the run
            ids, error = set(), f"{type(exc).__name__}: {exc}"
        seconds = time.monotonic() - start

        labels = [row for row in LABELS if row["id"] in ids]
        unmatched = resolve_conditions(None, None, [row["id"] for row in labels])[2] if labels else []
        applicable = [row["id"] for row in labels if row["label"] not in unmatched]
        groups = replacement_groups(ids, label_catalog()) if unmatched else []
        defaults = {g["id"]: g.get("default") for g in groups if g.get("default")}
        outcome = ("error" if error else "applied" if applicable else "replacement_default" if defaults
                   else "question_only" if groups else "none")
        row = dict(sentence=sentence, outcome=outcome, error=error, seconds=round(seconds, 2),
                   labels=sorted(ids), applicable=applicable, replacements={g["id"]: g.get("default") for g in groups},
                   approximated=[i for i in applicable if i in LABEL_PROXY],
                   unsupported=trace.get("unsupported", []),
                   routes=[dict(keyword=m["keyword"], route=m.get("route"), ids=m.get("ids", [m.get("best")]),
                                score=None if m.get("score") is None else round(m["score"], 3))
                           for m in trace.get("matches", [])],
                   resolved=trace.get("resolved", []), discarded=trace.get("discarded", []),
                   regrounded=trace.get("regrounded", []), judge_error=trace.get("judge_error"),
                   judge_unanswered=trace.get("judge_unanswered", []),
                   scanned=[dict(keyword=h["keyword"], ids=h["ids"]) for h in trace.get("scanned", [])],
                   tokens=sum(c["total"] for c in calls), api_calls=len(calls))
        rows.append(row)

        print(f"\n[{number}/{len(sentences)}] {sentence}")
        for m in row["routes"]:
            score = f" {m['score']}" if m["score"] is not None else ""
            found = ", ".join(name.get(i, str(i)) for i in m["ids"] if i)
            if m["route"] == "pending":
                print(f"   - '{m['keyword']}' → 보류 (임베딩 1순위 {found}{score}, 기준 미달) → LLM #2 판정으로")
            else:
                print(f"   - '{m['keyword']}' → {found} ({m['route']}{score})")
        if row["resolved"]:
            print(f"   판정(LLM #2) 결과: {[name[i] for i in row['resolved']]}")
        if row["scanned"]:
            print(f"   문장 직접 검색: {[(h['keyword'], [name[i] for i in h['ids']]) for h in row['scanned']]}")
        if row["discarded"]:
            print(f"   원문 확인 실패로 버려진 추출: {[d.get('keyword') for d in row['discarded']]}")
        if row["regrounded"]:
            print(f"   띄어쓰기·인용 범위를 원문 기준으로 고친 추출: {[(d['evidence'], d['grounded']) for d in row['regrounded']]}")
        if row["judge_error"] or row["judge_unanswered"]:
            print(f"   판정 응답 문제: {row['judge_error'] or ''} 미응답 {row['judge_unanswered']}")
        print(f"   ▶ 적용 라벨: {[name[i] for i in applicable] or '없음'}"
              + (f" (대체 적용: {[name[i] for i in row['approximated']]})" if row["approximated"] else ""))
        if groups:
            print(f"   ▶ 대체 질문: " + ", ".join(f"{name[k]}→{name.get(v, '기본값 없음') if v else '기본값 없음'}"
                                           for k, v in row["replacements"].items()))
        if row["unsupported"]:
            print(f"   ▶ 적용 불가: {row['unsupported']}")
        if error:
            print(f"   ! 오류: {error}")
        print(f"   호출 {row['api_calls']}회 · 토큰 {row['tokens']} · {row['seconds']}초")

    summarize(tag, rows)
    RESULTS.mkdir(exist_ok=True)
    out = RESULTS / f"label_check_{tag}.json"
    out.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n결과 저장: {out}")


def summarize(tag, rows):
    count = Counter(r["outcome"] for r in rows)
    routes = Counter(m["route"] for r in rows for m in r["routes"])
    n = len(rows)
    print(f"\n===== 요약 [{tag}] 문장 {n}개 =====")
    for key, text in OUTCOMES.items():
        if count[key]:
            print(f"  {text}: {count[key]} ({count[key] / n:.0%})")
    usable = count["applied"] + count["replacement_default"]
    print(f"  → 추천까지 이어지는 문장: {usable}/{n} ({usable / n:.0%})")
    print(f"  키워드 매칭 경로: {dict(routes)}")
    print(f"  총 토큰 {sum(r['tokens'] for r in rows)} · 평균 {sum(r['seconds'] for r in rows) / n:.1f}초/문장")


def compare(before, after):
    a = {r["sentence"]: r for r in json.loads((RESULTS / f"label_check_{before}.json").read_text(encoding="utf-8"))}
    b = {r["sentence"]: r for r in json.loads((RESULTS / f"label_check_{after}.json").read_text(encoding="utf-8"))}
    for tag, rows in ((before, list(a.values())), (after, list(b.values()))):
        summarize(tag, rows)
    print(f"\n===== 문장별 변화 ({before} → {after}) =====")
    for sentence in a.keys() & b.keys():
        x, y = a[sentence], b[sentence]
        if (x["outcome"], x["applicable"]) != (y["outcome"], y["applicable"]):
            print(f"  {sentence}\n     {x['outcome']} {x['applicable']}  →  {y['outcome']} {y['applicable']}")


ROUTES = ["exact", "alias", "embedding", "pending", "scan"]


def metrics(rows):
    n = len(rows)
    count = Counter(r["outcome"] for r in rows)
    routes = Counter(m["route"] for r in rows for m in r["routes"])
    routes["scan"] = sum(len(r.get("scanned", [])) for r in rows)
    pct = lambda k: f"{k}/{n} ({k / n:.0%})"
    return {
        "문장 수": str(n),
        "추천까지 이어진 문장 (적용 라벨 또는 대체 질문 기본값)": pct(count["applied"] + count["replacement_default"]),
        "적용 라벨이 있는 문장": pct(count["applied"]),
        "라벨이 전혀 없는 문장": pct(count["none"] + count["question_only"]),
        "오류로 실패한 문장": pct(count["error"]),
        **{f"키워드 매칭 경로: {r}": str(routes[r]) for r in ROUTES},
        "원문 확인 실패로 버려진 추출": str(sum(len(r["discarded"]) for r in rows)),
        "원문 기준으로 고쳐서 살린 추출": str(sum(len(r.get("regrounded", [])) for r in rows)),
        "판정 응답 형식 오류 (결과 유지)": str(sum(1 for r in rows if r.get("judge_error"))),
        "문장당 평균 OpenAI 호출 수": f"{sum(r['api_calls'] for r in rows) / n:.2f}",
        "문장당 평균 토큰": f"{sum(r['tokens'] for r in rows) / n:.0f}",
        "문장당 평균 처리 시간(초)": f"{sum(r['seconds'] for r in rows) / n:.1f}",
    }


def report(before, after):
    load = lambda tag: json.loads((RESULTS / f"label_check_{tag}.json").read_text(encoding="utf-8"))
    a, b = load(before), load(after)
    ma, mb = metrics(a), metrics(b)
    lines = [f"| 지표 | 기준선 ({before}) | 개선 ({after}) |", "|---|---|---|"]
    lines += [f"| {k} | {ma[k]} | {mb[k]} |" for k in ma]
    names = {}
    try:
        from services.melon_classifier import LABELS
        names = {row["id"]: row["label"] for row in LABELS}
    except Exception:
        pass
    show = lambda r: ("오류" if r["outcome"] == "error" else
                      ", ".join(names.get(i, i) for i in r["applicable"])
                      or ("대체: " + ", ".join(f"{names.get(k, k)}→{names.get(v, v)}"
                                             for k, v in r["replacements"].items() if v) if r["replacements"] else "없음"))
    by_sentence = {r["sentence"]: r for r in b}
    lines += ["", f"| 문장 | 기준선 ({before}) | 개선 ({after}) |", "|---|---|---|"]
    for r in a:
        if r["sentence"] in by_sentence:
            lines.append(f"| {r['sentence']} | {show(r)} | {show(by_sentence[r['sentence']])} |")
    text = "\n".join(lines)
    out = RESULTS / f"report_{before}_vs_{after}.md"
    out.write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"\n표 저장: {out}")


def load_gold(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data["sentences"] if isinstance(data, dict) else data


def score_rows(gold, rows):
    """Metrics against the fixed gold set. Labels are compared as dictionary IDs (54-label level)."""
    by_text = {r["sentence"]: r for r in rows}
    missing = [g["text"] for g in gold if g["text"] not in by_text]
    if missing:
        raise SystemExit(f"결과에 없는 정답 문장 {len(missing)}개: {missing[:3]} ... 같은 정답 파일로 실행했는지 확인하세요.")
    t = Counter()
    per_cat, failures = {}, []
    seconds = []
    for g in gold:
        r = by_text[g["text"]]
        req, ok, forb = set(g["required"]), set(g["required"]) | set(g["allowed"]), set(g["forbidden"])
        pred = set(r.get("labels", r["applicable"]))
        usable = set(r["applicable"]) | {v for v in r["replacements"].values() if v}
        exact = req <= pred <= ok
        bad = pred & forb
        t["pred"] += len(pred); t["pred_ok"] += len(pred & ok)
        t["req"] += len(req); t["req_hit"] += len(pred & req)
        t["exact"] += exact; t["forb_hits"] += len(bad); t["forb_sent"] += bool(bad)
        t["error"] += r["outcome"] == "error"
        t["pending_sent"] += any(m["route"] == "pending" for m in r["routes"])
        t["calls"] += r["api_calls"]; t["tokens"] += r["tokens"]; seconds.append(r["seconds"])
        if req:
            t["need"] += 1
            t["connected"] += bool(usable) and not (set(r["applicable"]) & forb)
        else:
            t["none"] += 1
            t["none_ok"] += usable <= set(g["allowed"])
        if g.get("has_unsupported") is not None:
            t["uns_n"] += 1
            t["uns_ok"] += bool(r["unsupported"]) == g["has_unsupported"]
        c = per_cat.setdefault(g["category"], Counter())
        c["n"] += 1; c["exact"] += exact; c["req"] += len(req); c["req_hit"] += len(pred & req)
        c["pred"] += len(pred); c["pred_ok"] += len(pred & ok); c["forb"] += len(bad)
        if not exact or bad:
            failures.append((g["id"], g["text"], sorted(req), sorted(pred), sorted(bad)))
    pct = lambda a, b: f"{a / b:.1%} ({a}/{b})" if b else "해당 없음"
    p95 = sorted(seconds)[max(0, int(round(0.95 * len(seconds))) - 1)]
    summary = {
        "라벨 정밀도 (허용 라벨 포함)": pct(t["pred_ok"], t["pred"]),
        "필수 라벨 재현율": pct(t["req_hit"], t["req"]),
        "문장 완전 일치": pct(t["exact"], len(gold)),
        "금지 라벨 오탐 (개 / 문장)": f"{t['forb_hits']} / {t['forb_sent']}",
        "추천 연결 성공 (필수 라벨이 있는 문장)": pct(t["connected"], t["need"]),
        "조건 없는 문장을 라벨 없이 처리": pct(t["none_ok"], t["none"]),
        "적용 불가 요구 감지 정확도": pct(t["uns_ok"], t["uns_n"]),
        "문장 보류율 (LLM #2 호출 문장)": pct(t["pending_sent"], len(gold)),
        "오류로 실패한 문장": pct(t["error"], len(gold)),
        "OpenAI 호출 (합계 / 문장당)": f"{t['calls']} / {t['calls'] / len(gold):.2f}",
        "총 토큰 (합계 / 문장당)": f"{t['tokens']} / {t['tokens'] / len(gold):.0f}",
        "응답시간 중앙값 / P95 (초)": f"{statistics.median(seconds):.2f} / {p95:.2f}",
    }
    cats = {k: {"문장": str(c["n"]), "완전 일치": pct(c["exact"], c["n"]),
                "재현율": pct(c["req_hit"], c["req"]), "정밀도": pct(c["pred_ok"], c["pred"]),
                "금지 오탐": str(c["forb"])} for k, c in sorted(per_cat.items())}
    return summary, cats, failures


def score(gold_path, tags):
    gold = load_gold(gold_path)
    digest = hashlib.sha256(Path(gold_path).read_bytes()).hexdigest()[:12]
    load = lambda tag: json.loads((RESULTS / f"label_check_{tag}.json").read_text(encoding="utf-8"))
    results = {tag: score_rows(gold, load(tag)) for tag in tags}
    lines = [f"정답 파일 `{Path(gold_path).name}` (sha256 {digest}) · 문장 {len(gold)}개", "",
             "| 지표 | " + " | ".join(tags) + " |", "|---|" + "---|" * len(tags)]
    for key in results[tags[0]][0]:
        lines.append(f"| {key} | " + " | ".join(results[t][0][key] for t in tags) + " |")
    for tag in tags:
        lines += ["", f"**유형별 결과 ({tag})**", "", "| 유형 | 문장 | 완전 일치 | 재현율 | 정밀도 | 금지 오탐 |",
                  "|---|---|---|---|---|---|"]
        lines += [f"| {k} | " + " | ".join(v.values()) + " |" for k, v in results[tag][1].items()]
    last = tags[-1]
    lines += ["", f"**틀린 문장 ({last}, {len(results[last][2])}개)**", "", "| ID | 문장 | 필수 | 예측 | 금지 오탐 |",
              "|---|---|---|---|---|"]
    lines += [f"| {i} | {text} | {', '.join(req) or '-'} | {', '.join(pred) or '-'} | {', '.join(bad) or '-'} |"
              for i, text, req, pred, bad in results[last][2]]
    text = "\n".join(lines)
    out = RESULTS / f"score_{'_vs_'.join(tags)}.md"
    out.write_text(text + "\n", encoding="utf-8")
    print(text)
    print(f"\n채점표 저장: {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tag", default="run", help="결과 파일 이름에 붙일 이름 (예: before, after)")
    parser.add_argument("--file", help="문장 파일 (한 줄에 한 문장, UTF-8)")
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"), help="저장된 두 결과 비교")
    parser.add_argument("--report", nargs=2, metavar=("BEFORE", "AFTER"), help="보고서용 마크다운 표 출력")
    parser.add_argument("--backend", help="다른 체크아웃의 backend 폴더 코드로 실행 (기준선 측정용)")
    parser.add_argument("--score", nargs="+", metavar="GOLD_OR_TAG",
                        help="정답 파일과 결과 태그들로 채점: --score gold.json before100 after100")
    args = parser.parse_args()
    if args.score:
        if len(args.score) < 2:
            parser.error("--score 다음에 정답 파일과 결과 태그를 1개 이상 주세요.")
        score(args.score[0], args.score[1:])
        return
    if args.compare:
        compare(*args.compare)
        return
    if args.report:
        report(*args.report)
        return
    if args.backend:
        code = Path(args.backend).resolve()
        if not (code / "services" / "label_pipeline.py").is_file():
            raise SystemExit(f"{code} 에 services/label_pipeline.py가 없습니다. backend 폴더 경로를 주세요.")
        sys.path.insert(0, str(code))
    sentences = DEFAULT_SENTENCES
    if args.file and args.file.endswith(".json"):
        sentences = [row["text"] for row in load_gold(args.file)]
    elif args.file:
        sentences = [line.strip() for line in Path(args.file).read_text(encoding="utf-8").splitlines() if line.strip()]
    run(sentences, args.tag)


if __name__ == "__main__":
    main()
