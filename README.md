# Team5 Music Assistant

P-실무프로젝트 · SW 1분반 5조

사용자의 취향과 현재 상황을 함께 반영하는 플레이리스트 추천 웹앱입니다.


## 바로가기

- [Notion 프로젝트 홈](https://app.notion.com/p/40497d29df4a80b29656cbea285f91c4)
- [프로젝트 문서 안내](docs/README.md)
- [평가 기준과 일정](docs/evaluation.md)
- [설계 및 개발 범위](docs/design.md)
- [데이터와 실험 기록](docs/experiments.md)
- [회의·멘토링·기여 기록](docs/progress.md)
- [사전·최종 제출물](docs/submissions.md)

## 사전평가 확정 자료 · 2026-10-25

- [과제계획서 Word](SW-1분반-5조_과제계획서.docx)
- [발표자료 PPTX](SW-1분반-5조_발표자료.pptx) · [발표자료 PDF](SW-1분반-5조_발표자료.pdf)
- [발표 영상](https://youtu.be/qAjbnr0bYdw) · 일부 공개, 7분 37초
- [YouTube 링크 TXT](SW-1분반-5조_유튜브링크.txt)

제출용 ZIP은 위 네 파일로 구성합니다. 사이버캠퍼스 제출은 팀장 1명이 별도로 진행합니다.

## 핵심 흐름

취향 파악 → 상황 입력 → 추천 → 피드백 수정 → 플랫폼 저장

최소 목표는 한 플랫폼에서 전체 흐름을 완성하는 것입니다. 상황 라벨 구축과 취향 기준선 대비 비교 평가를 핵심으로 합니다. 적응형 질문, 분위기 흐름에 따른 순서 설계, 두 번째 플랫폼은 우선순위와 검증 결과에 따라 확장합니다.

## 팀과 역할

| 이름 | GitHub | 임시 역할 |
| --- | --- | --- |
| 오서영 | [00-young](https://github.com/00-young) | 화면·사용자 경험 |
| 이영지 | [dldudwl0813](https://github.com/dldudwl0813) | 서버·데이터 관리 |
| 임현준 | [gdboy1212](https://github.com/gdboy1212) | 데이터 정제·상황 라벨 구축 |
| 장동현 | [dhjang01](https://github.com/dhjang01) | 플랫폼 연동·통합 검증 |
| 조윤성 | [tripyle](https://github.com/tripyle) | 추천 알고리즘·성능 평가 |

과제계획서 기준 임시 배분이며, 팀 협의 후 추후 조정 예정입니다.

## 개발 구조 초안

예정된 개발 디렉터리 구성입니다. 기술 문서는 `docs/`에서 관리합니다.

```text
frontend/       # 설문·상황 입력·추천·피드백 화면
backend/        # API·설정 저장·플랫폼 인증 및 저장
recommendation/ # 라벨 처리·기준선·상황 반영 추천
tests/          # 단위·통합·실패 시나리오 테스트
docs/           # 설계·실험·협업·제출물 안내
```

기술 후보: React/TypeScript, FastAPI, SQLite, Python/pandas/scikit-learn. 버전과 실행 명령은 구현 후 기록합니다.

## 협업과 공개 준비

- 작업 전 Issue에 목적·완료 조건을 적고, 기능별 브랜치에서 작업한 뒤 PR로 변경과 검증 결과를 남깁니다.
- `.env`, 인증 키·토큰, 음원, 데이터셋 원본, 사용자 개인정보는 커밋하지 않습니다.
- 외부 데이터는 출처·이용 조건·재현 방법을 기록합니다. 공개 여부와 라이선스는 권리 검토 후 팀에서 결정합니다.
- 기술 문서는 `docs/`에서 관리합니다. Wiki 활성화와 저장소 공개 범위는 팀 협의 후 결정합니다.

근거: `2026_AI P-실무프로젝트_OT.pdf` 11–12·15·17쪽, `2026_AI P-실무프로젝트_평가_260921.pdf` 2–4쪽. 분반별 후속 공지가 있으면 갱신합니다.


