# Decisions — 결과 페이지 streak — Supabase를 거의 거치지 않고 로그인 사용자의 연속 성공일 수를 준다

> 영향도: foundation(스펙 간) · significant(여러 부분) · local(단일 단위)
> 출처: user-suggested(사람 제안·사람 선택) · ai-suggested(AI 제안·사람 선택) · ai-selected(AI 제안·AI 선택)
> 상태: active · superseded by Dec-N · revoked

---

### Dec-1. 통계 묶음 API는 그대로 두고, 결과 페이지용 streak API를 따로 둔다
영향도: significant · 출처: ai-suggested

문제 — streak을 결과 페이지에서도 쓰게 되면서 API를 어떻게 나눌 것인가
옵션
  (A) 지금처럼 `GET /v2/stats` 하나로 묶고 결과 페이지도 이것을 부른다
  (B) streak, 캘린더, 통계를 세 API로 완전히 나눈다
  (C) `GET /v2/stats`는 그대로 두고 streak 전용 API를 추가한다
선택 — C
근거 — 2026-12-05 결정. 통계 페이지의 `max_streak`, 합계, 평균은 정의상 전체 기록이 필요해, 전체를 한 번 읽어 캘린더·요약·streak을 같이 만드는 지금 구조가 가장 싸다. A는 방문이 더 많은 결과 페이지가 숫자 하나를 위해 전체 조회와 계산을 다 치른다. B는 통계 페이지가 요청을 3번 보내고 서버의 전체 조회도 겹친다. 정답·포기로 세 값이 함께 바뀌는 것은 프론트가 그 이벤트에서 무엇을 다시 받을지의 문제라 API를 묶을 이유가 되지 않는다. 캘린더만 기간 쿼리로 나누는 안도 요약 때문에 전체 조회가 남아 쿼리만 늘어서 뺐다
영향 — Scope In·Out, Phase 2
상태 — active

### Dec-2. streak은 게임 응답에 싣지 않고, 결과 화면을 막지 않게 따로 받는다
영향도: significant · 출처: ai-suggested

문제 — 결과 페이지가 streak을 어떤 경로로 받을 것인가
옵션
  (A) 정답·포기 응답에 streak을 같이 싣는다
  (B) 별도 API로 받고, 프론트는 결과 화면을 먼저 보여 준 뒤 streak을 채운다. 실패하면 그 부분만 숨긴다
선택 — B
근거 — 지금 게임 응답은 Supabase 없이 돌아간다. A는 게임 응답을 Supabase 지연·장애에 묶고 game 기능이 stats에 기대게 만든다. 기록 저장이 best-effort라 저장이 실패했을 때 streak 값이 애매하고, 결과 페이지를 새로고침하면 결국 별도 조회가 필요하다. 나중에 넣을 퀴즈 통계도 성격(모두에게 같은 값, Redis, 게스트 포함)이 달라 streak과 한 응답에 묶지 않는다. 2026-12-05 사용자가 확인
영향 — Scope Out, Backlog(퀴즈 통계 API), 프론트 동작
상태 — active

### Dec-3. 사용자별 streak 캐시를 두지 않는다
영향도: local · 출처: ai-suggested

문제 — streak을 빨리 주기 위해 "어제까지의 streak"을 사용자별로 캐싱할 것인가
옵션
  (A) 첫 호출 때 계산해 날짜별 키로 Redis에 저장한다
  (B) 캐싱하지 않고 계산 자체를 싸게 만든다
선택 — B
근거 — 2026-12-05 결정. 사용자당 호출이 하루 1번꼴이라 첫 호출은 항상 캐시를 놓쳐 결국 전체 계산을 한다. 얻는 것은 거의 없고 게스트 연결·outage 변경 때 무효화만 늘어난다. 캐싱은 여러 사용자가 같은 값을 읽을 때 효과가 있어, outage 날짜 쪽이 맞다(Dec-7)
영향 — Scope Out, Dec-5
상태 — active

### Dec-4. streak은 서버가 계산하고, 프론트가 이전 값에 +1 하지 않는다
영향도: significant · 출처: ai-suggested

문제 — 프론트가 streak을 한 번 받아 두고, 결과 페이지에서는 오늘 결과로 직접 계산할 것인가
옵션
  (A) 프론트가 "어제까지의 streak"을 받아 두고, 오늘 성공이면 +1 한다
  (B) 결과 페이지에서 매번 서버 API를 부른다
선택 — B
근거 — 2026-12-05 결정. A는 streak 규칙(outage 날 건너뛰기, 오늘이 outage면 +1 하지 않기, 실패·포기면 어제 값)이 프론트와 서버 두 곳에 생겨, 규칙이 바뀌면 통계 페이지와 결과 페이지 값이 어긋난다. 받아 두는 것도 서버 호출이라 줄어드는 DB 호출이 거의 없고, 게스트 연결·outage 등록·다른 기기 플레이로 값이 낡는다. 로딩이 문제면 Backlog의 stale-while-revalidate로 푼다
영향 — Phase 2, Backlog
상태 — active

### Dec-5. streak을 Redis 최근 7일로 먼저 계산한다
영향도: significant · 출처: ai-suggested

문제 — 결과 페이지 streak이 Supabase 지연에 덜 묶이게 하려면 어디서 읽을 것인가
옵션
  (A) DB에서 최근 N일만 읽고, 범위 끝까지 이어지면 더 읽는다
  (B) Redis 최근 7일로 먼저 계산하고, 7일 내내 이어졌을 때만 DB를 읽는다
