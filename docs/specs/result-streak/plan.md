# 결과 페이지 streak — Supabase를 거의 거치지 않고 로그인 사용자의 연속 성공일 수를 준다
> 결과 페이지에 streak을 보여 주되, Redis로 먼저 계산해 대부분의 호출이 Supabase에 닿지 않게 한다 (Dec-5)

## 1. Context
- 배경
  - 지금 streak은 통계 페이지용 `GET /v2/stats` 안에서만 계산된다. 이 API는 사용자의 `user_quiz_results` 전체와 `outage_dates` 전체를 DB에서 읽고, Redis의 최근 7일 기록으로 덮어쓴 뒤 캘린더·요약·streak을 한 번에 만든다
  - 앞으로 streak을 결과 페이지(정답·포기 직후 화면)에도 보여 준다. 결과 페이지는 통계 페이지보다 방문이 많다
  - 결과 페이지에는 나중에 사용자 통계가 아니라 퀴즈 통계(그날 퀴즈 전체에 대한 값)를 넣을 계획이다. streak은 통계 페이지로 이끄는 역할이다
- 외부 제약
  - Supabase는 무료 플랜 Nano(RAM 약 411MB)이고 메모리 부족 상태다. 우리 쿼리가 원인은 아니지만(쿼리 I/O는 인스턴스 I/O의 0.01% 미만), 메모리 부족이 심한 순간 통계 조회가 최대 0.9초까지 늦어진다. 평균은 15~27ms다
  - 게임(추측·힌트·포기)은 Redis와 자체 JWT 검증만 써서 Supabase가 멈춰도 돌아간다. 결과 페이지의 streak 때문에 이 성질이 깨지면 안 된다
  - Redis 사용자 통계 키(`user:{user_id}:quiz:{date}:stat`)는 마지막으로 쓴 때부터 7일 뒤 만료된다. 이 TTL과 키 형식은 바꾸지 않는다
  - DB의 `user_quiz_results`는 하루 1회(17:30 KST) flush로만 채워진다. flush는 놓칠 수 있고 나중에 과거 날짜로 다시 돌릴 수 있다
  - 서버 인스턴스는 예고 없이 사라질 수 있다. 그러면 Redis(AOF)도 같이 사라진다
  - v1(`app/features/game/v1`)은 고치지 않는다
- 측정 (2026-12-05, 운영 DB 읽기 전용)
  - 최근 30일(11-05~12-05) 성공 플레이 2,395건, 사용자 695명 기준, 그날의 streak 분포
    - 7일 이상 5.4%, 14일 이상 0.9%, 30일 이상 0%
    - 중앙값 1일, p90 5일, p99 13일, 최대 20일
  - 성공한 날만 셌다. 실패·포기한 날의 결과 페이지 호출은 빠져 있다
  - 전체 데이터는 2026-04-12부터 24,818행, 사용자 4,111명이다. `outage_dates`는 0건이다
  - 그래서 Redis 최근 7일만으로 약 95%의 호출이 끝난다
- 참고할 기존 패턴
  - streak 규칙은 `calc_current_streak`을 따른다. outage 날짜는 건너뛰고 세지 않는다. outage 날의 성공도 세지 않는다. 오늘이 FAIL(아직 못 맞춤)이거나 기록이 없으면 어제부터 센다. 오늘 GIVEUP이면 0이다(Dec-21)
  - Redis 최근 기록은 `StatRepository.fetch_recent_stats`가 pipeline으로 한 번에 읽는다

## 2. Scope
- In
  - 결과 페이지용 streak 조회 API (로그인 사용자 전용) (Dec-1, Dec-8)
  - streak을 Redis 최근 7일로 먼저 계산하고, 7일 내내 이어졌을 때만 DB를 읽는 경로 (Dec-5, Dec-6)
  - `outage_dates`의 Redis 캐싱. 전체 목록을 문자열 하나로 둔다 (Dec-7, Dec-9, Dec-10)
  - admin outage 추가·삭제 API 삭제. outage는 Supabase UI에서 고친다 (Dec-11)
  - admin outage 조회 API를 `POST /admin/outage-dates/refresh`로 바꿔 DB를 읽어 캐시를 다시 채운다 (Dec-12, Dec-30)
  - `GET /v2/stats`도 outage를 캐시에서 읽는다. 응답 형식은 그대로다 (Dec-16)
  - `GET /v2/stats`의 끝 날짜를 서버의 오늘로 정한다. `end_date` 파라미터를 없앤다 (Dec-24)
  - 기준일 GIVEUP이면 `current_streak` 0 (Dec-21)
  - 사용자 통계 키 TTL을 Redis 우선 범위보다 조금 길게 하고, 두 값을 나눈다 (Dec-25)
  - 인스턴스 복구용으로 DB 최근 7일 기록을 Redis로 되돌려 넣는 기능과 복구 절차 기록 (Dec-18)
