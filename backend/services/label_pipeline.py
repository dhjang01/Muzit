"""Natural-language playlist requests, from keyword extraction to label IDs."""
import json
import os
import re
import unicodedata
from threading import Lock

from .label_runtime import skip_cache, stage
from .melon_classifier import DICTIONARY, LABELS, classify_sentence, request_items

THRESHOLD = 0.5359503626823425
REPO = "BM-K/KoSimCSE-roberta-multitask"
REVISION = "c83e4efdf7ee6647e62498ce8738e4efe10e5def"
EXTRACT = """이번에 실제로 음악을 듣는 상황과, 듣고 싶은 음악의 조건만 뽑으세요.
조건마다 evidence에 원문의 연속된 글자를 그대로 복사하세요. keyword에도 그 안에서
해당 조건을 표현한 말만 복사하세요. 조사는 떼도 됩니다. 명백한 오타만 최소한으로 고치세요.
단어 하나로 의미가 달라지면 의미가 통하는 구절을 그대로 쓰세요.
원문에 없는 개념, 빈칸을 채우는 기본값, 무관하다고 한 조건, 부정·과거·인용·남의 이야기,
제목이나 가사 속 단어는 제외하세요. 실제 청취 활동과 분위기 요청을 구분하세요.
조건이 없으면 빈 배열입니다. 단순한 수식어로 새 조건을 만들지 마세요."""
EVIDENCE_ITEM = {"type": "object", "additionalProperties": False, "required": ["evidence", "keyword"],
                 "properties": {"evidence": {"type": "string"}, "keyword": {"type": "string"}}}
TITLE_AWARE_EXTRACT = """음악 추천 요청에서 같은 단어라도 문장에서 쓰인 용도를 먼저 구분하세요.
title은 곡명으로 찾는 글자나 이름입니다. 따옴표 유무와 관계없이 제목에 들어갈 말, 제목 전체,
시작·끝 글자, 이전에 들은 트랙의 이름은 title입니다. 검색하려는 이름 전체를 한 항목으로 복사하세요.
intent는 이번에 실제로 들을 상황 또는 원하는 음악의 성격입니다. 원문의 해당 표현을 그대로 쓰세요.
시간과 활동이 모두 요구되면 두 항목에 각각 짧은 keyword를 쓰고 같은 evidence를 공유해도 됩니다.
예: '제목에 바다가 있으면 좋겠고 달릴 때 틀 거야'에서 '바다'는 title, '달릴'은 intent입니다.
이름만 찾는 주문이면 intent는 0개입니다. 제목 속 장르·장소·시간을 intent로 다시 쓰지 마세요.
반대로 '제목은 상관없고'나 취향을 강조한 따옴표 자체는 제목 조건이 아닙니다.
같은 표현이 제목과 실제 상황에 각각 나오면 별개의 근거를 인용해 실제 상황은 살리세요.
evidence는 그 용도를 드러내는 원문의 연속된 구절이고 keyword는 그 안의 핵심 표현입니다.
부정, 남의 취향, 지난 일, 제목을 설명하는 말, 일반적인 '노래', 수량은 intent에서 제외하세요.
무엇을 들을지 명시하지 않은 조건에 다른 의미를 덧붙이지 마세요."""
SCOPED_ITEM = {**EVIDENCE_ITEM, "required": ["role", "evidence", "keyword"],
               "properties": {"role": {"type": "string", "enum": ["title", "intent"]},
                              **EVIDENCE_ITEM["properties"]}}