선택 — B
근거 — 2026-12-05 사용자가 선택. Supabase 쿼리 양은 메모리 부족의 원인이 아니라 DB 부하로는 A도 충분하다. 남는 걱정은 Supabase 왕복과 메모리 부족 순간의 지연(최대 0.9초)이다. 운영 분포(최근 30일 성공 플레이 2,395건)에서 streak 7일 이상이 5.4%라, B는 약 95%의 호출을 Supabase 없이 끝낸다. outage 날짜가 DB에 있어 B를 하려면 outage 캐싱이 필요하다(Dec-7)
영향 — Phase 2, Dec-6, Dec-7, Phase 0(Redis 유실 대응)
상태 — active

### Dec-6. 대체 경로는 우선 DB 전체 조회로 두고, 30일 범위 조회는 측정 뒤 정한다
영향도: local · 출처: ai-suggested

문제 — Redis 7일 범위 끝까지 streak이 이어졌을 때 DB를 어떻게 읽을 것인가
옵션
  (A) 지금의 전체 조회(`fetch_all_results`)를 그대로 쓴다
  (B) 최근 30일만 먼저 읽고, 30일 끝까지 이어지면 전체를 읽는다
선택 — A
근거 — 30일 범위 조회를 할지는 사용자가 streak 분포를 다시 보고 정하기로 했다(2026-12-05, user-suggested). 그동안 쓸 경로로 Claude가 A를 제안했고 사용자가 확인했다. 대체 경로를 타는 호출이 약 5%이고 사용자당 행 수도 수백 이하라 전체 조회로도 부담이 작고, 이미 있는 코드라 새로 만들 것이 없다
영향 — Phase 2, Phase 3, Backlog
상태 — active

### Dec-7. outage 날짜를 Redis에 캐싱한다
영향도: significant · 출처: user-suggested

문제 — Redis 우선 계산(Dec-5)에서 outage 날짜를 어디서 읽을 것인가
옵션
  (A) 지금처럼 매번 DB에서 전부 읽는다
  (B) Redis에 캐싱하고, admin에서 추가·삭제할 때 캐시를 맞춘다
선택 — B
근거 — 2026-12-05 사용자가 결정. A는 streak 조회마다 DB 쿼리가 하나 남아 Redis 우선의 효과가 사라진다. outage 날짜는 모든 사용자가 같은 값을 쓰고, 거의 바뀌지 않으며(현재 0건), admin API로만 바뀐다. 처음에는 CRUD 패턴과 같이 봐야 해서 Backlog에 두려 했으나 Dec-5 때문에 범위에 넣었다. 키 형식, TTL, 갱신 방식은 Phase 0에서 정한다
영향 — Phase 0, Phase 1, admin outage API, `GET /v2/stats`(같이 쓸지 Phase 0에서 정함)
상태 — active

### Dec-8. streak은 로그인 사용자에게만 준다
영향도: local · 출처: user-suggested

문제 — 게스트에게도 결과 페이지 streak을 보여 줄 것인가
옵션
  (A) 게스트에게도 Redis 7일 안의 streak을 보여 준다
  (B) 로그인 사용자에게만 준다
선택 — B
근거 — 2026-12-05 사용자가 결정. 게스트 기록은 Redis에만 7일 남아 streak 정의가 달라진다. 결과 화면에서는 로그인·통계 페이지 방문을 이끄는 쪽으로 쓴다
영향 — Scope, API 인증
상태 — active

### Dec-9. outage 캐시는 프로세스 메모리가 아니라 Redis에 둔다
영향도: significant · 출처: ai-suggested

문제 — outage 날짜 캐시를 어디에 둘 것인가
옵션
  (A) Redis
  (B) 워커별 프로세스 메모리 + 짧은 TTL
  (C) 워커별 프로세스 메모리 + Redis Pub/Sub이나 버전 번호로 변경 전파
선택 — A
근거 — 2026-12-06 사용자가 선택. uvicorn 워커가 2개라 프로세스 메모리는 워커마다 값이 따로 논다. B는 TTL을 짧게 잡으면 워커마다 DB를 자주 읽어(1분이면 하루 약 2,900번) 지금 outage 조회(하루 약 43번)보다 많아진다. C는 빨리 퍼지지만 구독 연결·백그라운드 작업(Pub/Sub)이나 요청마다 Redis 확인(버전 번호)이 필요해, 값이 아주 작은(현재 0건) 이 경우 Redis에서 바로 읽는 것과 비용이 같고 더 복잡하다. streak 계산은 어차피 Redis 최근 7일을 pipeline으로 읽어, outage 키를 같은 pipeline에 넣으면 왕복도 늘지 않는다
영향 — Phase 1, Dec-10
상태 — active

### Dec-10. outage 캐시는 전체 목록을 문자열 하나로 둔다
영향도: local · 출처: ai-suggested

문제 — Redis에 outage 날짜를 어떤 형태로 둘 것인가
옵션
  (A) 문자열 하나에 전체 목록
  (B) Set, 날짜 하나를 멤버 하나로
선택 — A
근거 — 2026-12-06 사용자가 선택. DB에서 전체를 읽어 그대로 저장하는 방식이라 맞고, 읽는 쪽도 항상 전체가 필요하다. 빈 목록을 저장해 "outage 없음"과 "캐시 없음"을 구분할 수 있다. B는 비어 있는 Set이 Redis에 존재하지 않아 지금처럼 0건이면 매번 캐시를 놓친다
영향 — Phase 1
상태 — active

### Dec-11. outage 날짜는 Supabase UI에서 고치고, admin 추가·삭제 API를 없앤다
영향도: significant · 출처: user-suggested

문제 — outage 날짜를 어디서 고칠 것인가
옵션
  (A) 지금처럼 admin API로 추가·삭제하고, 그때 캐시를 비운다
  (B) Supabase UI에서 테이블을 직접 고치고, admin 추가·삭제 API는 없앤다