- Out
  - `GET /v2/stats`의 응답 형식과 묶음 구조 변경. 통계 페이지는 지금처럼 전체를 한 번 읽는다 (Dec-1)
  - 정답·포기 응답에 streak을 싣는 것 (Dec-2)
  - 사용자별 streak 캐시 (Dec-3)
  - DB 30일 범위 조회. streak 분포를 다시 보고 정한다 (Dec-6)
  - 통계 요약 테이블, 결과 페이지용 퀴즈 통계 API
  - 프론트 구현. 프론트가 지킬 동작(결과 화면을 막지 않고 따로 채우기, 실패하면 숨기기)만 적는다 (Dec-2)
  - 게스트 streak (Dec-8)

## 3. Plan

### Phase 0. 남은 설계 결정
- 진행: [x] 완료 (2026-12-06)
- 정할 것
  - [x] outage 캐시 위치와 형태: Redis, 전체 목록 문자열 하나 (2026-12-06, Dec-9, Dec-10)
  - [x] outage 수정 경로와 캐시 맞추기: Supabase UI에서 고치고 `POST /admin/outage-dates/refresh`로 다시 채운다 (2026-12-07, Dec-11, Dec-30. Dec-12를 대체)
  - [x] outage 캐시 TTL: 6시간 (2026-12-06, Dec-13)
  - [x] outage 캐시가 없고 DB도 실패할 때: 오류를 내고 streak을 주지 않는다 (2026-12-06, Dec-14)
  - [x] outage 캐시 코드 위치: `OutageDateRepository` 안 (2026-12-06, Dec-15)
  - [x] `GET /v2/stats`도 outage 캐시를 쓴다 (2026-12-06, Dec-16)
  - [x] 인스턴스 유실 때 기록 손실: 마지막 flush 뒤의 기록까지만 감수한다 (2026-12-06, Dec-17)
  - [x] 인스턴스 유실 뒤 Redis가 비어 있을 때: 복구 절차에서 DB 최근 7일 기록을 Redis로 되돌려 넣는다 (2026-12-06, Dec-18)
  - [x] 되돌려 넣기 실행 방법: 서버에서 실행하는 스크립트 (2026-12-07, Dec-34. 처음엔 admin API였음, Dec-19)
  - [x] 되돌려 넣은 키의 TTL: 실행 시점부터 7일 (2026-12-06, Dec-20)
  - [x] 기준일 GIVEUP 규칙: 0, 기준일이 outage면 무시 (2026-12-06, Dec-21)
  - [x] streak API 기준일: 서버의 오늘(KST) (2026-12-06, Dec-22)
  - [x] `GET /v2/stats`도 끝 날짜를 서버의 오늘로 정하고 `start_date`만 받는다 (2026-12-06, Dec-24. Dec-23을 대체)
  - [x] 자정 경계 틈: 사용자 통계 키 TTL을 범위(7일)보다 조금 길게 둔다 (2026-12-06, Dec-25)
  - [x] 사용자 통계 키 TTL 여유 시간: 1시간, TTL 7일 + 1시간 (2026-12-06, Dec-25)
  - [x] streak API 경로: `GET /v2/stats/streak` (2026-12-06, Dec-26)
  - [x] streak API 응답: `current_streak` 하나 (2026-12-06, Dec-27)
  - [x] streak API 의존성 실패: 전역 핸들러의 500, 인증 실패는 401 (2026-12-06, Dec-28)
  - [x] DB 대체 경로에서 DB 실패: Redis 값을 주지 않고 오류 (2026-12-06, Dec-29)
- 완료 기준: TODO 항목이 각각 decisions.md에 Dec로 기록되어 있다

### Phase 1. outage Redis 캐싱
- 진행: [x] 완료 (2026-12-06). 캐시 키 `outage:dates`, Redis 실패 시 DB로 바로 읽는다
- 범위: `OutageDateRepository`를 쓰는 `GET /v2/stats`, admin 조회, streak API 모두 캐시를 쓴다 (Dec-15, Dec-16)
- 목표: outage 날짜를 읽을 때 DB를 거치지 않는다. Supabase UI로 고친 뒤 admin 조회를 한 번 부르면 다음 조회부터 반영된다
- 완료 기준
  - [x] 캐시가 있을 때 outage 조회가 DB 쿼리를 내지 않는다(테스트로 확인)
  - [x] outage가 0건일 때도 캐시가 쓰인다(테스트로 확인)
  - [x] `refresh()` 뒤 캐시가 DB 값과 같다(테스트로 확인). `POST /admin/outage-dates/refresh` 연결은 배포 뒤 직접 불러 확인한다
  - [x] admin outage 추가·삭제 API와 그것만 쓰던 스키마·예외가 없다