REQUEST_EXTRACT = """사용자가 지금 원하는 플레이리스트의 독립적인 조건을 하나씩 분리하세요.
각 evidence는 그 조건의 원문 연속 구절, keyword는 그 안에서 직접 인용한 핵심 단어입니다.
명백한 오타만 최소한으로 고칩니다. 같은 근거의 '피아노 연주곡'도 두 조건으로 나누세요.
intent에는 실제 청취 상황·시간·장소·계절·분위기·주제·장르·악기·연주 형태를 넣습니다.
title에는 명시적인 제목 검색 조건을, unsupported에는 그 밖의 적용 불가능한 요구를 넣습니다.
예: 특정 가사 문구, 발매 연도, 곡 길이, BPM 수치, 앨범 표지 색, 특정 가수만/제외 등 사실 확인이나 필터가 필요한 요구.
지원하는 장르라도 명시적으로 제외하라는 요청은 unsupported입니다. '상관없다'고 한 조건, 단순 배경 설명은 생략하세요.
다른 조건을 수식하는 말과 실제 선곡 조건을 구별하세요. 곡명이나 가사에만 등장한 단어는 intent가 아닙니다.
문장 끝에 장르만 단독으로 나와도 남은 요청의 핵심입니다. '출근할 때 들을 록'은 '출근'과 '록' 두 항목입니다.
'재즈랑 팝을 섞어 줘'는 재즈, 팝 두 intent입니다. 연결 표현과 재생 명령은 조건이 아닙니다.
'록은 빼고 차분한 발라드만'은 unsupported('록은 빼고'), intent('차분한'), intent('발라드')입니다.
현재 기분과 원하는 음악을 구분하세요. 기분이 가라앉았다는 말만으로 기분전환을 요청한 것은 아닙니다.
남의 취향과 내 요청을 비교하면 내 요청만 남기세요. 공부 같은 활동과 집중 같은 목적은 각각 추출하세요.
단독으로 쓰인 '곡', '음악', '노래', '추천', '플레이리스트'는 조건이 아닙니다.
'듣기 좋은', '듣고 싶은', '들을 만한 노래' 같은 일반 표현은 intent와 unsupported 모두에서 생략하세요.
단, '퇴근길에 들을 신나는 노래'에서 '퇴근길'과 '신나는'은 각각 독립된 intent입니다.
음악의 분위기를 나타내는 형용사는 일반 명사와 분리하여 원문 그대로 추출하세요.
title과 unsupported의 evidence에는 조건의 종류와 대상이 보이는 가장 짧은 원문 구절을 복사하세요.
수식받는 장르·분위기를 그 구절에 섞지 마세요. '제목에 바다가 들어간 재즈'는 title('제목에 바다가 들어간')과
intent('재즈')입니다. '가사에 재즈가 나오는 곡'은 unsupported 하나입니다. '3분 이내의 차분한 곡'은
unsupported('3분 이내')와 intent('차분한')입니다. '3분 동안 운동할 때'의 시간은 곡 길이 조건이 아닙니다."""
REQUEST_ITEM = {**SCOPED_ITEM, "properties": {**SCOPED_ITEM["properties"],
                "role": {"type": "string", "enum": ["intent", "title", "unsupported"]}}}
SPLIT_EXTRACT = EXTRACT + """
한 구절에 이번 선곡을 각각 제한하는 독립 조건이 여럿이면 각 조건에 항목 하나를 쓰세요.
같은 evidence를 여러 항목에 재사용해도 됩니다. keyword는 해당 조건만 나타내는 원문 속 가장 짧은 자립 표현입니다.
예: '피아노 연주곡을 부탁해'는 같은 근거 '피아노 연주곡'에서 '피아노'와 '연주곡' 두 항목입니다.
듣는 활동과 시간, 장르와 원하는 분위기도 각각 명시되면 같은 원칙으로 나누세요.
'비 오는 날', '스트레스 해소'처럼 합쳐야 하나의 뜻이 되는 말은 보존하세요.
분리 전에 조건 전체의 문맥을 확인하세요. 제목 인용이나 원하지 않는 조건은 일부 단어도 추출하지 마세요.
일반 명사 '곡', '음악', '느낌', 수량, 막연한 수식어를 별도 조건으로 추가하지 마세요."""


def label_key(text):
    return unicodedata.normalize("NFC", text.strip()).casefold()


LABEL_NAMES = {label_key(row["label"]): row["id"] for row in LABELS}
COMPOUND_TAGS = json.loads(DICTIONARY.read_text(encoding="utf-8")).get("compound_tags", {})


def alias_key(text):
    return re.sub(r"[\s_·]", "", label_key(text))


def _alias_index():
    """Label names, their reviewed source tags and compound tags, keyed without spaces."""
    index = {}
    for row in LABELS:
        for term in (row["label"], *row["source_tags"]):
            index.setdefault(alias_key(term), [row["id"]])
    for term, ids in COMPOUND_TAGS.items():
        index.setdefault(alias_key(term), list(ids))
    return index