선택 — B
근거 — 2026-12-06 사용자가 결정. outage는 드물게, 대개 장애가 끝난 뒤에 등록해 반영이 조금 늦어도 된다. 고치는 곳을 하나로 두면 API와 UI가 섞여 캐시가 엇갈리는 경우가 없다. 대신 쓰기 때 캐시를 비우는 코드가 실행되지 않으므로 캐시를 다시 채우는 방법이 따로 필요하다(Dec-12)
영향 — admin `POST /outage-dates`, `DELETE /outage-dates/{date}` 삭제와 관련 스키마·예외 정리, Phase 1, Dec-12. 2026-12-06 확인: `newmantle-quiz`(Airflow 포함)는 outage API를 부르지 않고, 프론트는 admin API를 부를 수 없다
상태 — active

### Dec-12. admin outage 조회 API가 DB를 읽어 캐시를 다시 채운다
영향도: local · 출처: ai-suggested

문제 — Supabase UI로 고친 뒤 캐시를 어떻게 맞출 것인가
옵션
  (A) TTL이 지나기를 기다린다
  (B) admin 조회 API가 DB를 읽고 캐시를 다시 채운다. UI로 고친 뒤 한 번 부른다
  (C) Supabase Database Webhook(DB 트리거가 우리 API를 부름)으로 자동 반영한다
  (D) 서버에서 캐시를 비우는 스크립트를 돌린다
선택 — B
근거 — 2026-12-06 사용자가 선택. 새 엔드포인트 없이 이미 있는 admin 조회를 쓴다. 반복해서 불러도 결과가 같고, 응답으로 현재 목록을 바로 확인할 수 있다. A는 TTL만큼 늦다. D는 서버 SSH 접속과 Redis 컨테이너 안 실행이 필요하고, 인스턴스가 사라지면 스크립트도 되살려야 한다. C는 `pg_net` 같은 Supabase 기능을 새로 켜야 해, 메모리가 부족한 Nano 인스턴스에서 확인이 필요한 변경이라 이 문제에 비해 무겁다. 부르는 것을 잊으면 TTL이 지난 뒤 맞춰진다
영향 — admin `GET /outage-dates`, Phase 1
상태 — superseded by Dec-30

### Dec-13. outage 캐시 TTL은 6시간으로 둔다
영향도: local · 출처: ai-suggested

문제 — outage 캐시의 TTL을 얼마로 둘 것인가
옵션
  (A) TTL 없음
  (B) 1시간
  (C) 6시간
  (D) 1일
선택 — C
근거 — 2026-12-06 사용자가 선택. Claude가 1시간~1일 범위를 제안했고 사용자가 6시간을 골랐다. UI로 고친 뒤 admin 조회를 잊었을 때 캐시가 스스로 맞춰지는 유일한 수단이 TTL이라(Dec-11, Dec-12), TTL은 "잊었을 때 틀린 값을 허용하는 최대 시간"이다. outage는 대개 장애 뒤에 등록해 몇 시간 늦어도 된다. DB 조회는 하루 약 4번으로, 지금 outage 조회(하루 약 43번)보다 적다. A는 잊으면 영원히 틀린다
영향 — Phase 1
상태 — active

### Dec-14. outage 캐시가 없고 DB도 실패하면 streak을 주지 않는다
영향도: local · 출처: ai-suggested

문제 — Redis에 outage 캐시가 없는데 DB 조회도 실패하면 어떻게 할 것인가
옵션
  (A) 오류를 내고 streak을 주지 않는다. 프론트는 streak을 숨긴다
  (B) outage가 없다고 보고 계산한다
선택 — A
근거 — 2026-12-06 사용자가 선택. 사용자에게는 streak이 안 보이는 것보다 틀린 streak이 보이는 것이 더 불쾌하다. B는 outage 날이 있으면 잘못 끊긴 값을 보여 준다. Supabase 장애와 Redis 유실이 겹치는 드문 경우이고, 실패 시 숨기기는 Dec-2에서 이미 정했다
영향 — Phase 2, 프론트 동작(Dec-2)
상태 — active

### Dec-15. outage 캐시는 `OutageDateRepository` 안에서 다룬다
영향도: local · 출처: ai-suggested

문제 — 캐시를 먼저 보고 없으면 DB에서 채우는 코드를 어디에 둘 것인가
옵션
  (A) `OutageDateRepository`가 Redis와 DB를 함께 다룬다
  (B) 캐시 전용 repository를 따로 두고, 서비스마다 캐시 → DB 순서를 조합한다
선택 — A
근거 — 2026-12-06 사용자가 선택. Redis·DB 접근을 repository에 두는 규칙에 맞고, `StatRepository`도 이미 둘 다 다룬다. 캐시를 읽는 순서와 다시 채우는 코드가 한곳에 있다. B는 streak·stats·admin 서비스가 같은 순서를 각각 구현해야 한다
영향 — Phase 1, Dec-16
상태 — active

### Dec-16. `GET /v2/stats`도 outage 캐시를 쓴다
영향도: significant · 출처: ai-suggested

문제 — 운영 중인 `GET /v2/stats`도 outage를 캐시에서 읽게 바꿀 것인가
옵션
  (A) 그대로 DB에서 읽는다
  (B) streak API와 같이 캐시를 쓴다
선택 — B
근거 — 2026-12-06 사용자가 선택. A는 UI로 고친 뒤 admin 조회를 잊으면 최대 6시간(Dec-13) 동안 결과 페이지 streak과 통계 페이지 streak이 달라질 수 있고, repository에 캐시용·DB용 읽기가 따로 생겨 헷갈린다. B는 두 화면의 기준이 같고 통계 조회마다 DB 쿼리가 하나 준다. 응답 형식은 그대로다. `GET /v2/stats`는 원래 DB에서 전체 기록을 읽어야 하므로 실패 경우가 새로 늘지 않는다. outage 캐시를 Redis에서 읽지 못하면 DB로 넘어간다
영향 — Phase 1, `GET /v2/stats`, 기존 stats 테스트
상태 — active

