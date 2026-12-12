import os
from time import monotonic
from threading import Thread

from services.label_runtime import log, skip_cache, stage
from functools import lru_cache

import requests
from fastapi import HTTPException

from services.melon_classifier import LABELS, judge_model, request_array
from services.label_replacements import replacement_groups
from services.label_pipeline import analyze_sentence, EmbeddingUnavailable, get_matcher
from services.recommender import ACTIVITY_LABELS, LABEL_PROXY, MOOD_LABELS, TAG_NAMES, resolve_conditions


@lru_cache(maxsize=1)
def label_catalog():
    unmatched = set(resolve_conditions(None, None, [row["id"] for row in LABELS])[2])
    return [
        {key: row[key] for key in ("id", "label", "dimension")} | {"applicable": row["label"] not in unmatched}
        for row in LABELS
    ]


_warming_since = None


def warming_up():
    # Only delay deployment readiness, never the public health or manual routes.
    start = _warming_since
    return start is not None and monotonic() - start < 60


def warm_labels():
    global _warming_since
    # The model lock is shared with on-demand loading. Keep health/manual
    # routes usable even when the initial model download is unavailable.
    def warm():
        global _warming_since
        start = monotonic()
        try:
            get_matcher()
        except Exception as exc:
            log.warning("label_warmup failed=%s", type(exc).__name__)
        else:
            log.info("label_warmup model_ms=%.1f", (monotonic() - start) * 1000)
        finally:
            _warming_since = None
    if os.getenv("OPENAI_API_KEY", "").strip():
        _warming_since = monotonic()
        Thread(target=warm, name="label-warmup", daemon=True).start()


def applicable_options():
    return {row["id"]: row for row in label_catalog() if row["applicable"]}


def alternative_labels(brief, api_key):
    options = applicable_options()
    menu = "\n".join(f"{key}: {row['label']} ({row['dimension']})" for key, row in options.items())
    instructions = (
        "직접 적용할 조건을 찾지 못해 사용자가 고를 음악 선택지를 제안합니다. "
        "아래에서 서로 다른 방향의 ID 세 개를 고르세요. 분위기를 우선하고 어울리는 장르도 제안할 수 있습니다. "
        "사용자가 배제한 분위기나 장르는 제안하지 마세요. 가능한 선택지가 적으면 더 적게 반환하세요. "
        "사용자가 말하지 않은 활동을 추정하지 마세요. 이 선택지는 확정 라벨이 아닙니다.\n" + menu
    )
    try:
        ids = request_array(api_key, judge_model(), instructions, brief, "alternatives", list(options))
    except (requests.RequestException, KeyError, IndexError, TypeError, ValueError):
        skip_cache()
        # Manual selection remains available if the optional model call fails.
        return []
    return [options[key] for key in ids[:3]]


def analyze_brief(brief: str):
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(503, "백엔드 .env에 OPENAI_API_KEY를 설정하고 서버를 재시작해 주세요.")
    try:
        trace = {}
        combine = os.getenv("MUZIT_COMBINE_CHOICES", "1") == "1"
        ids = analyze_sentence(brief, api_key, trace=trace, report_unsupported=True,
                               choice_provider=applicable_options if combine else None)
    except EmbeddingUnavailable as exc:
        raise HTTPException(503, str(exc)) from None
    except requests.HTTPError as exc:
        status = exc.response.status_code
        if status in (401, 403):
            raise HTTPException(503, "백엔드 OpenAI API 키와 모델 사용 권한을 확인해 주세요.") from None
        if status == 404:
            raise HTTPException(503, "백엔드의 OPENAI_KEYWORD_MODEL과 OPENAI_LABEL_MODEL이 현재 키로 호출 가능한 모델인지 확인해 주세요.") from None
        if status == 429:
            raise HTTPException(429, "OpenAI API의 사용 한도 또는 결제 잔액을 확인해 주세요.") from None
        raise HTTPException(502, "OpenAI가 라벨 분석 요청을 처리하지 못했어요.") from None
    except requests.Timeout:
        raise
    except requests.RequestException:
        raise HTTPException(502, "OpenAI에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요.") from None
    except (KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, "라벨을 분석하지 못했어요. 잠시 뒤 다시 시도해 주세요.") from None

    labels = [{"id": row["id"], "label": row["label"]} for row in LABELS if row["id"] in ids]
    with stage("catalog"):
        unmatched = resolve_conditions(None, None, [row["id"] for row in labels])[2] if labels else []
        applicable = [row["id"] for row in labels if row["label"] not in unmatched]
        replacements = replacement_groups(ids, label_catalog()) if unmatched else []
    alternatives = []
    if not applicable and not replacements:
        if "alternatives" in trace:
            alternatives = trace["alternatives"]
        else:
            with stage("choices"):
                alternatives = alternative_labels(brief, api_key)
    return {
        "labels": labels,
        "applicable_label_ids": applicable,
        "replacements": replacements,
        "alternatives": alternatives,
        "unsupported_conditions": list(dict.fromkeys([*trace["unsupported"], *unmatched])),
        "approximated": [{"id": row["id"], "label": row["label"], "applied_as": TAG_NAMES[LABEL_PROXY[row["id"]]]}
                         for row in labels if row["id"] in LABEL_PROXY],
        "activity_label": next((name for key, name in ACTIVITY_LABELS.items() if key in ids), None),
        "mood_label": next((name for key, name in MOOD_LABELS.items() if key in ids), None),
    }