ALIASES = _alias_index()
# Endings that the extractor copies with the condition ("운동할", "출근길에", "잔잔하게").
# Stripped one at a time and only kept when the remaining stem is itself a known alias.
_ENDING = re.compile(r"(?:하면서|하면|하며|하는|하고|하게|해서|할때|할|때|게|에서|에는|에|으로|로|을|를|은|는|"
                     r"이|가|의|도|중|용|길)$")


def alias_ids(keyword):
    key = alias_key(keyword)
    while key:
        for candidate in (key, key + "한"):
            if candidate in ALIASES:
                return ALIASES[candidate]
        stripped = _ENDING.sub("", key)
        if stripped == key:
            return []
        key = stripped
    return []


def _alias_pattern():
    terms = sorted((t for t in ALIASES if t), key=len, reverse=True)
    body = "|".join(r"\s*".join(map(re.escape, term)) for term in terms)
    return re.compile(rf"(?<![가-힣A-Za-z])(?:{body})", re.IGNORECASE)


ALIAS_TERM = _alias_pattern()
_PARTICLE_AFTER = re.compile(r"(?:$|[^가-힣]|[에은는이가의을를과와도엔로만])")
# The scan cannot tell whose taste or which time a word belongs to, so it stays off for these.
_SCAN_BLOCKERS = re.compile(r"말고|빼고|제외|싫|아닌|아니|상관\s*없|관계\s*없|[았었였]던|친구|엄마|아빠|"
                            r"남친|여친|남자\s*친구|여자\s*친구|제목|가사|곡명")


def scan_aliases(sentence, excluded_spans=()):
    """Deterministic fallback: dictionary terms written in the sentence itself."""
    if _SCAN_BLOCKERS.search(sentence):
        return []
    hits = []
    for found in ALIAS_TERM.finditer(sentence):
        term = alias_key(found.group())
        if len(term) == 1 and not _PARTICLE_AFTER.match(sentence, found.end()):
            continue  # "비" in "비행기", "밤" in "밤양갱"
        if any(lo <= found.start() and found.end() <= hi for lo, hi in excluded_spans):
            continue
        hits.append(dict(keyword=found.group().strip(), evidence=found.group().strip(), ids=ALIASES[term],
                         best=ALIASES[term][0], score=None, route="scan"))
    return hits
LABEL_TERM = re.compile("|".join(re.escape(r["label"]) for r in sorted(LABELS, key=lambda r: -len(r["label"]))),
                        re.IGNORECASE)
TIME_TERMS = "|".join(re.escape(r["label"]) for r in LABELS if r["dimension"] in {"시간대", "계절"})
ACTIVITY_TERMS = "|".join(re.escape(r["label"]) for r in LABELS if r["dimension"] == "활동")
TIMED_ACTIVITY = re.compile(rf"(?<!\w)({TIME_TERMS})에(?:는)?\s+({ACTIVITY_TERMS})(?:을|를)?\s*"
                            r"(?:할|갈|하는|가는)\s*때(?!문)")
# Only recover an explicitly requested mood at the end of a listening request.
# The narrow ending excludes quoted titles, negations and incidental mentions.
LISTENING_MOOD = re.compile(r"들을\s+(신나는|차분한|슬픈)\s*(?:노래|곡|음악)"
                           r"(?:를|을)?(?:\s*(?:추천해\s*줘|부탁해))?[.!?\s]*$")


def independent_terms(keyword):
    """Split only a complete sequence of display names, preserving multiword names."""
    if label_key(keyword) in LABEL_NAMES:
        return [keyword]
    terms = list(LABEL_TERM.finditer(keyword))
    if len(terms) < 2 or terms[0].start() != 0 or terms[-1].end() != len(keyword):
        return [keyword]
    gaps = (keyword[a.end():b.start()] for a, b in zip(terms, terms[1:]))
    if not all(re.fullmatch(r"(?:\s+|\s*[·,]\s*)", gap) for gap in gaps):
        return [keyword]
    return [term.group() for term in terms]


def locate(text, part):
    """The span of `text` that equals `part` apart from whitespace, copied from `text`."""
    if not part:
        return None
    if part in text:
        return part
    chars = [c for c in part if not c.isspace()]
    found = re.search(r"\s*".join(map(re.escape, chars)), text) if chars else None
    return found.group() if found else None


