import json
from pathlib import Path

import requests

from .label_guidelines import LABEL_GUIDELINES


DICTIONARY = Path(__file__).with_name("melon_label_dictionary.json")
LABELS = json.loads(DICTIONARY.read_text(encoding="utf-8"))["labels"]
BY_ID = {row["id"]: row for row in LABELS}


def classify_sentence(sentence, labels, key, guidelines=LABEL_GUIDELINES):
    ids = [row["id"] for row in labels]
    definitions = "\n".join(
        f"{row['id']} | {row['dimension']} | {row['label']} | {row['definition']}" for row in labels
    )
    response = requests.post(
        "https://api.openai.com/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": "gpt-4.1-mini", "store": False, "temperature": 0,
            "messages": [
                {"role": "system", "content": guidelines + "\n사전에서 해당하는 ID를 골라 반환하세요. "
                 "맞는 조건이 없으면 빈 배열입니다. 사전:\n" + definitions},
                {"role": "user", "content": sentence},
            ],
            "response_format": {"type": "json_schema", "json_schema": {
                "name": "dictionary_check", "strict": True, "schema": {
                    "type": "object", "additionalProperties": False, "required": ["ids"],
                    "properties": {"ids": {"type": "array", "items": {"type": "string", "enum": ids}}},
                },
            }},
        }, timeout=(5, 25),
    )
    response.raise_for_status()
    choice = response.json()["choices"][0]
    if choice["finish_reason"] != "stop" or choice["message"].get("refusal"):
        raise ValueError("모델 응답 미완료")
    result = json.loads(choice["message"]["content"])["ids"]
    if not isinstance(result, list) or any(i not in ids for i in result):
        raise ValueError("지원하지 않는 라벨 응답")
    return set(result)