### Dec-17. 서버 인스턴스 유실로 Redis 기록을 잃는 것은 마지막 flush 뒤의 기록까지만 감수한다
영향도: significant · 출처: user-suggested

문제 — 서버 인스턴스가 사라져 Redis 사용자 통계가 없어지는 경우를 어디까지 대비할 것인가
옵션
  (A) Redis를 따로 복제하거나 더 자주 백업한다
  (B) AOF(appendfsync everysec)로 프로세스 재시작에는 대비하고, 인스턴스 유실은 마지막 flush 뒤의 기록(최대 약 1일)을 잃는 것으로 감수한다
선택 — B
근거 — 2026-12-06 사용자가 결정. flush가 매일 17:30 KST에 최근 7일 치를 DB로 옮기므로, 잃는 것은 그 뒤에 쌓인 기록뿐이다. 무료 플랜 인스턴스 하나에서 A는 비용과 운영 부담이 크다
영향 — Phase 0(인스턴스 유실 뒤 streak 계산), Dec-5, Dec-18
상태 — active

### Dec-18. 인스턴스 복구 때 DB의 최근 7일 기록을 Redis로 되돌려 넣는다
영향도: significant · 출처: ai-suggested

문제 — 인스턴스 유실 뒤 Redis가 비어 있으면, DB에 남은 최근 기록을 Redis 우선 계산(Dec-5)이 "안 푼 날"로 보고 streak을 끊는다. 이것을 어떻게 막을 것인가
옵션
  (A) 감수한다. Redis 범위가 다시 찰 때까지 최대 6일 동안 틀린 streak이 나온다
  (B) 복구 절차에서 DB의 최근 7일 기록을 Redis로 되돌려 넣는다
  (C) Redis에 "언제부터 기록했는지" 표시 키를 두고, 그 이전 날은 DB로 판단한다
  (D) Redis 범위 안에 outage 날짜가 있으면 DB와 합쳐서 계산한다
선택 — B
근거 — 2026-12-06 사용자가 선택. 되돌려 넣은 뒤에는 Redis가 DB와 같아져 Redis 우선 계산의 전제가 다시 성립하고, 그 상태를 직접 확인할 수 있다. 잃어버린 날 자체는 outage로 처리한다. 인스턴스 복구는 원래 사람이 하는 작업(인스턴스 생성, 컨테이너 기동, 퀴즈 재등록)이라 한 단계를 더해도 부담이 작다. A는 마지막 flush 전에 기록이 안전하게 DB에 있는 사용자까지 며칠 동안 틀린 값을 보여 Dec-14의 원칙과 어긋난다. C는 사람이 할 일이 없지만 보이지 않는 장치에 기대고, 표시 키가 남아 있는지에 따라 결과가 달라진다. D는 outage를 등록하지 않은 유실에서 틀린다. 이미 Redis에 있는 키는 복구 뒤 새로 쌓인 기록이라 덮어쓰지 않는다. 게스트 기록은 DB에 없어 되돌릴 수 없지만 게스트는 streak을 보지 않는다(Dec-8)
영향 — Scope In, Phase 2, 인스턴스 복구 절차, Dec-19, Dec-20
상태 — active

### Dec-19. 되돌려 넣기는 admin API로 실행한다
영향도: local · 출처: ai-suggested

문제 — 복구 때 DB 최근 7일 기록을 Redis로 되돌려 넣는 작업을 무엇으로 실행할 것인가
옵션
  (A) admin API
  (B) 서버에서 돌리는 스크립트
선택 — A
근거 — 2026-12-06 사용자가 선택. Dec-12와 같은 이유다. 서버 SSH 접속이나 Redis 컨테이너 안 실행 없이, 복구 직후 어디서든 부를 수 있다. 인스턴스를 새로 만들어도 앱만 띄우면 쓸 수 있다. 결과(되돌려 넣은 수, 이미 있어 건너뛴 수)를 응답으로 바로 확인할 수 있다
영향 — Phase 2, 인스턴스 복구 절차
상태 — superseded by Dec-34

### Dec-20. 되돌려 넣은 키의 TTL은 실행 시점부터 7일로 둔다
영향도: local · 출처: user-suggested

문제 — 되돌려 넣은 Redis 사용자 통계 키의 TTL을 어떻게 둘 것인가
옵션
  (A) 날짜마다 원래 만료됐을 시점에 맞춘다
  (B) 날짜와 상관없이 실행 시점부터 7일로 둔다
선택 — B
근거 — 2026-12-06 사용자가 결정. 7일은 Redis만 보고 streak을 정하는 범위(Dec-5)와 같아, 되돌려 넣은 기록이 그 범위를 벗어나기 전에 사라지지 않는다. 기존 키도 마지막으로 쓴 때부터 7일 뒤 만료되는 같은 규칙이다. 오래된 날짜의 키가 원래보다 최대 6일 더 남지만, 최근 7일만 읽고 flush도 바뀐 값만 쓰므로 결과에 영향이 없다. A는 날짜마다 TTL을 계산해야 하고 얻는 것이 없다
영향 — Phase 2
상태 — active

### Dec-21. 기준일이 GIVEUP이면 current streak은 0이다. 기준일이 outage면 기록과 상관없이 무시한다
영향도: significant · 출처: user-suggested

문제 — 기준일(오늘)의 기록이 GIVEUP일 때 current streak을 어떻게 셀 것인가
옵션
  (A) 지금 코드처럼 SUCCESS가 아니면 모두 전날부터 센다. GIVEUP도 FAIL·기록 없음과 같다
  (B) GIVEUP은 그날이 실패로 끝난 것이므로 0을 낸다. FAIL(아직 못 맞춤)과 기록 없음(아직 안 풂)만 전날부터 센다. 기준일이 outage면 기록 상태와 상관없이 무시하고 전날부터 센다