def ground_item(sentence, item):
    """Return (evidence, keyword) copied back from the sentence, or None if neither is in it.

    The extractor often changes spacing ("비오는 날" for "비 오는 날") or quotes a phrase that
    spans two clauses. Both used to be dropped; now the evidence is matched without spaces and,
    failing that, the keyword alone is used as its own evidence.
    """
    evidence = locate(sentence, item["evidence"].strip())
    keyword = item["keyword"].strip()
    if not keyword:
        return None
    if evidence is None:
        found = locate(sentence, keyword)
        return (found, found) if found else None
    inner = locate(evidence, keyword)
    if inner:
        return evidence, inner
    # Accept a small spelling correction only on the quoted expression itself.
    a, b = (unicodedata.normalize("NFD", x) for x in (evidence, keyword))
    if len(evidence) >= 2 and len(a) == len(b) and sum(x != y for x, y in zip(a, b)) <= 1:
        return evidence, keyword
    return evidence, evidence


def grounded_keyword(sentence, item):
    grounded = ground_item(sentence, item)
    return grounded and grounded[1]


_MUSIC_NOUN = r"(?:곡|노래|음악|플레이리스트|플리)(?:들)?(?:만|을|를|으로|로)?"
_LISTENING_PHRASE = r"(?:듣기\s*좋은|듣고\s*싶은|들을\s*만한|듣기|들을)"
_REQUEST_ENDING = r"(?:추천(?:해\s*(?:줘|주세요))?|부탁해(?:요)?)"
_FILLER_SUFFIX = re.compile(
    rf"(?<!\S)(?:{_LISTENING_PHRASE}(?:\s*{_MUSIC_NOUN})?|{_MUSIC_NOUN})"
    rf"(?:\s*{_REQUEST_ENDING})?$|(?<!\S){_REQUEST_ENDING}$"
)


def condition_text(text):
    return _FILLER_SUFFIX.sub("", text.strip().rstrip(".!?…").rstrip()).strip()


# Only the introductory preference belongs to someone else. Keep the user's
# own clauses, including repeated terms and explicit exclusions, intact.
_OTHER_PREFERENCE = re.compile(
    r"^\s*(?:내\s*|제\s*)?(?:친구|남자친구|여자친구|남친|여친|동생|언니|오빠|형|누나|엄마|아빠)"
    r"(?:은|는|이|가)\s*[^,.!?;]{1,48}?(?:좋아하|선호하|즐겨\s*듣)(?:는데|지만)"
    r"(?=[,\s]+(?:나는|난|저는|전|내가|제가)\s+\S)"
)


def visible_warnings(sentence, unsupported):
    intro = _OTHER_PREFERENCE.match(sentence)
    warnings = list(dict.fromkeys(unsupported))
    if not intro or re.search(r"제목|곡명|가사|제외|빼고|말고|BPM|\d", intro.group(), re.I):
        return warnings
    return [warning for warning in warnings
            if warning not in intro.group() or warning in sentence[intro.end():]]


# Repair only a complete, positive music request at the end of a sentence.
# A scan over the entire sentence can turn an exclusion or somebody else's
# preference into a request. Keep the normal model path for ambiguous contexts.
_GENRES = "|".join(re.escape(r["label"]) for r in LABELS if r["dimension"] == "장르")
_MOODS = "|".join(re.escape(r["label"]) for r in LABELS if r["dimension"] == "분위기")
_MOOD_TYPOS = {r["label"][:-1] + "느": r["label"] for r in LABELS
               if r["dimension"] == "분위기" and r["label"].endswith("는")}
