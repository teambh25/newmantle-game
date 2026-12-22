# TODO: 퀴즈 파일 상태 점검 API

- 배경: 퀴즈 SQLite 전환(`docs/specs/quiz-sqlite-store`, Dec-37)에서 `GET /admin/quizzes`가 scores의 rank 1 행을 읽던 점검을 뺐다. 데이터 조회 API가 파일 상태 점검까지 맡으면 역할이 섞이기 때문이다. 2026-12-22 정리.
- 우선순위: 낮음. 지금은 Airflow의 업로드 전 검사가 scores 스키마를 막는다. 서버 쪽 확인이 필요해지면 만든다.
- 지금 빈틈: scores 스키마가 서버 쿼리와 어긋나면 업로드 직후가 아니라 그 날짜의 게임 요청에서 500으로 드러난다.

## 할 일
- [ ] 데이터 조회 API와 분리된 점검 API를 둔다. 날짜별 파일이 game이 쓰는 쿼리(quiz 행, rank로 단어, 단어로 score)로 모두 읽히는지 확인한다
- [ ] Airflow 업로드 뒤 확인에 이 API를 쓸지 정한다
