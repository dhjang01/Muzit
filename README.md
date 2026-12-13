<p align="center">
  <a href="https://muzit.duckdns.org/recommend"><img src="docs/images/hero.png" width="100%" alt="Muzit 뮤짓 · Music + Fit · 지금 내 기분에 맞는 플레이리스트"></a>
</p>

<p align="center">
  <a href="https://muzit.duckdns.org/recommend"><img src="docs/images/open.png" width="146" alt="뮤짓 바로 써보기"></a>&nbsp;&nbsp;<a href="https://github.com/dhjang01/Muzit/archive/refs/heads/main.zip"><img src="docs/images/zip.png" width="146" alt="최신 소스 코드 ZIP 다운로드"></a>
</p>

<p align="center">
  <strong>“오늘은 집에서 쉴래. 차분한 노래 좀 골라줘.”</strong><br>
  뮤짓에 지금 기분을 한 문장으로 적어 보세요.<br>
  마음에 드는 곡은 핀으로 고정하고, 나머지만 다시 추천받을 수 있어요.
</p>

<p align="center">
  <a href="#첫-플레이리스트-만들기">사용법</a> &nbsp; · &nbsp;
  <a href="#내-컴퓨터에서-실행하기">로컬 실행</a> &nbsp; · &nbsp;
  <a href="#추천-원리">추천 원리</a>
</p>

## 첫 플레이리스트 만들기

**로그인 없이** [노래 추천 받기](https://muzit.duckdns.org/recommend)에서 `#휴식`과 `#차분한`을 고르고 **추천받기**를 눌러 보세요. 추천받은 10곡 중 첫 곡을 고정하고 내 리포트까지 확인해 봤어요.

<p align="center">
  <img src="docs/images/tags.png" width="31%" alt="휴식과 차분한 태그를 선택하고 곡 수를 10곡으로 설정한 화면">&nbsp;
  <img src="docs/images/playlist.png" width="31%" alt="곡마다 추천 이유와 점수가 표시된 목록에서 첫 곡을 핀으로 고정한 화면">&nbsp;
  <img src="docs/images/report.png" width="31%" alt="추천 내역으로 만든 감성 힐링 리스너 리포트의 앨범 표지">
</p>

- **문장으로 시작하기** · “운동할 때 듣기 좋은 신나는 힙합”처럼 입력하고 Enter를 눌러 보세요. AI가 찾은 태그를 빼거나 **전체 라벨 더보기**에서 원하는 조건을 더할 수 있어요.
- **좋은 곡만 남기기** · 곡마다 추천 이유를 확인하세요. 핀을 누른 뒤 **결과 재생성**을 선택하면 고정한 곡은 그대로 남아요.
- **YouTube에 저장하기** · Google 계정을 연결하고 **플레이리스트 생성**을 눌러요. 곡마다 원하는 영상을 확인한 뒤 **YouTube에 저장**을 선택하세요.

### 내 취향을 더 잘 반영하려면

**취향 입력**에서 좋아하는 가수나 노래를 검색해 저장하세요. 다음 추천부터는 고른 태그와 내 취향을 함께 반영해요.

저장한 목록에서는 **곡 자체가 마음에 들지 않을 때**와 **지금 상황에만 어울리지 않을 때**를 구분해서 평가할 수 있어요. **리포트**에서 앨범 표지를 누르면 자주 고른 분위기와 아티스트도 확인할 수 있어요.

## 내 컴퓨터에서 실행하기

[Docker Compose](https://docs.docker.com/compose/install/)를 준비하세요. 직접 태그를 골라 추천받는 데는 API 키가 필요 없어요.

1. [소스 코드 ZIP](https://github.com/dhjang01/Muzit/archive/refs/heads/main.zip)을 받아 압축을 풀고 `compose.yaml`이 있는 폴더를 여세요.
2. 같은 폴더에 `.env` 파일을 만들고, 아래 값을 본인만의 새 비밀번호로 바꾸세요.

   ```dotenv
   TEAM5_DB_PASSWORD=your_new_password
   ```

3. 해당 폴더에서 실행하세요.

   ```sh
   docker compose up -d --build
   ```

4. [localhost:8501/recommend](http://localhost:8501/recommend)에서 시작하세요. 처음 실행할 때는 이미지와 패키지를 내려받는 데 시간이 걸려요.

<details>
<summary><strong>AI 문장 분석과 YouTube 연동 켜기</strong></summary>

필요한 기능만 설정하세요. 아래 환경 변수는 모두 `compose.yaml` 옆의 `.env`에 추가해요.

| 기능 | 준비할 항목 |
| --- | --- |
| AI 문장 분석 | `OPENAI_API_KEY`에 본인의 OpenAI API 키를 입력하세요. 처음에는 KoSimCSE 모델도 내려받아요. |
| YouTube 영상 미리보기 | YouTube Data API v3를 활성화한 프로젝트의 API 키를 `YOUTUBE_API_KEY`에 입력하세요. |
| Google 로그인과 내 YouTube 계정에 저장 | 같은 프로젝트의 웹 애플리케이션용 OAuth 클라이언트 파일을 `deploy-oauth/client_secret.json`에 두세요. 승인된 리디렉션 URI는 `http://localhost:8000/auth/youtube/callback`이에요. |

설정 후 `docker compose up -d`로 변경을 적용하세요. API 사용량은 각 키의 프로젝트에 집계돼요. `.env`와 OAuth 파일은 공유하거나 저장소에 올리지 마세요.

</details>

<details>
<summary><strong>실행 상태 확인과 종료</strong></summary>

- `docker compose ps`로 실행 상태를 확인하세요.
- 화면이 열리지 않으면 `docker compose logs --tail=60 backend`로 백엔드 시작 로그를 확인하세요.
- `docker compose down`으로 종료하면 로컬 데이터는 Docker 볼륨에 남아요.

</details>

## 추천 원리

뮤짓은 **문장에서 조건을 찾고, 그 조건에 맞는 곡을 골라요.** 먼저 문장에서 상황과 분위기 같은 조건을 뽑고, 라벨 사전과 한국어 임베딩 모델 KoSimCSE로 연결해요. 이때 판단하기 어려운 표현이 있으면 LLM이 다시 검토해요.

그다음 멜론 플레이리스트 데이터에서 집계한 곡별 점수에 취향과 피드백을 반영해 추천 순서를 정해요. 적용할 수 없는 조건은 화면에 표시하고, 사용자가 다른 태그를 고르거나 남은 조건으로 계속할 수 있게 해요.

[라벨 매칭 실험](docs/LLM_performance_experiments.md) · [추천 코드](backend/services/team_recommender.py) · [Docker 구성](compose.yaml)

<details>
<summary><strong>만든 사람들과 프로젝트 기록</strong></summary>

| 만든 사람 | 담당 |
| --- | --- |
| [오서영](https://github.com/00-young) | 추천 알고리즘, 라벨 매칭 개선 |
| [이영지](https://github.com/dldudwl0813) | 화면 디자인과 프론트엔드, 데이터 전처리 |
| [임현준](https://github.com/gdboy1212) | 취향 설문과 개인화 |
| [장동현](https://github.com/dhjang01) | 자연어 분석, YouTube 연동, 서버와 배포 |
| [조윤성](https://github.com/tripyle) | 플레이리스트 평가와 피드백 반영 |

[프로젝트 문서](docs/README.md) · [개발 기록](docs/progress.md) · [발표 자료](docs/submissions.md) · [팀 Notion](https://app.notion.com/p/40497d29df4a80b29656cbea285f91c4)

</details>