선택 — B
근거 — 2026-12-06 사용자가 결정. 기존 상태 정의에서 FAIL은 진행 중이고 SUCCESS·GIVEUP은 종료 상태다. 기준일이 끝나지 않았으면 끊지 않는다는 규칙은 FAIL과 기록 없음에만 맞고, GIVEUP까지 전날부터 세는 것은 상태 정의와 어긋난다. 이전 test plan에도 기준일 GIVEUP 경우가 없어 빠뜨린 것으로 본다. A는 포기 직후 결과 페이지에 어제까지의 streak이 그대로 보인다. outage 날은 장애 전에 끝낸 사람과 장애로 못 한 사람이 섞여 공정성을 위해 성공·실패·포기 모두 무시하는 기존 규칙을 기준일에도 똑같이 적용한다. 프론트 통계 페이지는 서버 값을 그대로 보여 주므로 프론트 수정은 없다
영향 — `calc_current_streak`, `GET /v2/stats`의 `current_streak`, streak API, Phase 2. 테스트 `test_end_date_is_giveup_resets_streak`는 먼저 추가해 실패를 확인했다. 2026-12-06 `calc_current_streak`에 반영했다
상태 — active

### Dec-22. streak API는 기준일을 받지 않고 서버가 오늘(KST)로 정한다
영향도: local · 출처: user-suggested

문제 — streak API의 기준일을 누가 정할 것인가
옵션
  (A) 서버가 오늘(KST)로 정한다
  (B) 클라이언트가 날짜를 보내고, 오늘·어제만 허용한다(game v2의 날짜 검증과 같은 조건)
선택 — A
근거 — 2026-12-06 사용자가 결정. 어제 퀴즈를 오늘 풀었든 오늘 퀴즈를 풀었든 보여 줄 것은 지금 상태다. 기준일에 성공하지 않았으면 전날부터 세는 규칙 때문에, 자정 뒤 어제 퀴즈를 푼 사람도 A에서 0이 나오지 않는다. A와 B가 갈리는 것은 오늘 먼저 성공한 뒤 어제 퀴즈를 푼 경우뿐이고, 이때 A가 통계 페이지와 같은 값을 준다. B는 프론트가 이미 KST로 날짜를 계산하고 있어 안전하긴 하지만, 날짜를 받을 이유가 없고 검증만 늘어난다. 처음에는 B로 기울었으나, 위 규칙을 확인한 뒤 A로 정했다. 2026-12-06 보강: 더 중요한 이유는 Redis 우선 계산(Dec-5)의 범위다. Redis만 보고 "없으면 안 푼 날"로 판단하려면 범위 안 모든 날짜의 키가 살아 있어야 한다. 사용자 통계 키는 처음 기록할 때와 SUCCESS·GIVEUP으로 끝날 때 그 시점부터 7일 뒤로 만료가 정해지므로, D일 키는 빨라도 D+7일 00:00에 사라진다. 서버 날짜가 T일 때 T-6 ~ T는 T일 내내 남아 있지만 T-7은 이미 사라졌을 수 있다. 클라이언트가 어제를 보내거나 자정 경계에서 하루 늦은 날짜를 보내면 범위가 T-7까지 내려가, 실제로 푼 날을 안 푼 날로 보고 streak을 끊는다. 그래서 범위는 키 만료와 같은 시계인 서버 시간으로 정해야 한다
영향 — streak API, Phase 2, Dec-23, Dec-24, Dec-25
상태 — active

### Dec-23. `GET /v2/stats`의 `start_date`·`end_date`는 그대로 둔다
영향도: local · 출처: ai-suggested

문제 — streak API처럼 `GET /v2/stats`도 기간을 서버가 정하게 바꿀 것인가
옵션
  (A) 그대로 둔다. 클라이언트가 `start_date`·`end_date`를 보내고, `current_streak`도 `end_date` 기준이다
  (B) `end_date`는 서버의 오늘로 정하고, `start_date`는 클라이언트가 보낸다
  (C) 둘 다 서버가 정한다(최근 1년 고정)
선택 — A
근거 — 2026-12-06 사용자가 선택. 프론트는 이미 KST 오늘을 `end_date`로 보내 화면 값은 어느 쪽이든 같다. 요약은 기간과 상관없이 전체 기록으로 계산하므로, 기간을 고정해도 DB 부하·응답 크기·캐시 어느 쪽에도 이득이 없고, 보기 범위를 바꿀 때마다 서버 배포가 필요해진다. 프론트를 검토한 결과 C로 바꿔도 깨지는 곳은 없었지만(캘린더는 날짜로 조회), 캘린더 빈칸 문제는 프론트가 조회 기간을 늘려 풀 수 있다. 나중에 필요하면 FastAPI가 선언하지 않은 쿼리 파라미터를 무시하므로 하위 호환으로 바꿀 수 있다. streak API는 범위가 없어 기준일을 받을 이유가 없으므로 Dec-22를 유지한다
영향 — Phase 0, Phase 2 완료 기준(`end_date`가 오늘인 `/v2/stats`와 비교)
상태 — superseded by Dec-24

### Dec-24. `GET /v2/stats`도 끝 날짜를 서버의 오늘(KST)로 정한다. `start_date`는 그대로 클라이언트가 보낸다
영향도: significant · 출처: user-suggested

문제 — streak API(Dec-22)와 `GET /v2/stats`의 기준일을 맞출 것인가
옵션
  (A) 그대로 둔다. 클라이언트가 보낸 `end_date`를 캘린더 범위 끝과 `current_streak` 기준일로 쓴다 (Dec-23)
  (B) 끝 날짜를 서버의 오늘로 정한다. `end_date`는 받지 않고, `start_date`만 받는다
