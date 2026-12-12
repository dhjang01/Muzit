import json
import os
from pathlib import Path

import requests

from .label_guidelines import LABEL_GUIDELINES
from .label_runtime import check_deadline


DICTIONARY = Path(__file__).with_name("melon_label_dictionary.json")
LABELS = json.loads(DICTIONARY.read_text(encoding="utf-8"))["labels"]
BY_ID = {row["id"]: row for row in LABELS}


def judge_model():
    return os.getenv("OPENAI_LABEL_MODEL") or "gpt-4.1-mini-2025-04-14"


def request_items(key, model, system, user, field, item, calls=None, *, options=None):
    fields = {field: {"type": "array", "items": item}}
    if options:
        fields["alternatives"] = {"type": "array", "items": {"type": "string", "enum": list(options)}}
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": model, "store": False, "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "dictionary_check", "strict": True, "schema": {
                    "type": "object", "additionalProperties": False, "required": list(fields),
                    "properties": fields,
                },
            }},
        }, timeout=check_deadline(),
    )
    response.raise_for_status()
    body = response.json()
    choice = body["choices"][0]
    if choice["finish_reason"] != "stop" or choice["message"].get("refusal"):
        raise ValueError("모델 응답 미완료")
    payload = json.loads(choice["message"]["content"])
    result = payload[field]
    if not isinstance(result, list):
        raise ValueError("지원하지 않는 모델 응답")
    if calls is not None:
        usage = body["usage"]
        calls.append(dict(model=body["model"], prompt=usage["prompt_tokens"],
                          completion=usage["completion_tokens"], total=usage["total_tokens"],
                          cached=(usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)))
    if options:
        choices = payload["alternatives"]
        if not isinstance(choices, list) or any(i not in options for i in choices):
            raise ValueError("잘못된 선택지")
        return result, list(dict.fromkeys(choices))[:3]
    return result


def request_array(key, model, system, user, field, allowed=None, calls=None):
    item = {"type": "string"}
    if allowed is not None:
        item["enum"] = allowed
    result = request_items(key, model, system, user, field, item, calls)
    if any(not isinstance(i, str) or not i.strip() for i in result):
        raise ValueError("지원하지 않는 모델 응답")
    if allowed is not None and any(i not in allowed for i in result):
        raise ValueError("지원하지 않는 라벨 응답")
    return list(dict.fromkeys(i.strip() for i in result))


def classify_sentence(sentence, labels, key, guidelines=LABEL_GUIDELINES, *, calls=None, pending=None,
                      by_keyword=False, options=None, trace=None):
    ids = [row["id"] for row in labels]
    definitions = "\n".join(
        f"{row['id']} | {row['dimension']} | {row['label']} | {row['definition']}" for row in labels
    )
    system = guidelines + "\n사전에서 해당하는 ID를 골라 반환하세요. 맞는 조건이 없으면 빈 배열입니다. 사전:\n" + definitions
    if pending is not None:
        system += "\n원문은 문맥 확인용입니다. 보류 표현들에 직접 해당하는 라벨만 반환하세요."
        sentence = json.dumps({"원문": sentence, "보류 표현": pending}, ensure_ascii=False)
        if by_keyword:
            system += "\n보류 표현마다 한 항목씩, 원문 표현과 해당 ID 목록을 반환하세요. 대응이 없으면 목록은 비웁니다."
            schema = {"type": "object", "additionalProperties": False, "required": ["keyword", "ids"],
                      "properties": {"keyword": {"type": "string", "enum": pending},
                                     "ids": {"type": "array", "items": {"type": "string", "enum": ids}}}}
            if options:
                system += (
                    "\n먼저 기존 기준대로 matches를 판정합니다. 추측한 취향이나 대안은 matches에 절대 넣지 마세요. "
                    "모든 ids가 비었을 때만 alternatives에 사용자가 직접 고를 서로 다른 방향의 선택지 최대 3개를 "
                    "허용된 ID 중에서 제안하세요. 분위기를 우선하며 장르도 가능합니다. 배제된 조건이나 "
                    "언급하지 않은 활동은 제안하지 마세요. 일치한 ID가 하나라도 있으면 alternatives는 빈 배열입니다."
                )
                rows, alternatives = request_items(key, judge_model(), system, sentence, "matches",
                                                   schema, calls, options=options)
            else:
                rows = request_items(key, judge_model(), system, sentence, "matches", schema, calls)
            # A missing or repeated keyword used to fail the whole request (and every label already
            # confirmed). Merge what was answered; an unanswered keyword simply has no label.
            groups = {keyword: set() for keyword in pending}
            for row in rows:
                if row["keyword"] not in groups or set(row["ids"]) - set(ids):
                    raise ValueError("보류 표현별 판정이 잘못되었습니다.")
                groups[row["keyword"]].update(row["ids"])
            if trace is not None:
                trace["judge_unanswered"] = [k for k in pending if k not in {row["keyword"] for row in rows}]
            if options and trace is not None:
                trace["alternatives"] = [] if any(groups.values()) else [options[i] for i in alternatives]
            return groups
    return set(request_array(key, judge_model(), system, sentence, "ids", ids, calls))