### Phase 2. Redis 우선 streak API
- 진행: [x] 완료 (2026-12-07)
- 목표: 로그인 사용자의 현재 streak을 Redis 최근 7일과 outage 캐시로 계산한다. 7일 범위의 가장 오래된 날까지 이어졌을 때만 DB 전체 기록을 읽는다
- 완료 기준
  - [x] 기준일 GIVEUP 규칙이 `calc_current_streak`에 반영되어 `test_end_date_is_giveup_resets_streak`가 통과한다 (2026-12-06, Dec-21)
  - [x] `GET /v2/stats/streak`이 `current_streak` 하나를 돌려준다. 기준일을 받지 않고 서버의 오늘(KST)로 계산한다 (2026-12-07, Dec-22, Dec-26, Dec-27, Dec-31, Dec-32. 라우터 연결은 배포 뒤 직접 불러 확인)
  - [x] 토큰이 없으면 401이다. DB 대체 경로에서 DB가 실패하면 Redis로 센 값을 주지 않고 오류가 난다(테스트로 확인) (2026-12-07, Dec-28, Dec-29. 401은 기존 `get_current_user` 동작이라 따로 테스트하지 않음)
  - [x] 7일 범위 끝까지 이어진 경우(기준일부터 T-6까지 연속, 기준일 없이 T-1부터 T-6까지 연속, T-6이 outage)에 DB를 읽어 맞는 값을 준다(테스트로 확인) (2026-12-07, Dec-6. 실제 Redis·DB 통합 테스트로 확인. 끊긴 날 규칙은 계산 단위 테스트, 시작일 비교의 양쪽 경계는 서비스 단위 테스트, 범위 양 끝은 저장소 통합 테스트)
  - [x] 같은 데이터에서 `GET /v2/stats`의 `current_streak`과 값이 같다(테스트로 확인) (2026-12-07, 실제 Redis·DB 통합 테스트)
  - [x] `GET /v2/stats`가 `end_date`를 받지 않고 서버의 오늘을 끝 날짜로 쓴다. `end_date`를 보내도 오류 없이 무시된다 (2026-12-06, Dec-24. 서비스 단위 테스트로 확인, 무시되는 것은 TestClient로 한 번 확인)
  - [x] 사용자 통계 키 TTL이 Redis 우선 범위(7일)보다 길고, 범위를 정하는 값과 분리되어 있다 (2026-12-06, Dec-25. `RedisStatKeys.RECENT_DAYS`와 `ttl` = 7일 + 1시간)
  - [x] streak이 7일 범위 안에서 끊기면 DB 쿼리가 0개다(테스트로 확인) (2026-12-07, DB 조회가 실패하는 스텁으로도 값을 받는지 확인)
  - [x] 되돌려 넣기를 하면 DB의 최근 7일 기록이 Redis에 생기고, 이미 있던 Redis 키는 바뀌지 않는다(테스트로 확인) (2026-12-07, Dec-18, Dec-34. 되돌려 넣은 키의 TTL과 되돌려 넣은 뒤 streak이 맞는지도 통합 테스트로 확인)
  - [x] 되돌려 넣기를 두 번 실행해도 결과가 같다(테스트로 확인) (2026-12-07)
  - [x] `docs/rules/instance-recovery.md`의 되돌려 넣기 단계에 실제 실행 명령이 적혀 있다 (2026-12-07, Dec-34. API 대신 스크립트. 스크립트 연결은 테스트 DB·Redis를 대상으로 한 번 실행해 확인)

