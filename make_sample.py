import json
import random
import re
import pandas as pd
from pathlib import Path
from collections import defaultdict, Counter

### 점수 있는 곡만 c랑 n 설정
# ==========================================
# 1. 파일 경로 및 실행 설정
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

TRAIN_PATH = BASE_DIR / "../data/train.json"
SONG_META_PATH = BASE_DIR / "../data/song_meta.json"
GENRE_PATH = BASE_DIR / "../data/genre_gn_all.json"

# 출력 및 필터링 설정
TOTAL_SONGS = None  # 출력할 곡 개수 (None이면 전체 곡)
MIN_PLAYLIST_COUNT = 3

# TOTAL_SONGS 샘플링 방식
#   "random": 조건을 통과한 곡 중 무작위 (RANDOM_SEED 고정 -> 재현 가능)
#   "top"   : 가장 높은 분류 점수 기준 상위 곡
#   "first" : song_meta 순서상 앞쪽 곡 (기존 방식)
SAMPLE_MODE = "random"
RANDOM_SEED = 42

OUTPUT_FILENAME = "sample_final.json"

OUTPUT_PATH = BASE_DIR / "../sample" / OUTPUT_FILENAME


# ==========================================
# 2. 태그맵 직접 정의
# ==========================================


TAG_MAP = {
    # ---- 상황(ACTIVITY) ----

    # 집중 (공부/작업)
    # 카페
    "집중": [
        "집중", "공부", "독서", "작업", "일할때",
        "공부할때", "책읽을때", "집중력", "사무실", "업무",
        "과제", "작업할때", "공부할_때", "공부할때듣는음악",
        "집중이잘되는음악", "작업실", "시험", "수능",
        "시험기간", "도서관", "백색소음", "ASMR",
        "생각", "명상", "노동요", "수험생", "독서실",
        "독서할때", "스터디", "코딩", "공부하며듣는",
        "공부하며", "공부할", "공부할_때_듣는_음악",
        "공부할때듣기좋은", "공부할때듣기좋은노래",
        "공부할때좋은음악", "공부음악", "공부하기좋은음악",
        "시험공부", "영어공부", "독서에어울리는",
        "일할때듣기좋은노래", "작업하면서", "작업용",
        "작업음악", "집중력향상", "카페", "까페",
        
        
    ],

    # 운동 + 외출
    "운동": [
        "운동", "헬스", "운동할때", "요가", "헬스장",
        "조깅", "달리기", "러닝", "런닝", "웨이트",
        "피트니스", "필라테스", "러닝머신",
        "운동할때듣는음악", "스트레칭", "헬스음악",
        "요가음악", "운동할때듣는", "운동하기",
        "운동음악", "workout", "running",
        "웨이트트레이닝", "걷기운동", "근력운동",
        "Fitness", "조깅노래", "조깅할때",
        "산악달리기", "런닝머신뛸때",
        "런닝머신_뛰면서_듣기좋은", "러닝음악",
        "복근운동", "다이어트복싱",
        "자전거타며듣기좋은", "하체운동",
        "운동하면서", "운동중에", "운동하면서듣는노래",
        "운동할때듣기좋은노래", "헬스장에서운동할때",
        "헬스할때", "맨몸운동", "코어운동",
        "인터벌러닝", "줌바댄스", "근육운동",
        "에어로빅", "복싱", "스피닝댄스",
        "힙업운동", "운동용", "운동할때신나는음악",
        "산책", "걷기", "걸을때", "산책할때",
    ],

    # 휴식 (잠/수면)
    "휴식": [
        "휴식", "잠들기전", "숙면", "불면증", "자장가",
        "잠", "침대", "꿀잠", "낮잠", "수면",
        "잠잘때", "잠안올때", "쉼", "잠들기전에",
        "잠못드는밤", "잠자기전", "잠들기전에듣는노래",
        "잠이안올때", "휴식이필요할때", "휴식이_필요할때",
        "수면음악", "낮잠잘때듣는", "잠오는", "잠올때",
        "쉬고싶을때", "취침", "잠이솔솔",
        "잠자기전에", "숙면을위한클래식", "수면송",
        "수면유도", "잠들면서", "휴식할", "쉼이필요할때",
        "휴식시간", "휴식시간에듣는클래식",
        "편안한휴식을위한음악", "휴식음악", "휴식송",
        "휴식즐기기", "그냥틀어놓고_쉬고싶을때",
        "쉬고싶은날", "쉬는시간", "쉬는날", "쉬자",
        "느긋하게쉬며듣는", "힐링", "불면", "졸음", "잘자요",
        "수면제","잘때", "자기전에_듣기좋은_노래", "자기전",
        "자기전에듣기좋은노래","이불속에서듣는"
    ],

    # 이동 (출퇴근/드라이브)
    "이동": [
        "퇴근길", "출근길", "퇴근", "출근", "출퇴근",
        "출퇴근길", "등교길", "등교", "하교길", "하교",
        "출근길에", "출근길퇴근길", "퇴근버스",
        "퇴근할때", "출퇴근길에", "등하교", "통학",
        "통근", "등굣길", "하굣길", "드라이브",
        "운전", "운전할때", "차안에서", "차안",
        "드라이브음악", "드라이브할때", "밤드라이브",
        "드라이브뮤직", "드라이브할때신나는노래",
        "드라이브할때듣는노래", "드라이브할때신나는",
        "드라이브송", "운전중", "졸음운전예방",
        "버스", "지하철", "기차", "버스안에서",
        "버스에서", "버스안", "지하철탈때",
        "버스_지하철", "대중교통", "고속버스",
        "버스창가", "비행기", "비행기에서",
        "비행기안", "택시", "출퇴근시간에",
        "등교or출근", "퇴근송", "출근송",
        "차에서듣는음악", "차안에서듣기좋은노래",
        "귀가","집에가는길"
    ],

    # ---- 분위기(MOOD) ----

    # 차분한 / 편안한
    "차분한": [
        "잔잔한", "편안한", "차분한", "잔잔",
        "조용한", "고요", "나른한", "포근한",
        "따뜻한", "평화로운", "고요한", "편안함",
        "차분함", "잔잔한노래", "편안한음악",
        "차분한음악", "마음이편해지는", "차분",
        "마음을가라앉히는", "여유", "안정",
        "부드러운_잔잔한", "평온",
        "마음이편안해지는","부드러운","잔잔하게","조용한노래"
    ],

    # 신나는 / 행복
    # 기분업, 에너지, 밝은
    "신나는": [
        "신나는", "신나는노래", "신나는음악", "신나는곡", "신나는_음악",
        "신남", "신나", "신나게", "행복", "활력", "신난다","신나고",
        "행복한", "행복해", "즐거운", "즐거움","흥얼흥얼",
        "흥겨운", "경쾌한", "상쾌한", "기분좋은","흥겨움", "경쾌",
        "기분좋아지는", "활기찬", "들썩들썩","둠칫둠칫",
        "텐션업", "발랄한", "상큼한", "흥", "파워풀","흥부자",
        "흥폭발","기분업","에너지", "밝은","발랄", "기쁨",
        "신남주의","분위기up", "에너지충전","유쾌한"
    ],

    # 슬픈 / 우울
    # 이별, 위로, 그리움, 이별노래, 아픔, 지친, 토닥토닥
    "슬픈": [
        "슬픈", "슬픔", "슬픈노래", "슬픈음악","슬플때",
        "우울", "우울할때", "우울한", "우울한날", "우울하고",
        "우울함", "우울한노래", "외로움", "외로운",
        "쓸쓸", "쓸쓸한", "쓸쓸함", "쓸쓸할때","쓸쓸하고","쓸쓸하게",
        "눈물", "눈물나는", "눈물나는노래",
        "애절한", "애절", "울적", "울적한",
        "먹먹한", "서글픈", "공허함", "이별", "위로", "그리움","이별노래",
        "아픔","지친", "토닥토닥", "울고싶을때", "위로가필요할때",
        "외로울때","상처", "슬픈가사", "울적할때",
        "위로가_필요할_때", "눈물주의"
    ],
}


