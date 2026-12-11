"""Opt-in substitutes for recognized labels without a song-level score."""

RULES = {
    "walk": ("어떤 산책인가요?", ("rest", "exercise", "commute")),
    "travel": ("여행 중 이동할 때 듣나요, 쉬면서 듣나요?", ("commute", "rest")),
    "sleep": ("잠들기 전 휴식이나 차분한 음악으로 추천할까요?", ("rest", "calm")),
    "read": ("책에 집중하기 좋은 음악으로 추천할까요?", ("focus",)),
    "sentimental": ("잔잔한 감성과 먹먹한 감성 중 어느 쪽을 원하세요?", ("calm", "sad")),
    "flutter": ("들뜨는 설렘인가요, 조용히 두근거리는 느낌인가요?", ("energetic", "calm")),
    "dreamy": ("몽환적인 느낌을 대신해 어떤 장르로 들어볼까요?", ("new_age", "electronic")),
    "refreshing": ("경쾌한 느낌과 맑고 잔잔한 느낌 중 어느 쪽인가요?", ("energetic", "calm")),
    "warm": ("포근하게 쉬는 느낌으로 추천할까요?", ("rest", "calm")),
    "relaxed": ("쉬는 상황과 차분한 소리 중 어느 쪽을 원하세요?", ("rest", "calm")),
    "uplift": ("기분을 끌어올리고 싶나요, 잠깐 쉬고 싶나요?", ("energetic", "rest")),
    "comfort": ("편히 쉬거나 마음을 가라앉히는 음악을 들어볼까요?", ("rest", "calm")),
    "stress_relief": ("신나게 풀고 싶나요, 차분히 진정하고 싶나요?", ("energetic", "calm")),
    "love": ("사랑을 다룬 가사는 확인하기 어려워요. 장르로 골라볼까요?", ("ballad", "rnb")),
    "breakup": ("이별 가사는 확인하기 어려워요. 먹먹한 느낌과 후련한 느낌 중 어느 쪽인가요?", ("sad", "energetic")),
    "nostalgia": ("잔잔하게 추억하고 싶나요, 즐거웠던 순간을 떠올리고 싶나요?", ("calm", "energetic")),
    "morning": ("활기찬 아침과 조용한 아침 중 어느 쪽인가요?", ("energetic", "calm")),
    "afternoon": ("집중하는 오후인가요, 쉬는 오후인가요?", ("focus", "rest")),
    "evening": ("이동하는 저녁인가요, 하루를 마무리하며 쉬고 있나요?", ("commute", "rest")),
    "night": ("조용한 밤과 활기찬 밤 중 어느 쪽인가요?", ("calm", "energetic")),
    "dawn": ("쉬려는 새벽인가요, 집중하려는 새벽인가요?", ("rest", "focus")),
    "spring": ("경쾌한 봄과 잔잔한 봄 중 어느 쪽인가요?", ("energetic", "calm")),
    "summer": ("활기찬 여름과 느긋한 휴양지 중 어떤 느낌인가요?", ("energetic", "rest")),
    "autumn": ("담담한 가을과 쓸쓸한 가을 중 어느 쪽인가요?", ("calm", "sad")),
    "winter": ("고요한 겨울과 들뜬 연말 중 어떤 느낌인가요?", ("calm", "energetic")),
    "rain": ("잔잔한 느낌으로 들을까요, 실내에서 집중할 음악을 찾으세요?", ("calm", "focus")),
    "cafe": ("카페에서 집중할 음악, 쉬는 음악, 틀어 둘 재즈 중 무엇을 원하세요?", ("focus", "rest", "jazz")),
    "store": ("매장에서 틀 음악을 장르나 분위기로 골라볼까요?", ("pop", "jazz", "calm")),
    "piano": ("피아노 연주 여부는 확인하기 어려워요. 장르로 대신 골라볼까요?", ("classical", "jazz", "new_age")),
    "instrumental": ("보컬이 없는 곡만 고르기는 어려워요. 그래도 장르로 추천할까요?", ("new_age", "classical", "jazz")),
    "acoustic": ("어쿠스틱 편성 여부는 확인하기 어려워요. 장르로 대신 골라볼까요?", ("indie", "ballad")),
}

WALK_CHOICES = {"rest": "여유롭게 걷기 · 휴식", "exercise": "운동 삼아 걷기 · 운동", "commute": "걸어서 이동 · 이동"}


def replacement_groups(ids, catalog):
    available = {row["id"]: row for row in catalog if row["applicable"]}
    explicit_mood = any(available[key]["dimension"] == "분위기" for key in ids if key in available)
    groups = []
    for row in catalog:
        key = row["id"]
        if key not in ids or key in available or key not in RULES:
            continue
        question, targets = RULES[key]
        options = []
        for target in targets:
            if target not in available or target in ids:
                continue
            option = available[target]
            if explicit_mood and option["dimension"] == "분위기":
                continue
            options.append({"id": target, "label": option["label"],
                            "caption": WALK_CHOICES[target] if key == "walk" else option["label"]})
        groups.append({"id": key, "label": row["label"], "question": question, "options": options})
    return groups
