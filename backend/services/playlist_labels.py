import os

import requests
from fastapi import HTTPException

from services.melon_classifier import LABELS
from services.label_pipeline import analyze_sentence, EmbeddingUnavailable
from services.recommender import ACTIVITY_LABELS, MOOD_LABELS, resolve_conditions


def analyze_brief(brief: str):
    api_key = os.getenv("OPENAI_API_KEY", "").strip()
    if not api_key:
        raise HTTPException(503, "백엔드 .env에 OPENAI_API_KEY를 설정하고 서버를 재시작해 주세요.")
    try:
        trace = {}
        ids = analyze_sentence(brief, api_key, trace=trace, report_unsupported=True)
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
    except requests.RequestException:
        raise HTTPException(502, "OpenAI에 연결하지 못했어요. 잠시 뒤 다시 시도해 주세요.") from None
    except (KeyError, IndexError, TypeError, ValueError):
        raise HTTPException(502, "라벨을 분석하지 못했어요. 잠시 뒤 다시 시도해 주세요.") from None

    labels = [{"id": row["id"], "label": row["label"]} for row in LABELS if row["id"] in ids]
    unmatched = resolve_conditions(None, None, [row["id"] for row in labels])[2] if labels else []
    return {
        "labels": labels,
        "applicable_label_ids": [row["id"] for row in labels if row["label"] not in unmatched],
        "unsupported_conditions": list(dict.fromkeys([*trace["unsupported"], *unmatched])),
        "activity_label": next((name for key, name in ACTIVITY_LABELS.items() if key in ids), None),
        "mood_label": next((name for key, name in MOOD_LABELS.items() if key in ids), None),
    }