### Phase 3. 배포 뒤 확인
- 진행: [ ] 진행 중 (2026-12-07 main 머지·배포, PR #7)
- 목표: 자동 테스트로 확인하지 않은 연결 부분(라우터, 운영 설정, 운영 DB 스키마)을 운영에서 직접 확인하고, 배포 전과 비교해 DB 쿼리 호출 수가 어떻게 바뀌었는지 기록한다. 호출 수에는 통과 기준을 두지 않는다
- 완료 기준
  - `POST /admin/outage-dates/refresh`가 200과 `{"outage_dates": []}`를 준다(현재 outage 0건) (Dec-30) — 확인 완료 2026-12-07
  - 로그인 토큰으로 `GET /v2/stats/streak`이 200과 `{"current_streak": N}`을 주고, 같은 사용자의 통계 페이지 streak과 같다. 토큰 없이 부르면 401이다 (Dec-26, Dec-28)
  - 사용자가 적은 시간에 `sudo docker-compose exec fastapi python -m scripts.restore_recent_stats`를 실행해 `written: 0`이고 마지막 줄 두 숫자가 같다 (Dec-34)
    - 운영 컨테이너 실행, 운영 `.env`·Supabase 연결, 운영 DB 스키마를 확인하는 것이다. 이미 있는 키는 바꾸지 않으므로 운영에서 돌려도 기록을 덮어쓰지 않는다
    - `written`이 0보다 크면 해는 없지만(없던 날에 DB 값을 넣을 뿐) "Redis 범위 안의 기록은 빠지지 않는다"는 전제가 깨진 것이므로 원인을 본다
    - 최근 7일 기록을 한 번에 메모리에 올리고 `quiz_date` 범위로 DB를 조회하므로 한산한 시간에 돌린다
  - 배포 전후 `pg_stat_statements`의 하루 호출 수(`user_quiz_results` 조회, `outage_dates` 조회)를 비교했다. 측정과 평가는 DB 모니터링 작업에서 하고, 이 문서에는 결론만 적는다
  - 결과를 보고 30일 범위 조회가 필요한지 판단했다 (Dec-6)

## 4. Verification
- 테스트 규칙은 `fastapi/tests/README.md`를 따른다
- streak 계산
  - 오늘 성공, 어제까지 3일 성공, 그 전날 실패 → 4
  - 오늘 기록 없음, 어제까지 3일 성공 → 3
  - 오늘 포기, 어제까지 3일 성공 → 0 (Dec-21)
  - 오늘이 outage 날이고 오늘 포기, 어제까지 3일 성공 → 3 (Dec-21)
  - 자정 직후 요청: 기준일(오늘) 기록 없음, 어제 성공 → 어제부터 센다. 자정 직전에 보낸 요청이 자정 뒤에 도착해도 값이 같다
  - 중간에 outage 날짜가 끼어 있음 → outage 날을 건너뛰고 이어서 센다
  - 오늘이 outage 날이고 오늘 성공 → 오늘은 세지 않는다
- 경로 선택
  - 7일 범위 안에서 끊김 → DB를 읽지 않는다
  - 7일 내내 성공 → DB 전체 기록으로 계산한 값과 같다
- 인증: 로그인하지 않은 요청은 거부된다
- outage 캐시: 위 Phase 1 완료 기준
- 운영: Phase 3 완료 기준

## 5. Prerequisites
- 운영 DB 읽기 전용 측정용 Supabase CLI 로그인(`supabase db query --read-only`). 키·토큰·접속 문자열은 대화·저장소·출력에 남기지 않는다
- 테스트 환경: `docker compose -f docker-compose.test.yml`

## 6. Glossary
- streak: 오늘(오늘 성공하지 않았으면 어제)부터 거꾸로 센 연속 성공일 수. outage 날짜는 건너뛴다
- outage 날짜: 서비스 장애로 플레이할 수 없었던 날. streak을 끊지도 늘리지도 않는다. Supabase UI에서 추가·삭제한다 (Dec-11)
- Redis 범위: Redis에 남아 있는 사용자 통계의 최근 7일. 아직 flush되지 않은 오늘 기록은 여기에만 있다
- flush: Redis 사용자 통계를 DB(`user_quiz_results`)로 옮기는 하루 1회 배치
- 대체 경로: Redis 범위 끝까지 streak이 이어졌을 때 DB를 읽어 계산하는 경로

## 7. Backlog
- DB 30일 범위 조회. Phase 3 측정을 보고 정한다 (Dec-6)
- 계산한 streak을 그날의 Redis 통계 해시에 적어 두고 다음 날 +1만 하기. 대체 경로 비율이 높을 때만 검토한다. 게스트 연결·outage 변경 때 무효화가 필요하다
- 프론트에서 마지막 streak을 먼저 보여 주고 서버 값으로 바꾸기(stale-while-revalidate). 로딩이 느리다고 느껴질 때 검토한다
- 통계 요약 테이블. 통계 페이지의 전체 조회가 느려질 때 검토한다
- 결과 페이지용 퀴즈 통계 API. streak API와 따로 둔다 (Dec-2)
