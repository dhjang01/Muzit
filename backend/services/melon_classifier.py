import json
import os
from pathlib import Path

import requests

from .label_guidelines import LABEL_GUIDELINES


DICTIONARY = Path(__file__).with_name("melon_label_dictionary.json")
LABELS = json.loads(DICTIONARY.read_text(encoding="utf-8"))["labels"]
BY_ID = {row["id"]: row for row in LABELS}


def judge_model():
    return os.getenv("OPENAI_LABEL_MODEL") or "gpt-4.1-mini-2025-04-14"


def request_items(key, model, system, user, field, item, calls=None):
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
                    "type": "object", "additionalProperties": False, "required": [field],
                    "properties": {field: {"type": "array", "items": item}},
                },
            }},
        }, timeout=(5, 25),
    )
    response.raise_for_status()
    body = response.json()
    choice = body["choices"][0]
    if choice["finish_reason"] != "stop" or choice["message"].get("refusal"):
        raise ValueError("모델 응답 미완료")
    result = json.loads(choice["message"]["content"])[field]
    if not isinstance(result, list):
        raise ValueError("지원하지 않는 모델 응답")
    if calls is not None:
        usage = body["usage"]
        calls.append(dict(model=body["model"], prompt=usage["prompt_tokens"],
                          completion=usage["completion_tokens"], total=usage["total_tokens"],
                          cached=(usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)))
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
                      by_keyword=False):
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
            rows = request_items(key, judge_model(), system, sentence, "matches", schema, calls)
            groups = {row["keyword"]: set(row["ids"]) for row in rows}
            if groups.keys() != set(pending) or len(rows) != len(groups) or any(v - set(ids) for v in groups.values()):
                raise ValueError("보류 표현별 판정이 불완전합니다.")
            return groups
    return set(request_array(key, judge_model(), system, sentence, "ids", ids, calls))