# 상황 / 분위기 분류
ACTIVITY_LABELS = [
    # "외출", 
    "집중", "운동", "휴식", "이동"
]

MOOD_LABELS = [
    "차분한", "신나는", "슬픈"
]

ALL_LABELS = ACTIVITY_LABELS + MOOD_LABELS


# 라벨 목록과 TAG_MAP 일치 여부 확인
assert set(ALL_LABELS) == set(TAG_MAP), (
    f"라벨 불일치: {set(ALL_LABELS) ^ set(TAG_MAP)}"
)


# ==========================================
# 3. 태그 정규화 및 분류
# ==========================================

def normalize_tag(tag):
    """
    공백 및 밑줄 제거, 소문자 변환
    예: '공부할_때' -> '공부할때'
        'Party' -> 'party'
    """
    return re.sub(r"[\s_]+", "", str(tag)).lower()


# 정확 일치 태그 사전 생성
exact_map = defaultdict(set)

for label, tags in TAG_MAP.items():
    for tag in tags:
        exact_map[normalize_tag(tag)].add(label)


# 태그 하나가 속하는 분류 집합 반환
_tag_cache = {}

def tag_to_label_set(tag):
    """
    TAG_MAP에 등록된 태그와 정확히 일치하는 경우에만 분류
    """
    if tag in _tag_cache:
        return _tag_cache[tag]

    normalized_tag = normalize_tag(tag)

    result = exact_map.get(normalized_tag, set())

    _tag_cache[tag] = result

    return result