선택 — B
근거 — 2026-12-06 사용자가 결정. 두 API가 같은 "지금" 정의를 쓰게 되어 결과 페이지와 통계 페이지의 streak이 기준일 때문에 달라질 일이 없다. `/v2/stats`가 Redis 최근 7일을 읽는 범위도 서버 시간에 맞춰져 Dec-22와 같은 이유로 정확해진다. 응답 형식은 그대로다. FastAPI는 선언하지 않은 쿼리 파라미터를 무시하므로, 지금 프론트가 계속 `end_date`를 보내도 깨지지 않고 프론트는 아무 때나 파라미터를 빼면 된다. `start_date`는 보기 범위를 프론트가 정하도록 남긴다(고정해도 이득이 없음, Dec-23 근거). `start_date`가 서버의 오늘보다 뒤면 지금처럼 `InvalidDateRange`로 거부한다
영향 — `GET /v2/stats` 라우터·서비스, 기존 stats 테스트, Phase 2 완료 기준, 프론트(파라미터 정리는 선택)
상태 — active

### Dec-25. 사용자 통계 키 TTL을 Redis 우선 계산 범위(7일)보다 조금 길게 둔다
영향도: local · 출처: user-suggested

문제 — 서버 시간으로 범위를 정해도, 23:59:59에 들어온 요청이 처리 중 자정을 넘기면 범위의 가장 오래된 날 키가 그 사이에 만료될 수 있다. 이 틈을 어떻게 막을 것인가
옵션
  (A) 무시한다. 처리 시간이 수 ms라 사실상 생기지 않는다
  (B) Redis만 보는 범위를 6일로 줄이고, 그 끝까지 이어지면 DB로 넘긴다
  (C) 키 TTL을 범위보다 조금 길게 둔다
선택 — C
근거 — 2026-12-06 사용자가 제안. 범위(7일)는 그대로 두고 키가 범위보다 확실히 오래 남게 하면 경계 문제가 없어진다. B는 DB로 가는 비율이 늘어난다. 지금 `RedisStatKeys.TTL_DAYS` 하나가 키 TTL과 최근 기록을 읽는 범위(`fetch_recent_stats`, 게스트 연결)에 같이 쓰이므로, 둘을 나눠 TTL만 늘려야 한다. TTL_DAYS를 그대로 키우면 범위도 같이 늘어 같은 문제가 한 칸 옮겨갈 뿐이다. 키가 하루 정도 더 남아도 사용자 통계 키는 하루 약 1,000개라 메모리 영향은 작다. 여유 시간은 1시간으로 둔다(2026-12-06 사용자 결정, TTL 7일 + 1시간). 막으려는 것은 요청 처리 중 자정을 넘기는 수 ms의 틈이라 1시간이면 충분하다. 배포 전에 이미 있던 키는 예전 TTL대로 만료되므로, 배포 뒤 7일 동안은 이 틈이 남는다
영향 — `RedisStatKeys`, 기록 Lua 스크립트에 넘기는 TTL, 되돌려 넣기 TTL(Dec-20), Phase 2
상태 — active

### Dec-26. streak API 경로는 `GET /v2/stats/streak`이다
영향도: significant · 출처: ai-suggested

문제 — 결과 페이지용 streak API를 어느 경로에 둘 것인가
옵션
  (A) `GET /v2/stats/streak`
  (B) `GET /v2/users/me/streak`
  (C) `GET /v3/stats/streak`
선택 — A
근거 — 2026-12-06 사용자가 선택. 기존 stats 라우터와 로그인 인증(`get_current_user`)을 그대로 쓴다. 기존 `/v2/stats/{user_type}/{subject_id}/{date}`와 세그먼트 수가 달라 경로가 겹치지 않는다. B는 users 라우터를 새로 만들어야 하고 stats 기능이 두 곳으로 나뉜다. C는 아직 없는 v3를 이 API 하나 때문에 여는 것이고, `/v2/stats`는 v2 안에서 고치기로 이미 정했다(Dec-24). 요청 파라미터는 없다(Dec-22)
영향 — stats 라우터, 프론트 결과 페이지, Phase 2
상태 — active

### Dec-27. streak API 응답은 `current_streak` 하나만 담는다
영향도: local · 출처: ai-suggested

문제 — streak API 응답에 무엇을 담을 것인가
옵션
  (A) `current_streak`만
  (B) `current_streak`과 기준일
  (C) `max_streak`도 포함
선택 — A
근거 — 2026-12-06 사용자가 선택. 결과 페이지에 필요한 값은 이것뿐이다. 기준일은 지금 프론트에서 쓸 곳이 없고, 필드를 나중에 더해도 하위 호환이 유지되므로 필요해질 때 넣는다. C는 최대값을 구하려면 매번 DB 전체를 읽어야 해 Redis 우선(Dec-5)과 맞지 않는다
영향 — stats 응답 스키마, 프론트 결과 페이지
상태 — active

### Dec-28. streak API의 의존성 실패는 전역 핸들러에 맡겨 500으로 응답한다
영향도: local · 출처: ai-suggested

문제 — Redis 실패, outage 캐시가 없는데 DB도 실패(Dec-14), DB 대체 경로에서 DB 실패일 때 어떻게 응답할 것인가
옵션
  (A) 따로 잡지 않고 전역 핸들러에 맡겨 500
  (B) 전용 예외를 만들어 503
  (C) 200에 `current_streak: null`