_MOOD_WORD = "|".join([_MOODS, "잔잔한", *_MOOD_TYPOS])
_TARGET_TERM = re.compile(rf"{_MOOD_WORD}|{_GENRES}|피아노|연주곡")
_TARGET_NOUN = rf"(?:{_GENRES})(?:곡|음악)?|피아노\s*연주곡"
_TARGET = re.compile(
    rf"(?<!\w)(?:(?P<focus>집중)하기\s*좋은\s+)?"
    rf"(?P<music>(?:(?P<mood>{_MOOD_WORD})\s+)?"
    rf"(?:{_TARGET_NOUN})(?:\s*(?:이랑|랑|과|와|하고|[·,])\s*(?:{_TARGET_NOUN}))?)"
    rf"(?:만|을|를|이|가)?(?:\s*섞어(?:서)?)?"
    rf"(?:\s*(?:{_REQUEST_ENDING}|틀어\s*줘|들려\s*줘|듣고\s*싶어|좋아)(?:요)?)?"
    r"(?:\s*좀)?(?:\s*ㄱㄱ)?[.!?\s]*$"
)
_TARGET_BLOCKERS = re.compile(
    r"""제목|곡명|가사|이름|가수|앨범|["'‘’“”]|싫|원치|않는|없던|[았었였]던|안\s*(?:듣|좋아|틀)|들었[어지]|들은\s"""
)
_EXCLUDED_GENRE = re.compile(rf"(?<!\w)(?:{_GENRES})(?:곡)?(?:은|는|을|를)?\s*(?:빼고|말고|제외하고)\s*$")
_LOW_MOOD = re.compile(r"기분이?\s*(?:축\s*)?(?:처질|가라앉을|우울할)\s*때(?:\s*듣는|\s*들을)?")
_REQUEST_WORDS = re.compile(r"오늘은?|섞어서?|듣고\s*싶어(?:요)?|틀어\s*줘|ㄱㄱ")


def explicit_target(sentence):
    """Return literal terms, covered spans and any explicit genre exclusion."""
    target = _TARGET.search(sentence)
    if not target or _TARGET_BLOCKERS.search(sentence):
        return [], [], []
    intro = _OTHER_PREFERENCE.match(sentence)
    start = intro.end() if intro else 0
    exclusion = _EXCLUDED_GENRE.search(sentence, start, target.start())
    if _SCAN_BLOCKERS.search(sentence, start, exclusion.start() if exclusion else target.start()):
        return [], [], []
    spans = [target.span()]
    warnings = []
    if exclusion:
        spans.append(exclusion.span())
        warnings.append(exclusion.group().strip())
    if intro:
        spans.append(intro.span())
    if target["mood"]:
        # A low starting mood does not imply a request to raise it.
        spans.extend(m.span() for m in _LOW_MOOD.finditer(sentence, 0, target.start()))
    terms = [m.group() for m in _TARGET_TERM.finditer(target["music"])]
    if target["focus"]:
        terms.insert(0, target["focus"])
    matches = [dict(keyword=_MOOD_TYPOS.get(t, t), evidence=t) for t in terms]
    return matches, spans, warnings


def is_request_condition(match, sentence, excluded_spans):
    for occurrence in re.finditer(re.escape(match["evidence"].strip()), sentence):
        if not any(lo <= occurrence.start() and occurrence.end() <= hi for lo, hi in excluded_spans):
            return True
    return False


def keyword_model():
    return os.getenv("OPENAI_KEYWORD_MODEL") or "gpt-4o-mini-2024-07-18"


MASK = "[제외된 조건]"
# Network, permission and timeout errors still propagate; only a malformed answer is absorbed.
JUDGE_FORMAT_ERRORS = (ValueError, KeyError, IndexError, TypeError)


def mask_clauses(sentence, clauses):
    spans = sorted(m.span() for clause in set(filter(None, clauses))
                   for m in re.finditer(re.escape(clause), sentence))
    merged = []
    for lo, hi in spans:
        if merged and lo <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], hi)
        else:
            merged.append([lo, hi])
    for lo, hi in reversed(merged):
        sentence = sentence[:lo] + MASK + sentence[hi:]
    return sentence


def judge_failed(pending, trace, exc):
    skip_cache()  # never cache a degraded answer
    if trace is not None:
        trace["judge_error"] = type(exc).__name__
    return {keyword: set() for keyword in pending}


class EmbeddingUnavailable(RuntimeError):
    pass