# ==========================================
# 4. JSON 데이터 불러오기
# ==========================================

def load_json(path):
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


train_data = load_json(TRAIN_PATH)
song_meta = load_json(SONG_META_PATH)
genre_data = load_json(GENRE_PATH)




# ==========================================
# 5. 플레이리스트별 태그 정보 집계
# ==========================================

# 곡별 플레이리스트 등장 기록
song_playlists = defaultdict(set)

# 곡별 분류 태그 등장 플레이리스트 기록
song_label_playlists = defaultdict(
    lambda: defaultdict(set)
)

# 분류별 태그가 등장한 플레이리스트 기록
label_playlists = defaultdict(set)


for playlist in train_data:

    playlist_id = playlist["id"]
    songs = set(playlist["songs"])
    tags = set(playlist["tags"])

    # 플레이리스트 태그를 분류명으로 변환
    labels = set()

    for tag in tags:
        labels.update(tag_to_label_set(tag))

    # 곡별 플레이리스트 및 분류 정보 기록
    for song_id in songs:

        song_playlists[song_id].add(playlist_id)

        for label in labels:
            song_label_playlists[song_id][label].add(playlist_id)

    # 분류별 플레이리스트 수 기록
    for label in labels:
        label_playlists[label].add(playlist_id)


# ==========================================
# 6. 상황 및 분위기 점수 계산
# ==========================================

score_data = {
    label: {}
    for label in ALL_LABELS
}

MIN_LABEL_COUNT = 3
SMOOTHING = 20

for label in ALL_LABELS:

    # 전체 플레이리스트 중 해당 분류가 등장한 비율
    base_rate = (
        len(label_playlists[label]) / len(train_data)
        if train_data else 0
    )

    for song_id, playlists in song_playlists.items():

        # 해당 곡의 전체 플레이리스트 수
        n = len(playlists)

        # 해당 곡과 분류 태그가 함께 등장한 플레이리스트 수
        c = len(
            song_label_playlists.get(song_id, {}).get(label, set())
        )

        # 최소 데이터 조건
        if n < MIN_PLAYLIST_COUNT or c < MIN_LABEL_COUNT:
            continue

        # 스무딩 적용
        smoothed_score = (
            c + SMOOTHING * base_rate
        ) / (
            n + SMOOTHING
        )

        score_data[label][song_id] = smoothed_score


# ==========================================
# 7. 점수를 0~100으로 변환
# ==========================================

final_scores = {
    label: {}
    for label in ALL_LABELS
}

for label in ALL_LABELS:

    scores = score_data[label]

    if not scores:
        continue

    score_series = pd.Series(scores)

    # 분류별 상대적 순위 백분위 계산
    ranks = score_series.rank(
        method="average",
        pct=True
    )

    for song_id, rank in ranks.items():
        final_scores[label][song_id] = round(rank * 100)


# ==========================================
# 8. 장르 코드 -> 장르명 변환
# ==========================================