선택 — A
근거 — 2026-12-06 사용자가 선택. 프론트는 오류 종류와 상관없이 streak만 숨긴다(Dec-2). 그래서 상태 코드를 나눠 얻는 것은 로그 구분뿐인데, 전역 핸들러가 이미 경로와 스택트레이스를 error로 남긴다. `GET /v2/stats`와도 동작이 같다. 일시적 장애 빈도를 따로 보고 싶어지면 그때 B로 바꾼다. C는 장애가 정상 응답에 묻혀 모니터링에 잡히지 않는다. 인증 실패와 게스트(Bearer 토큰 없음)는 기존 `get_current_user`대로 401이다
영향 — stats 라우터, 프론트 오류 처리(숨기기)
상태 — active

### Dec-29. DB 대체 경로에서 DB만 실패해도 Redis로 센 값을 주지 않고 오류를 낸다
영향도: local · 출처: ai-suggested

문제 — streak이 7일 범위 끝까지 이어져 DB를 읽어야 하는데 DB가 실패하면, Redis로 센 값(6~7)이라도 줄 것인가
옵션
  (A) 다른 의존성 실패와 같이 오류를 낸다(Dec-28)
  (B) Redis로 센 값을 그대로 준다
선택 — A
근거 — 2026-12-06 사용자가 선택. B는 실제보다 작은 값을 맞는 값처럼 보여 주고, streak이 긴 사용자일수록 차이가 커서 신뢰를 더 잃는다. 틀린 값보다 안 보여 주는 쪽을 택한 Dec-14와 같은 원칙이다. 이 경우는 streak이 긴 사용자에게 Supabase 장애가 겹칠 때만 생긴다
영향 — streak 서비스, Phase 2
상태 — active

### Dec-30. outage 캐시 다시 채우기는 `POST /admin/outage-dates/refresh`로 한다
영향도: local · 출처: user

문제 — 캐시를 다시 채우는 admin API를 조회(GET)로 둘 것인가, 이름은 무엇으로 할 것인가
옵션
  (A) `GET /admin/outage-dates` 그대로 둔다(Dec-12)
  (B) `POST /admin/outage-dates/sync`
  (C) `POST /admin/outage-dates/refresh`
선택 — C
근거 — 2026-12-07 사용자가 제기하고 선택. 이 API는 Redis 캐시를 덮어써 서버 상태를 바꾸므로, 조회만 한다는 약속인 GET과 맞지 않는다. 단순 조회만 하는 API는 따로 둘 이유가 없어 GET은 없앤다. sync는 양쪽을 맞추는 뜻이라 Redis → DB 방향인 flush와 헷갈릴 수 있고, refresh는 원본(DB)으로 캐시를 다시 채운다는 뜻과 저장소의 `refresh()` 이름에 맞는다. 응답은 DB에서 읽은 목록이라 넣은 날짜를 바로 확인할 수 있다. 캐시 쓰기만 실패하면 요청은 성공으로 두고 다시 시도하지 않는다. Redis가 끊긴 직후라 바로 다시 해도 실패하기 쉽고, 다음 outage 조회가 캐시가 비어 있으면 DB를 읽어 다시 쓰므로 저절로 다시 시도된다
영향 — admin `GET /outage-dates` 삭제, `POST /outage-dates/refresh` 추가, 인스턴스 복구 절차, Phase 1
상태 — active

### Dec-31. 저장소가 최근 기록 묶음을 돌려주고, 모자라면 그 묶음을 받아 전체 기록을 채운다
영향도: local · 출처: user

문제 — streak API가 DB 대체 경로에서 Redis를 두 번 읽고, 서비스가 Redis 범위(7일)와 합치기 규칙(같은 날짜는 Redis 우선)을 알아 저장소 내부에 묶여 있다
옵션
  (A) 저장소에 DB만 읽는 함수를 더하고, 서비스가 범위를 계산하고 Redis 값을 덮어쓴다
  (B) 저장소가 최근 기록과 그 시작일을 묶어 돌려주고, 서비스가 모자라다고 판단하면 그 묶음을 넘겨 전체 기록을 받는다
  (C) 저장소가 날짜를 물을 때 필요하면 DB를 읽는 기록 객체를 돌려준다
선택 — B
근거 — 2026-12-07 사용자가 서비스가 저장소 구현을 아는 느낌을 문제로 제기하고 B를 선택. Redis 범위, Redis·DB 구분, 합치기 규칙이 모두 저장소 안에 남고, 서비스는 "일부 기록이라 더 필요하다"는 판단만 한다. 이미 읽은 최근 기록을 넘기므로 Redis를 한 번만 읽는다. A는 서비스가 저장소 내부를 더 많이 알게 된다. C는 계산 함수가 비동기 I/O를 하게 되어 순수 함수 테스트가 어렵고, DB를 읽는 시점이 숨는다. cache 레이어는 맞지 않는다고 봤다. 사용자 통계의 Redis는 DB의 사본이 아니라 최근 기록의 원본이고, DB를 읽을 조건이 키 유무가 아니라 streak 규칙이기 때문이다
영향 — `StatRepository`(`fetch_recent_results`, `fetch_full_results`, `fetch_all_results`는 둘을 이어 부름), streak 서비스, Phase 2
상태 — active

### Dec-32. 계산은 끊긴 날까지만 알려 주고, 기록이 모자란지는 서비스가 판단한다
영향도: local · 출처: user

문제 — 최근 기록만으로 센 streak이 최종 값인지 어디서 판단할 것인가
옵션
  (A) 계산 모듈에 최근 기록 전용 함수(`calc_recent_streak`)를 두고, 범위 시작일을 받아 전체 기록이 필요한지 함께 돌려준다
  (B) `calc_current_streak`이 센 일수와 끊긴 날(`CurrentStreak(count, broken_on)`)을 돌려주고, 서비스가 끊긴 날을 최근 기록 시작일과 비교한다