class KeywordMatcher:
    def __init__(self):
        import torch
        from huggingface_hub import snapshot_download
        from huggingface_hub.errors import LocalEntryNotFoundError
        from transformers import AutoTokenizer, AutoModel

        torch.set_num_threads(4)
        try:
            source = snapshot_download(REPO, revision=REVISION, local_files_only=True)
        except LocalEntryNotFoundError:
            source = snapshot_download(REPO, revision=REVISION, token=False, allow_patterns=[
                "model.safetensors", "config.json", "tokenizer*.json", "special_tokens_map.json", "vocab.txt"])
        self.tokenizer = AutoTokenizer.from_pretrained(source, local_files_only=True)
        self.encoder = AutoModel.from_pretrained(source, local_files_only=True).to("cpu").eval()
        docs = [f"{r['label']} ({r['dimension']}). {r['definition']}. 관련 표현: {', '.join(r['source_tags'])}"
                for r in LABELS]
        self.vectors = torch.cat([self.encode(docs[i:i + 8]) for i in range(0, len(docs), 8)])

    def encode(self, texts):
        import torch
        with torch.inference_mode():
            tokens = self.tokenizer(texts, return_tensors="pt", padding=True, truncation=True, max_length=128)
            vectors = self.encoder(**tokens).last_hidden_state[:, 0]
            return torch.nn.functional.normalize(vectors, dim=1)

    def match(self, keyword):
        scores = self.vectors @ self.encode([keyword])[0]
        index = int(scores.argmax())
        return LABELS[index]["id"], float(scores[index])


_matcher = None
_lock = Lock()


def get_matcher():
    global _matcher
    with _lock:
        if _matcher is None:
            try:
                _matcher = KeywordMatcher()
            except (ImportError, OSError, RuntimeError) as exc:
                raise EmbeddingUnavailable("KoSimCSE를 불러오지 못했습니다. 백엔드 의존성과 모델 캐시를 확인하세요.") from exc
        return _matcher