def get_genres(song):

    genre_codes = song.get("song_gn_gnr_basket", [])

    return [
        genre_data[code]
        for code in genre_codes
        if code in genre_data
    ]


# ==========================================
# 9. 최종 JSON 생성
# ==========================================

final_data = []

for song in song_meta:

    song_id = song["id"]

    playlist_count = len(
        song_playlists.get(song_id, set())
    )

    # 1. 최소 플레이리스트 수 미달 제외
    if playlist_count < MIN_PLAYLIST_COUNT:
        continue

    activity_scores = {
        label: final_scores[label].get(song_id)
        for label in ACTIVITY_LABELS
    }

    mood_scores = {
        label: final_scores[label].get(song_id)
        for label in MOOD_LABELS
    }

    # 2. 모든 점수가 null인 곡 제외
    all_scores = (
        list(activity_scores.values())
        + list(mood_scores.values())
    )

    if all(score is None for score in all_scores):
        continue

    # 3. 조건 통과한 곡만 추가
    record = {
        "song_id": song_id,
        "title": song.get("song_name"),
        "artist": song.get("artist_name_basket", []),
        "genre": get_genres(song),
        "activity_scores": activity_scores,
        "mood_scores": mood_scores,
        "duration_sec": None,
        "playlist_count": playlist_count
    }

    final_data.append(record)


# ==========================================
# 9-2. 샘플 곡 개수 제한
# ==========================================

def best_score(record):
    scores = [
        s
        for s in (
            list(record["activity_scores"].values())
            + list(record["mood_scores"].values())
        )
        if s is not None
    ]
    return max(scores) if scores else 0


total_passed = len(final_data)

if TOTAL_SONGS is not None and total_passed > TOTAL_SONGS:

    if SAMPLE_MODE == "random":
        rng = random.Random(RANDOM_SEED)
        final_data = rng.sample(final_data, TOTAL_SONGS)

    elif SAMPLE_MODE == "top":
        final_data = sorted(
            final_data,
            key=lambda r: (best_score(r), r["playlist_count"]),
            reverse=True
        )[:TOTAL_SONGS]

    else:  # "first"
        final_data = final_data[:TOTAL_SONGS]


# ==========================================
# 10. JSON 파일 저장
# ==========================================

with open(OUTPUT_PATH, "w", encoding="utf-8") as f:

    json.dump(
        final_data,
        f,
        ensure_ascii=False,
        indent=2
    )


# ==========================================
# 11. 결과 확인
# ==========================================

print("===== JSON 생성 완료 =====")

print(f"조건 통과 곡 수: {total_passed:,}곡")
print(f"저장한 곡 수: {len(final_data):,}곡 (샘플 방식: {SAMPLE_MODE})")
print(f"전체 플레이리스트 수: {len(train_data):,}개")
print(f"저장 경로: {OUTPUT_PATH.resolve()}")

# 분류별 매칭 현황 (라벨이 너무 적거나 많은지 확인용)
print("\n===== 분류별 현황 =====")
print(f"{'분류':<8}{'매칭 플레이리스트':>16}{'점수 생성 곡':>14}")

for label in ALL_LABELS:
    print(
        f"{label:<8}"
        f"{len(label_playlists[label]):>16,}"
        f"{len(final_scores[label]):>14,}"
    )
    
    
    

# 선택된 곡의 장르(대분류)별 곡 수
# - 곡 하나가 여러 장르를 가지면 각 장르에 한 번씩 집계되므로 비율 합은 100%를 넘을 수 있음
genre_counter = Counter()
no_genre_count = 0

for record in final_data:

    genres = set(record["genre"])

    if not genres:
        no_genre_count += 1
        continue

    for genre in genres:
        genre_counter[genre] += 1

print(f"\n===== 장르 대분류별 곡 수 (선택된 {len(final_data):,}곡 기준) =====")
print(f"{'장르':<14}{'곡 수':>8}{'비율':>10}")

for genre, count in genre_counter.most_common():
    ratio = count / len(final_data) * 100 if final_data else 0
    print(f"{genre:<14}{count:>8,}{ratio:>9.1f}%")

if no_genre_count:
    print(f"{'(장르 정보 없음)':<14}{no_genre_count:>8,}")



    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    
    