선택 — B
근거 — 2026-12-07 사용자가 A의 함수 이름이 헷갈리고, 비교 한 줄 때문에 함수와 결과 타입이 따로 있는 것이 어색하다고 제기. 원인은 "Redis에 7일만 있다"는 저장 방식의 사정(범위 시작일, 전체 기록 필요 여부)이 계산 함수에 들어간 데 있었다. 끊긴 날은 streak 규칙에서 나오는 도메인 사실이고, "그날 기록을 읽지 않았으니 진짜 끊긴 것인지 모른다"는 판단은 무엇을 읽었는지 아는 서비스의 일이다. 일수만으로는 판단할 수 없다. outage가 날짜를 건너뛰어 같은 일수라도 끊긴 날이 다르기 때문이다. 경계 경우(7일 내내 성공, 기준일 없이 전날부터 성공, 시작일이 outage)는 서비스 단위 테스트로 검증하고, 끊긴 날은 계산 단위 테스트로 검증한다
영향 — `calc_current_streak` 반환 타입(`/v2/stats`는 `.count`), streak 서비스, `calc_recent_streak`·`RecentStreak` 제거
상태 — active

### Dec-33. 전체 기록은 DB 전체에 Redis 최근 기록을 덮어써 만든다(범위를 나누지 않는다)
영향도: local · 출처: user

문제 — 전체 기록을 만들 때 DB에서 무엇을 읽을 것인가
옵션
  (A) DB 전체를 읽고, 같은 날짜는 이미 읽은 Redis 최근 기록이 우선한다(지금 구조)
  (B) DB에서 최근 기록 시작일 이전만 읽어, Redis와 DB가 맡는 날짜가 겹치지 않게 한다
선택 — A
근거 — 2026-12-07 사용자가 선택. B는 겹침이 없어 "같은 날짜면 Redis 우선" 규칙이 필요 없고 함수가 DB 읽기 한 가지만 하지만, 읽는 행이 사용자당 최대 7행 줄 뿐 성능 이득은 없다. 반면 Redis 데이터를 잃고 되돌려 넣기(Dec-18) 전이면, A는 마지막 flush까지 DB에 남은 최근 기록을 통계 페이지에 보여 주지만 B는 최근 7일을 비워 보인다. 되돌려 넣기를 빠뜨리거나 늦어져도 덜 틀리는 A가 안전하다. streak API의 최근 기록만으로 끝나는 경로는 어느 쪽이든 Redis만 읽으므로 이 경우에도 되돌려 넣기에 기댄다. Redis 우선 규칙은 저장소 `fetch_full_results` 한 곳에 있고 `test_redis_overrides_stale_db_row`가 지킨다
영향 — `StatRepository.fetch_full_results`(이름 유지), `GET /v2/stats`
상태 — active

### Dec-34. 되돌려 넣기(Dec-18)는 서버에서 실행하는 스크립트로 하고, 결과는 개수로 확인한다 (Dec-19 대체)
영향도: local · 출처: user

문제 — DB 최근 7일 기록을 Redis로 되돌려 넣는 기능을 어떤 형태로 둘 것인가, 제대로 됐는지 어떻게 확인할 것인가
옵션
  (A) admin API
  (B) fastapi 컨테이너 안에서 실행하는 스크립트(`python -m scripts.restore_recent_stats`)
선택 — B. 확인은 DB 기록 수와, 쓴 뒤 Redis를 다시 읽어 센 키 수를 비교한다
근거 — 2026-12-07 사용자가 제기하고 선택해 Dec-19(admin API)를 바꿨다. Dec-19의 근거였던 "SSH 없이 어디서든 부를 수 있다"는 실제 복구에서 이득이 없다. 복구 절차에 이미 서버에서 `docker-compose up`과 인증서 발급을 하는 단계가 있다. 되돌려 넣기는 인스턴스 유실이나 Redis 데이터 유실 뒤 복구 중에만 쓰고, 그때 운영자는 이미 서버에서 작업하고 있다. API로 두면 사용자 전체의 키를 쓰는 경로가 평소에도 열려 있게 된다. outage 캐시 갱신(Dec-30)은 평소에 아무 때나 불러야 해서 API가 맞지만 이것은 다르다. 장애는 예고가 없고 그때 만들면 복구가 늦어지므로 미리 만들어 두고, 통합 테스트가 전체 테스트에 포함되어 키 형식·TTL·테이블이 바뀌면 깨진다. 쓰기 전 미리보기(`--dry-run`)와 빠진 키 목록 출력은 두지 않는다. 복구 때는 Redis가 비어 있어 미리보기로 얻는 것이 없고, 필요한 것은 쓴 뒤의 확인이기 때문이다. "넣은 수 + 이미 있던 수"는 스크립트가 스스로 센 값이라 항상 맞으므로, 확인에는 쓴 뒤 다시 센 값을 쓴다. 이미 있는 키를 건너뛰는 판단은 Lua 스크립트로 원자적으로 한다. 되돌려 넣은 키의 TTL은 기록할 때와 같게 둔다(키가 영원히 남아 메모리를 채우지 않게). 스크립트는 서버 코드(`app/`) 밖 `fastapi/scripts/`에 두고 저장소 메서드·결과 타입·Lua 스크립트를 서버 코드에 더하지 않는다. 복구에만 쓰는 운영 도구라 서버가 들고 있을 이유가 없다(2026-12-07 사용자 제기). 다만 키 형식·범위·TTL(`RedisStatKeys`), 테이블 모델, 연결 설정은 서버 것을 가져다 쓴다. 따로 적으면 서버 쪽이 바뀌었을 때 서버가 읽지 않는 키를 쓰게 되고 그것을 복구 당일에야 알게 된다. 되돌려 넣은 뒤 streak 테스트는 서버의 `StatService`로 읽어 두 쪽이 어긋나면 깨진다
영향 — `fastapi/scripts/restore_recent_stats.py`, 인스턴스 복구 절차(Redis 데이터만 잃은 경우 추가), Phase 2
상태 — active