def analyze_sentence(sentence, key, *, calls=None, trace=None, split_conditions=True, expand_prompt=False,
                     distinguish_titles=True, report_unsupported=False, choice_provider=None):
    instructions = SPLIT_EXTRACT if expand_prompt else EXTRACT
    schema = EVIDENCE_ITEM
    if distinguish_titles:
        instructions, schema = TITLE_AWARE_EXTRACT, SCOPED_ITEM
    if report_unsupported:
        instructions, schema = REQUEST_EXTRACT, REQUEST_ITEM
    with stage("keywords"):
        items = request_items(key, keyword_model(), instructions, sentence, "keywords", schema, calls)
    accepted = set()
    pending = []
    matches = []
    seen = set()
    discarded = []
    regrounded = []
    titles = []
    target, covered, unsupported = explicit_target(sentence) if report_unsupported else ([], [], [])
    listening_mood = LISTENING_MOOD.search(sentence) if report_unsupported else None
    for item in items:
        if not isinstance(item, dict) or not all(isinstance(item.get(k), str) for k in ("keyword", "evidence")):
            raise ValueError("잘못된 키워드 근거 형식")
        grounded = ground_item(sentence, item)
        if grounded is None:
            discarded.append(item)
            continue
        if grounded[0] != item["evidence"].strip():
            regrounded.append(dict(item, grounded=grounded[0]))
        # Downstream checks search the sentence for the evidence, so keep the sentence's own text.
        item = dict(item, evidence=grounded[0])
        evidence, keyword = grounded
        condition = condition_text(evidence)
        if not condition:
            continue
        if target and (not is_request_condition(item, sentence, covered)
                       or _REQUEST_WORDS.fullmatch(condition)):
            continue
        if item.get("role", "intent") == "intent":
            keyword = condition_text(keyword)
            if not keyword:
                continue
        if listening_mood and item.get("role") != "title":
            # The extractor can mark the whole phrase "신나는 노래" unsupported.
            # Only repair that literal listening construction, never metadata.
            phrase = sentence[listening_mood.start(1):].strip()
            evidence = item["evidence"].strip()
            if (evidence.startswith(listening_mood[1]) and phrase.startswith(evidence)
                    and not re.search(r"제목|가사|곡명|라는\s*말", sentence[:listening_mood.start()])):
                matches.append(dict(keyword=listening_mood[1], evidence=evidence))
                continue
        if report_unsupported and item.get("role") in {"title", "unsupported"}:
            unsupported.append(evidence if item["role"] == "title" else condition)
            if item["role"] == "title":
                titles.append(dict(keyword=keyword, evidence=item["evidence"]))
            continue
        if distinguish_titles:
            if item.get("role") == "title":
                titles.append(dict(keyword=keyword, evidence=item["evidence"]))
                continue
            if item.get("role") != "intent":
                raise ValueError("잘못된 키워드 용도")
        terms = independent_terms(keyword) if split_conditions else [keyword]
        if distinguish_titles:
            # A quoted title never reaches this point. Require the selected activity
            # and its time to belong to the same explicit listening construction.
            for phrase in TIMED_ACTIVITY.finditer(item["evidence"]):
                when, activity = phrase.groups()
                if activity in terms:
                    terms = [*terms, when]
                elif keyword == phrase.group():
                    terms = [when, activity]
        for term in terms:
            matches.append(dict(keyword=term, evidence=item["evidence"]))
    if report_unsupported:
        # A literal may also occur independently ("제목에 밤, 실제로 밤에 들을 곡").
        # Only keep an intent if its evidence occurs outside the excluded clauses.
        spans = [m.span() for clause in set(unsupported) for m in re.finditer(re.escape(clause), sentence)]
        mood = listening_mood
        if mood and not any(lo < mood.end(1) and mood.start(1) < hi for lo, hi in spans):
            matches.append(dict(keyword=mood[1], evidence=mood.group().strip()))
        matches = [m for m in matches if is_request_condition(m, sentence, spans)]
        matches.extend(target)
    unique_matches = []
    for match in matches:
        if match["keyword"] not in seen:
            unique_matches.append(match)
            seen.add(match["keyword"])
    matches = unique_matches
    for match in matches:
        keyword = match["keyword"]
        score = None
        route = "exact"
        label_id = LABEL_NAMES.get(label_key(keyword))
        ids = [label_id] if label_id else alias_ids(keyword)
        if label_id is None and ids:
            route = "alias"  # a reviewed source tag or compound tag, no model needed
        if not ids:
            with stage("model"):
                matcher = get_matcher()
            with stage("embedding"):
                label_id, score = matcher.match(keyword)
            ids = [label_id]
            route = "embedding" if score >= THRESHOLD else "pending"
        if route == "pending":
            pending.append(keyword)
        else:
            accepted.update(ids)
        match.update(best=ids[0], ids=ids, score=score, route=route)
    # Keep literal title and unsupported text out of the judge's context, but keep the rest of the
    # sentence: a bare keyword list left the judge without the situation it had to interpret.
    context = mask_clauses(sentence, [*unsupported, *(t["evidence"] for t in titles)])
    resolved = set()
    if pending and report_unsupported:
        # Never add a suggestions task when another intent is already valid
        # or when the judge sees a redacted context (e.g. a title).
        extra = {}
        if choice_provider and not (accepted or titles or unsupported):
            with stage("catalog"):
                extra = dict(options=choice_provider(), trace=trace)
        try:
            with stage("judge"):
                groups = classify_sentence(context, LABELS, key, pending=pending, calls=calls, by_keyword=True,
                                           **extra)
        except JUDGE_FORMAT_ERRORS as exc:
            # A malformed judge answer no longer discards the labels confirmed before it.
            groups = judge_failed(pending, trace, exc)
        for keyword, ids in groups.items():
            if ids:
                resolved.update(ids)
            else:
                unsupported.append(keyword)
    elif pending:
        try:
            resolved = classify_sentence(context, LABELS, key, pending=pending, calls=calls)
        except JUDGE_FORMAT_ERRORS as exc:
            judge_failed(pending, trace, exc)
    scanned = []
    if report_unsupported and not (accepted | resolved):
        # Nothing survived extraction, embedding and judging: fall back to dictionary terms
        # written in the sentence itself, outside the title and unsupported clauses.
        scanned = scan_aliases(sentence, spans)
        for hit in scanned:
            accepted.update(hit["ids"])
        unsupported = [u for u in unsupported if not any(h["keyword"] in u or u in h["keyword"] for h in scanned)]
    if trace is not None:
        trace.update(matches=matches, pending=pending, resolved=sorted(resolved), discarded=discarded,
                     regrounded=regrounded, scanned=scanned)
        if distinguish_titles:
            trace["titles"] = titles
        if report_unsupported:
            trace["unsupported"] = visible_warnings(sentence, unsupported)
    return accepted | resolved
