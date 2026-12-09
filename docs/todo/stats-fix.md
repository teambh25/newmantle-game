# TODO: 통계 수정

- 배경: flush 최적화(d20bec3) 이후 통계 종합 조회(`GET /v2/stats`, 캘린더)를 검토하다 나온 항목(2026-12-04).
- 결론: DB 부하 면에서는 이미 효율적이다. 남은 건 대부분 응답 시간 개선이고, 동작 확인이 필요한 항목이 하나 있다.

## 현재 구조

- 요청 하나에 DB 2번(내 기록 전체, outage_dates)과 Redis 1번(최근 7일 pipeline)을 차례로 조회한다.
- 내 기록 조회는 유니크 제약 `uq_user_quiz_date (user_id, quiz_date)` 인덱스를 탄다. 유저당 행은 1년에 최대 365개라 DB 비용은 작다.

## 1. ~~확인 필요: `end_date` 기준 동작~~ (완료)

- 완료: `end_date` 파라미터를 없애고, 조회 범위 끝·Redis 머지·`current_streak` 기준을 모두 서버의 오늘(KST)로 바꿨다. 아래는 당시 기록이다.

- 현재
  - `StatRepository.fetch_all_results`는 클라이언트가 보낸 `end_date`부터 7일을 Redis에서 읽어 머지한다.
  - `calc_current_streak`도 `end_date` 기준으로 역산한다.
- 문제(프론트가 지난달을 `end_date=10/31`처럼 보낼 때)
  - Redis 10/25~10/31 키는 이미 만료돼 헛조회가 된다.
  - 오늘과 최근 며칠 중 아직 flush 안 된 기록이 summary에서 빠진다.
  - `current_streak`이 10/31 기준으로 계산된다.
  - summary는 "전체 기록 기반"이므로, 보는 달에 따라 summary가 달라지면 의도와 어긋난다.
- 할 일
  - [x] 프론트가 `end_date`를 어떻게 보내는지 확인. 항상 오늘이면 문제없음.
  - [x] 오늘이 아니라면 Redis 머지와 `current_streak` 기준을 서버의 오늘 날짜(`StatService.today`)로 바꾸고, `end_date`는 calendar 필터에만 쓰도록 수정. 관련 테스트 추가.

## 2. 연결 재사용 (`pool_recycle`)

- 캘린더 조회는 드문드문 와서 요청마다 새 연결(TLS+인증)을 맺을 가능성이 크다. 응답 시간 개선 효과가 가장 크다.
- `docs/todo/db-pool-settings.md` 2번 항목에서 진행한다(`pool_recycle=300` → `1800`).

## 3. ~~outage_dates 조회를 Redis 캐시로~~ (완료)

- 완료: `OutageDateRepository`가 Redis 캐시를 먼저 읽고, 없거나 Redis가 실패하면 DB를 읽는다. 갱신은 `POST /admin/outage-dates/refresh`로 한다. 아래는 당시 기록이다.
- 당시: 10건 미만이고 거의 안 바뀌는데 매 요청마다 DB를 한 번 더 왕복한다.
- 방안: Redis에 캐시하고 admin 추가·삭제 시 무효화한다. DB 왕복이 요청당 2번에서 1번으로 줄어든다.
- 주의: uvicorn 워커가 2개라 프로세스 메모리 캐시는 무효화가 한 워커에만 적용된다. 캐시한다면 Redis에 둔다.
- 할 일
  - [x] 필요성 판단 후 진행(선택)

## 4. 필요한 컬럼만 조회

- 현재: `select(UserQuizResult)`로 ORM 객체 전체(id, user_id, updated_at 포함)를 만든다.
- 방안: `select(quiz_date, status, guess_count, hint_count)`로 바꾼다. 파이썬 쪽 CPU·메모리가 조금 준다. 변경도 작고 효과도 작다.
- 할 일
  - [ ] 선택. 다른 수정과 같이 넣는다.

## 하지 않기로 한 것

- 커버링 인덱스(INCLUDE): 유저당 행이 적어 이득이 거의 없고 쓰기 비용만 는다.
- summary/calendar API 분리, 집계 테이블: 현재 규모에서 과하다.
- HTTP 캐시: 문서에는 `Cache-Control: private`이 있지만 코드에는 없다. 프론트에서 캐시·무효화를 이미 한다면 넣지 않는다.
