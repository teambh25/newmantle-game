# Decisions: 퀴즈 예비분 디스크 보관, Redis에는 가까운 날짜만 두고 서버 스케줄러가 매일 적재한다

> 영향도: foundation(스펙 간) · significant(여러 부분) · local(단일 단위)
> 출처: user-suggested(사람 제안·사람 선택) · ai-suggested(AI 제안·사람 선택) · ai-selected(AI 제안·AI 선택)
> 상태: active · superseded by Dec-N · revoked

---

### Dec-1. Redis에는 가까운 날짜만 두고, 예비분은 서버 디스크에 둔다
영향도: foundation · 출처: user-suggested

문제: 7일 치 퀴즈를 모두 Redis에 올려 두면서 생기는 메모리 압박을 어떻게 줄일 것인가
옵션
  (A) 지금처럼 7일 치를 Redis에 둔다. 압박은 등록 경로 개선(락, 메모리 피크 축소)으로만 대응한다
  (B) Airflow의 등록 일수만 줄인다
  (C) 예비분은 서버 디스크에 두고, Redis에는 가까운 날짜만 올린다
선택: C
근거: 2026-12-18 측정에서 퀴즈 하나의 scores hash가 약 26.4MiB였고, Redis `used_memory` 173.5MiB 중 대부분이 퀴즈 데이터였다. `used_memory_rss`(45.1MiB)가 그보다 작아 상당 부분이 스왑에 나가 있는 것으로 보인다. `maxmemory`(256MiB)까지 남은 여유도 퀴즈 2~3개뿐이다. A는 이 상주 메모리를 그대로 둔다. B는 Airflow가 개인 데스크톱에서 수·금·일에만 돌아서, 등록이 한 번만 빠져도 퀴즈가 비고 게임이 멈춘다(4일 치일 때 여유 0회). C는 여유분을 유지하면서 Redis 상주분을 약 2/3 줄인다. 디스크는 메모리보다 훨씬 넉넉하다
영향: Scope 전체, Dec-2, Dec-3
상태: superseded by Dec-4

### Dec-2. 적재는 서버 안의 스케줄러가 매일 한다
영향도: significant · 출처: ai-suggested

문제: 디스크의 예비분을 누가, 언제 Redis에 올릴 것인가
옵션
  (A) Airflow가 서버의 단발 적재 CLI를 원격으로 실행한다
  (B) 서버 안의 스케줄러가 매일 적재한다
선택: B
근거: A는 적재가 여전히 데스크톱 Airflow 일정에 묶인다. 실행이 빠지는 날을 버티려면 Redis에 며칠 치를 미리 올려 둬야 해서 Dec-1의 효과가 줄어든다. B는 데스크톱이 꺼져 있어도 적재가 되고, 적재 시각을 저트래픽 시간으로 정할 수 있으며, 한 번에 한 날짜씩 직렬로 처리하게 된다. 2026-12-18 사용자가 B를 골랐다
영향: Scope In, Phase 2, Phase 3. 스케줄러 실행 방식은 Phase 0에서 정한다
상태: superseded by Dec-4 (Redis로 적재하는 단계 자체가 없어진다)

### Dec-3. Airflow는 지금처럼 7일 치를 보낸다
영향도: local · 출처: ai-suggested

문제: Redis 상주분을 줄이면서 Airflow가 보내는 선등록 일수도 줄일 것인가
옵션
  (A) 줄인다
  (B) 7일을 유지한다
선택: B
근거: 예비분이 디스크로 가면 7일 치를 들고 있는 비용이 작다. 실행 간격이 최대 3일이라 7일이면 두 번 빠져도 버틴다. 줄여서 얻는 것이 거의 없다
영향: Scope Out
상태: active (Dec-4 이후에도 유효. 디스크의 `.db` 파일 7개는 약 130MB 수준이다)

### Dec-4. 퀴즈 데이터는 날짜별 SQLite 파일 하나에 두고, Redis에서 뺀다
영향도: foundation · 출처: user-suggested

문제: 퀴즈 데이터를 Redis에 상주시키지 않으려면 어디에 둘 것인가
옵션
  (A) Dec-1·Dec-2대로 디스크 버퍼와 매일 적재를 둔다. 게임은 계속 Redis에서 읽는다
  (B) 날짜별 SQLite `.db` 파일 하나에 퀴즈 전체(scores, rank, 정답·메타)를 두고 게임이 파일을 직접 읽는다
선택: B
근거: A는 Redis에 하루 이틀 치가 여전히 상주하고, 적재 때 서버가 38만 항목을 Redis에 쓰는 무거운 작업이 매일 남는다. B는 퀴즈 데이터를 Redis에서 완전히 빼서 `used_memory` 약 170MB가 사라지고, 파일은 page cache라 메모리가 모자라면 커널이 회수할 수 있다. 2026-12-17 장애의 원인 후보(메모리·스왑, AOF rewrite, 이벤트 루프 블로킹, CPU)를 하나로 확정하지 못했지만, B는 후보를 모두 없앤다. 로컬 측정(2026-12-18, 무작위 한글 38만 행)에서 PK 조회는 있는 단어 4.9μs, 없는 단어 4.3μs였고, 같은 조건의 Redis 파이프라인(`exists`+`hget`)은 약 115μs였다. 없는 단어도 B-tree 탐색으로 끝나서 full scan이나 Bloom filter가 필요 없다
영향: Scope 전체, Dec-5~Dec-8. `game/v2` 조회 경로, admin 등록·정답 조회·삭제 경로
상태: active

### Dec-5. 퀴즈 데이터만 SQLite로 옮기고, 기록과 outage 캐시는 Redis에 남긴다
영향도: significant · 출처: ai-suggested

문제: Redis에 있는 데이터 중 무엇을 SQLite로 옮길 것인가
옵션
  (A) 퀴즈 데이터(`quiz:{date}:scores`, `:ranking`, `:answers`, `quiz:index`)만 옮긴다. 기록(`user:`·`guest:` stat)과 `outage:dates`는 Redis에 둔다
  (B) A에서 정답(`answers`)만 Redis에 남긴다
  (C) 기록까지 SQLite로 옮긴다
선택: A
근거: 퀴즈 데이터는 등록 뒤 읽기만 해서 파일과 잘 맞는다. 기록은 guess마다 쓰기가 일어나는데, SQLite는 쓰기 잠금이 파일 단위라 worker 2개가 동시에 쓰는 구조와 맞지 않는다. 기록은 작고 TTL·Supabase flush 흐름이 이미 있어서 바꿀 이유가 없다(C 탈락). B는 퀴즈가 있는지의 기준이 파일과 Redis 두 곳으로 갈라지고 등록 원자성이 깨진다. `quiz:index`는 디렉터리의 파일 목록이 대신하고, TTL은 파일 삭제가 대신한다. 2026-12-18 사용자가 A를 골랐다
영향: Dec-4, stats 경로는 바뀌지 않음
상태: active

### Dec-6. hint용 ranking은 별도 테이블 없이 `scores.rank` 인덱스로 조회한다
영향도: local · 출처: ai-suggested

문제: rank → 단어 조회(hint)를 위해 데이터를 어떻게 둘 것인가
옵션
  (A) `scores` 테이블 하나에 rank 인덱스를 건다
  (B) 지금 Redis처럼 1000행짜리 `ranking` 테이블을 따로 둔다
선택: A
근거: Redis에서 두 hash를 둔 이유는 hash가 역방향 조회를 못 해서였다. SQLite는 인덱스 하나로 양방향 조회가 된다. A는 원본이 하나라 어긋날 수 없고, 서버 검증도 rank 1..N 연속성만 보면 된다. B는 두 테이블의 교차 검증이 필요하다. A의 비용은 인덱스만큼 늘어나는 파일 크기(몇 MB)뿐이다. 2026-12-18 사용자가 A를 골랐다
영향: `.db` 스키마, 서버 검증 범위
상태: active

### Dec-7. `.db`는 Airflow가 만들고, 서버는 받기만 한다
영향도: significant · 출처: ai-suggested

문제: `.db` 파일을 누가 만들 것인가
옵션
  (A) 지금처럼 JSON을 받아 서버가 `.db`를 만든다
  (B) Airflow가 `.db`를 만들어 보내고, 서버는 검증과 교체만 한다
선택: B
근거: A는 서버가 38만 항목을 파싱·빌드하는 작업이 그대로 남아, 2026-12-17에 CPU 85%·스왑 읽기 약 700 IOPS를 만든 부하가 서버에 남는다. B는 서버 쪽 작업이 파일 쓰기, `quick_check`, 몇 개의 SQL 검증으로 줄어든다. 빌드 비용은 메모리가 넉넉한 데스크톱으로 간다. Airflow는 WAL 모드로 빌드하면 안 되고(`journal_mode=DELETE` 또는 checkpoint 후 전송), 스키마는 `user_version`으로 버전을 맞춘다. 2026-12-18 사용자가 B를 골랐다
영향: Airflow DAG, admin 등록 경로, Dec-8
상태: active

### Dec-8. `.db`는 업로드 API(`PUT /admin/quizzes/{date}`)로 받는다
영향도: significant · 출처: ai-suggested

문제: Airflow가 만든 `.db`를 서버에 어떻게 전달할 것인가
옵션
  (A) admin 업로드 API. 본문은 `application/octet-stream`이고, `request.stream()`으로 임시 파일에 쓰고 검증한 뒤 `os.replace`로 교체한다
  (B) SSH forced command(`authorized_keys`의 `command=`)로 받기 전용 스크립트를 실행한다
  (C) gRPC
선택: A
근거: 무거운 파싱이 없어서 같은 프로세스에서 받아도 guess에 주는 영향이 작을 것으로 본다(64KB 조각 쓰기, 동기 SQLite·fsync는 `to_thread`). B는 프로세스까지 분리되지만 서버를 다시 만들 때 키와 스크립트를 손으로 설치해야 하고, 검증 로직과 스키마 버전을 앱 밖에서 따로 맞춰야 한다. free tier 인스턴스가 예고 없이 종료될 수 있어서 이 부담이 크다. C는 주 3회, 15MB 파일 하나에는 이득이 없고 `grpcio` 메모리, 4MB 메시지 한도 우회, Nginx `grpc_pass`, 인증 재구현 비용만 든다. 2026-12-18 사용자가 A를 골랐다
영향: admin 라우터, Nginx `location`과 본문 크기 제한, Airflow DAG. 업로드 중 guess p99는 dev에서 측정한다
상태: superseded by Dec-21

### Dec-9. game 조회는 SQLite를 동기로 직접 호출한다
영향도: local · 출처: ai-suggested

문제: game v2의 SQLite 조회를 이벤트 루프에서 바로 실행할 것인가, `to_thread`로 넘길 것인가
옵션
  (A) 동기 직접 호출. worker마다 읽기 전용 커넥션 하나
  (B) `asyncio.to_thread`. 스레드마다 커넥션 (aiosqlite도 연결마다 전용 스레드를 두는 같은 방식이다)
선택: A
근거: page cache에 올라온 조회는 기다림 없는 CPU 작업이라, 넘겨주는 비용이 일보다 크다. 로컬 측정(2026-12-18)에서 직접 호출 4.9μs, `to_thread` 73μs였고, 동시 50개 처리량도 직접 호출 80,800 req/s, `to_thread` 11,400 req/s였다. 단어는 B-tree에 가나다순으로 흩어져 있어 하루 1.3만 단어만 쓰여도 리프 페이지 대부분이 읽히지만, 파일이 약 18MB라 전체가 page cache에 올라간다. B가 이득인 경우는 디스크 읽기가 잦을 때뿐이다. B는 sqlite3 커넥션을 스레드끼리 공유할 수 없어 스레드마다 커넥션을 두고 파일 교체 때 각각 다시 열어야 한다. 바꿀 일이 생겨도 repository 안에서 끝난다. 2026-12-18 사용자가 A를 골랐다
영향: `game/repository.py`. Verification에 배포 후 guess p99와 느린 조회(1ms 초과) 횟수를 둔다. 나빠지면 B로 바꾼다
상태: active

### Dec-10. `.db`에는 원본 값만 넣고, 표시 규칙은 서버가 응답할 때 적용한다
영향도: significant · 출처: ai-suggested

문제: Airflow가 만드는 `.db`에 원본 값을 넣을 것인가, 지금 Redis처럼 표시용으로 가공한 값을 넣을 것인가
옵션
  (A) 원본 저장. `scores`에 단어(PK), 실제 score, 실제 rank 1..N을 넣고 정답은 넣지 않는다. 정답 단어·tag·description·날짜는 한 행짜리 `quiz` 테이블에 둔다. 스키마 버전은 `user_version`으로 표시한다. 서버가 응답할 때 score 반올림(소수 둘째 자리), `max_rank` 밖 rank의 -1 처리, 정답 판정, 초성 힌트(hint 0)를 적용한다
  (B) Airflow가 지금 Redis와 같은 가공값을 넣는다. 반올림된 score, -1 rank, 정답 표시값(`"answer"`) 행, 초성 행
선택: A
근거: B의 가공값은 Redis가 문자열만 담을 수 있어서 생긴 형태다. B는 `max_rank` 같은 게임 규칙이 Airflow와 서버 양쪽에 생겨 어긋날 수 있고, 규칙을 바꾸면 이미 만든 `.db`를 모두 다시 만들어야 한다. A는 Airflow가 퀴즈 데이터를, 서버가 게임 규칙을 맡아 책임이 나뉜다. 응답 시점의 가공 비용은 숫자 비교·반올림 수준이고, 지금도 Redis 문자열을 쪼개 숫자로 바꾸고 있다. 응답 형식은 바뀌지 않는다. 2026-12-18 사용자가 A를 골랐다
영향: `quiz_builder.py`와 `RedisQuizData` 직렬화는 없어진다. `game/v2/service.py`의 guess·hint·give_up, worker별 정답 캐시(파일을 열 때 읽고 다시 열 때 갱신), Airflow `.db` 빌더, 서버 검증 범위
상태: superseded by Dec-26 (rank를 원본 1..N으로 넣는 부분만), superseded by Dec-34 (score 반올림 부분만). -1 표시·정답 판정·초성 힌트를 서버가 적용하는 원칙은 유효

### Dec-11. 서버 검증은 바이트 수 일치와 읽기 확인 두 가지만 하고, 내용 검증은 Airflow가 한다
영향도: significant · 출처: ai-suggested

문제: 업로드된 `.db`를 반영하기 전에 서버가 무엇을 검사할 것인가
옵션
  (A) 넓게 검사한다. 바이트 수, `quick_check`, `user_version`·UNIQUE 인덱스, quiz 행과 날짜, 정답 한글·scores 미포함, 단어 수와 rank 1..N 연속, 전체 단어 한글 스캔(로컬 합계 약 160ms)
  (B) 반영되면 모든 유저의 게임이 깨지는 경우만 막는다. 받은 바이트 수 = `Content-Length`, 그리고 게임이 쓰는 쿼리로 정답 행과 rank 1 행을 읽으면서 파일 안 날짜 = URL 날짜를 비교한다
  (C) B에서 파일 안 날짜를 없애 URL만 기준으로 삼는다
선택: B
근거: 기준은 "이 검사가 없으면 망가진 파일이 조용히 반영되어 그 날짜의 게임 전체가 깨지는가"다. 잘린 파일은 바이트 수가, 스키마 불일치·WAL에 남아 빈 테이블·SQLite가 아닌 파일은 읽기 확인이, 다른 날짜의 퀴즈를 잘못 올린 경우는 날짜 비교가 막는다. 셋 다 비용이 거의 없다. A의 나머지 항목은 퀴즈 내용의 정합성이라 Airflow가 업로드 전에 검사하고(한글은 CHECK 제약으로 빌드 때 막는다), 빠져도 일부 요청만 실패하며 다시 올려 고칠 수 있다. `quick_check`는 바이트 수와 TCP로 대부분 대체된다. C는 날짜 불일치 실수를 없애지 못하고 감지만 못 하게 만들어, 다른 날의 정답이 조용히 반영된다. 2026-12-18 사용자가 B를 골랐다
영향: admin 업로드 서비스, Airflow 업로드 전 검증(한글, 정답 제외, 단어 수 ≥ `max_rank`, rank 1..N 연속, `journal_mode=DELETE`). 기존 `validator.validate_quiz`는 없어진다
상태: superseded by Dec-22

### Dec-12. 업로드는 과거 날짜만 거부하고, 오늘 날짜는 핫픽스용으로 허용한다
영향도: local · 출처: user-suggested

문제: 업로드 API가 어떤 날짜를 받을 것인가
옵션
  (A) 미래 날짜만 받는다. 열려 있는 파일이 바뀌지 않으니 다시 여는 로직이 필요 없다
  (B) 지금처럼 과거 날짜만 거부하고 오늘 날짜는 받는다. 미래 날짜만 올리는 건 Airflow 쪽 규칙으로 둔다
선택: B
근거: 오늘 날짜 덮어쓰기는 잘못 등록된 퀴즈를 당일에 고치는 핫픽스용으로 일부러 열어 둔 것이다. 하루 도중 정답이 바뀌면 이미 푼 유저 기록과 어긋나지만, 퀴즈가 틀린 상황에서는 고치는 쪽이 낫다. 평소 등록은 Airflow가 미래 날짜만 호출해서 오늘 파일이 바뀌지 않는다. 과거 날짜 거부는 기존 동작이고 비용이 없어 유지한다. 2026-12-18 사용자가 B를 정했다
영향: admin 업로드 서비스의 날짜 검사. 오늘 날짜를 반영한 뒤 worker 처리는 Dec-13
상태: active

### Dec-13. 오늘 파일이 교체되면 앱 재시작으로 반영한다
영향도: local · 출처: user-suggested

문제: worker가 열어 둔 날짜의 파일이 `os.replace`로 교체되었을 때 새 파일을 어떻게 읽게 할 것인가
옵션
  (A) 연결을 재사용하고 요청마다 `os.stat`으로 inode를 비교해 바뀌면 다시 연다(로컬 측정 stat 약 1.8μs)
  (B) 요청마다 연결을 새로 연다(로컬 측정 약 90μs, 정답도 매번 읽는다)
  (C) 감지하지 않는다. 오늘 파일을 교체하면 앱을 재시작한다
  (D) Redis pub/sub으로 모든 worker에 알린다
선택: C
근거: rename은 경로가 가리키는 inode만 바꾸고, 열린 연결은 예전 inode를 계속 읽는다(로컬에서 교체 후 옛 연결 384,310행, 새 연결 0행으로 확인). 그래서 연결을 재사용하면 감지가 필요하다. 하지만 열린 파일이 바뀌는 경우는 오늘 날짜 핫픽스(Dec-12)뿐이고 1년에 한 번 있을까 말까 하다. 이를 위해 모든 요청에 비용과 코드를 더하지 않는다. 미래 날짜 파일은 아직 아무도 열지 않아서 교체해도 문제가 없다. A·B는 평소 요청마다 비용이 들고, D는 구독 태스크와 재연결 처리가 필요하다. 감수하는 위험: 재시작 전까지 오늘 파일을 이미 연 worker는 옛 정답을, 아직 열지 않은 worker는 새 정답을 써서 worker끼리 답이 다를 수 있다. 재시작을 잊지 않도록 오늘 날짜 업로드가 반영되면 WARNING 로그를 남긴다. 2026-12-18 사용자가 C를 정했다. 2026-12-20 추가(ai-suggested): admin API로 연결만 다시 여는 안도 검토했지만, `uvicorn --workers 2`에서 요청은 worker 하나에만 가서 다른 worker의 연결은 그대로 남는다. 모든 worker에 알리려면 결국 D가 필요하다. 핫픽스가 잦아지거나 재시작 중 몇 초의 중단도 문제가 되면, worker마다 스스로 감지하는 A(필요하면 stat을 1초에 한 번으로 제한)를 다시 본다
영향: `game/repository.py`의 연결·정답 캐시에는 무효화 로직이 없다. admin 업로드 서비스의 WARNING 로그. 핫픽스 runbook(업로드 → `docker-compose restart fastapi`)
상태: active

### Dec-14. 지난 퀴즈 파일은 호스트 cron이 업로드 후 30일 지나면 지운다
영향도: local · 출처: user-suggested

문제: Redis TTL을 대신해 지난 날짜의 `.db` 파일을 언제, 누가 지울 것인가
옵션
  (A) 업로드가 끝날 때 어제보다 이전 날짜 파일을 함께 지운다
  (B) 앱 안 asyncio 스케줄러가 매일 지운다
  (C) 호스트 crontab이 `find <dir> -name '*.db' -mtime +30 -delete`로 지운다
  (D) Airflow가 `DELETE /admin/quizzes/{date}`를 호출한다
선택: C
근거: 디스크에 두면서 용량 걱정이 없어져 천천히 지워도 된다(파일 약 18MB, 하루 하나). C는 앱 코드가 없어 가장 단순하다. mtime은 퀴즈 날짜가 아니라 업로드 시각이라, 7일 앞서 올라간 파일을 `-mtime +7` 이하로 지우면 당일 퀴즈가 지워질 수 있다. 파일은 업로드 후 최대 약 9일 쓰이므로 30일이면 충분히 여유가 있고, 핫픽스로 다시 올리면 mtime이 새로워져 더 안전해진다. 감수하는 점: 서버를 다시 만들 때 crontab을 손으로 다시 등록해야 한다. 잊어도 하루 18MB씩 쌓이는 정도라 늦게 발견해도 괜찮다. A·B는 앱 코드가, D는 API 변경과 Airflow 작업이 든다. 2026-12-18 사용자가 C와 30일을 정했다
영향: 저장 경로는 호스트에서 접근하기 쉬운 bind mount가 맞다. runbook에 crontab 등록을 둔다. 삭제와 별개로 `game/repository.py` 연결 캐시는 새 날짜를 열 때 오늘·어제가 아닌 연결을 닫는다. 열린 연결이 있으면 파일을 지워도 디스크 공간이 반환되지 않고, 재시작 전까지 연결이 매일 쌓이기 때문이다(ai-selected, 이 항목만)
상태: active

### Dec-15. 2단계로 배포해 넘어간다
영향도: significant · 출처: ai-suggested

문제: Redis 퀴즈에서 SQLite 파일로 중단 없이 어떤 순서로 넘어갈 것인가
옵션
  (A) 2단계 배포. 1단계에서 업로드 API만 배포하고 game은 Redis를 계속 읽는다. Airflow가 오늘~+7일 `.db`를 올린다. 2단계에서 파일이 모두 있는지 확인한 뒤 game을 SQLite로 바꾸고 Redis 퀴즈 쓰기와 옛 `PUT /admin/quizzes`를 지운다
  (B) game이 파일이 없으면 Redis를 읽는 폴백을 두고 한 번에 배포한 뒤, 8일 뒤 폴백을 지운다
  (C) 한 번에 배포하고 바로 Airflow로 오늘~+7일을 올린다
선택: A
근거: 1단계 동안 Redis 경로와 SQLite 업로드는 서로 건드리지 않고, 2단계 전에 서버에서 파일을 직접 확인할 수 있다. 2단계를 되돌려도 Redis 퀴즈가 TTL 동안 남아 있어 이전 이미지로 바로 돌아갈 수 있다. B는 임시 폴백 분기와 그것을 지우는 배포가 더 든다. C는 업로드가 끝날 때까지 오늘 퀴즈가 없어 guess가 몇 분간 404가 된다. 2단계 이후 Redis 퀴즈 키는 기존 TTL로 일주일 안에 사라지므로 따로 지우지 않는다. TTL이 없는 `quiz:index`만 마지막에 `DEL`한다. 2026-12-18 사용자가 A를 골랐다
영향: plan의 Phase 구성. 1단계에서 Airflow가 이미 Redis에 등록된 날짜의 `.db`를 같은 정답으로 만들 수 있어야 한다(2026-12-18 사용자가 가능하다고 확인했다)
상태: active

### Dec-16. `GET /admin/quizzes/answers`와 `DELETE /admin/quizzes/{date}`는 파일 기반으로 유지하고, 삭제는 미래 날짜만 허용한다
영향도: local · 출처: ai-suggested

문제: Redis를 쓰던 정답 조회·삭제 API를 SQLite 전환 후 어떻게 할 것인가
옵션
  (A) 둘 다 파일 기반으로 유지한다. GET은 어제 이후 날짜의 `.db`만 열어 quiz 행을 읽고, DELETE는 파일을 지운다
  (B) 둘 다 없애고 서버에서 SSH로 처리한다
  (C) GET만 유지한다
  삭제 허용 범위: (가) 지금처럼 오늘만 거부 (나) 미래 날짜만 허용
선택: A, 나
근거: GET은 1단계에서 Airflow가 이미 등록된 날짜의 정답을 받을 때와 2단계 전에 파일이 모두 있는지 확인할 때 쓴다(Dec-15). 파일이 30일 남으므로(Dec-14) 어제 이후만 돌려줘야 응답 의미가 지금과 같다. DELETE는 잘못 올린 미래 퀴즈를 SSH 없이 지우는 데 쓴다. 연결은 worker가 그 날짜의 첫 요청에서 열고, game은 오늘·어제만 받는다. 어제 파일을 지우면 이미 연 worker는 옛 inode를 계속 읽고 아직 열지 않은 worker는 404를 내 결과가 갈린다. Redis에서는 없던 문제라 (가)를 (나)로 좁힌다. 과거 파일은 cron이 지우므로 손으로 지울 일이 없다. 결과적으로 과거·오늘 파일은 업로드·삭제로 바뀌지 않고, 예외는 오늘 핫픽스 업로드(Dec-12, Dec-13) 하나다. 2026-12-18 사용자가 A와 (나)를 골랐다
영향: admin repository·service의 `read_all_answers`·`delete_quiz`, `validate_delete_date`(오늘 거부 → 오늘·과거 거부). 기존 동작 변경이다
상태: superseded by Dec-23

### Dec-17. 퀴즈 파일은 저장소의 `./quiz-data`(컨테이너 `/data/quizzes`)에 bind mount로 두고, 업로드 임시 파일은 요청마다 다른 이름으로 같은 디렉터리에 쓴다
영향도: local · 출처: ai-suggested

문제: `.db` 파일과 업로드 임시 파일을 어디에, 어떤 이름으로 둘 것인가
옵션
  (A) 저장소 기준 bind mount `./quiz-data:/data/quizzes`. 경로는 설정값 `quiz_dir`. 파일은 `YYYY-MM-DD.db`, 임시 파일은 같은 디렉터리의 `YYYY-MM-DD.db.<uuid>.tmp`
  (B) `./fastapi/` 아래에 둔다(소스 마운트를 그대로 쓴다)
  (C) named volume
선택: A
근거: 다른 서비스(`./redis/data`, `./certbot/conf`)와 같은 방식이라 호스트에서 cron과 수동 확인이 쉽다. B는 소스와 데이터가 섞이고, C는 호스트 경로가 `/var/lib/docker/volumes/...`라 cron과 확인이 불편하다. `os.replace`가 원자적이려면 임시 파일이 같은 파일 시스템에 있어야 해서 같은 디렉터리에 쓴다. 지금 Redis 구현은 임시 키 이름이 날짜마다 고정이라 같은 날짜 업로드가 겹치면 서로 덮어쓴다. 요청마다 다른 이름을 주면 비용 없이 막힌다. 2026-12-18 사용자가 A를 골랐다
영향: `docker-compose.yml` fastapi volumes, `config.py`와 `.env.example`의 `quiz_dir`, `.gitignore`에 `quiz-data/`. Dec-14 cron은 `find <repo>/quiz-data -type f -mtime +30 -delete`로 보완한다(실패한 업로드의 `.tmp`도 지운다, 파일이 root 소유라 `sudo crontab`에 등록)
상태: superseded by Dec-24

### Dec-18. 업로드 경로는 `PUT /admin/quizzes/{date}`로 두고, Nginx에 이 경로 전용 location을 추가한다
영향도: local · 출처: ai-suggested

문제: 본문이 JSON에서 `.db` 바이너리로 바뀌면서 날짜를 어디서 받을 것인가, 그리고 Nginx 본문 크기 제한을 어떻게 맞출 것인가
옵션
  (A) 날짜를 경로에 둔다(`PUT /admin/quizzes/{date}`). Nginx에 `location ~ ^/admin/quizzes/[0-9]{4}-[0-9]{2}-[0-9]{2}$`를 추가해 `client_max_body_size 50M`을 준다
  (B) `PUT /admin/quizzes`를 유지하고 날짜는 파일 안 quiz 행에서 읽는다. Nginx는 그대로 둔다
  (C) `PUT /admin/quizzes?date=...`. Nginx는 그대로 두지만 1단계에서 옛 JSON `PUT`과 메서드·경로가 겹친다
선택: A
근거: 기존 `location = /admin/quizzes`는 정확히 일치하는 경로에만 적용되어, 새 경로를 그대로 두면 전역 1M 제한으로 413이 난다. A는 Nginx 블록 하나로 끝나고, 1단계에서 옛 JSON `PUT`과 공존하며(Dec-15), 받기 전에 임시 파일 이름을 정할 수 있고, URL 날짜로 Dec-11의 날짜 비교를 한다. `DELETE /admin/quizzes/{date}`와 모양도 같다. B는 1단계에 Content-Type 분기가 필요하고 날짜 비교 검사가 빠진다. C는 B의 공존 문제에 더해 PUT과 DELETE의 모양이 어긋난다. 요청 버퍼링은 기본값(on)을 유지해 Nginx가 느린 업로드를 다 받은 뒤 로컬로 빠르게 넘기게 한다(worker를 붙잡지 않고 `Content-Length`도 붙는다). 경로는 Dec-8 때 함께 제안했지만 따로 묻지 않았던 부분이라 여기서 확정한다. 2026-12-18 사용자가 A를 골랐다. regex와 prefix(`/admin/quizzes/`) 중 regex는 제가 고른 세부 사항이다(ai-selected, 이 항목만)
영향: `nginx/newmantle.conf`(1단계에 추가, 옛 `location = /admin/quizzes`는 2단계에 삭제), admin 라우터
상태: superseded by Dec-21

### Dec-19. `.db`는 `journal_mode=OFF`, `synchronous=OFF`로 빌드하고, 서버는 기본 PRAGMA로 읽는다
영향도: local · 출처: user-suggested

문제: 퀴즈 파일을 만들 때와 읽을 때 SQLite를 어떻게 설정할 것인가
옵션
  (A) 빌드는 `journal_mode=DELETE`, 읽기는 `mode=ro&immutable=1`에 기본 PRAGMA
  (B) 빌드는 `journal_mode=OFF`, `synchronous=OFF`, 읽기는 A와 같다
  (C) WAL 모드로 빌드하고 읽는다
선택: B
근거: 서버는 퀴즈 파일에 쓰지 않고, Airflow는 임시 파일에 한 번만 쓴다. 빌드가 실패하면 파일을 지우고 다시 만들면 되므로 롤백할 일이 없어 journal이 필요 없다. 계약에 필요한 조건은 "WAL이 아님"뿐이고 OFF와 DELETE 모두 헤더를 rollback 모드로 둔다. C는 WAL 설정이 헤더에 남아 받는 쪽도 WAL로 열리고, `immutable=1` 연결은 `-wal` 파일을 보지 않아 checkpoint되지 않은 데이터가 사라진다. WAL의 장점인 읽기·쓰기 동시성도 쓰기가 없는 서버에서는 의미가 없다. 읽기 쪽 `cache_size`, `mmap_size`는 1GB 서버에서 키우면 손해라 기본값을 쓴다. 2026-12-18 사용자가 OFF를 골랐다
영향: `.db` 계약(plan Context), Airflow 빌더와 업로드 전 검증(Dec-11의 `journal_mode=DELETE` 확인은 "WAL 아님" 확인으로 읽는다), `docs/rules/quiz-sqlite.md`
상태: superseded by Dec-27 (읽기 쪽 `cache_size`·`mmap_size`만. 빌드 설정과 WAL 금지는 유효)

### Dec-20. 업로드 API는 `Content-Length`를 필수로 받고, 응답은 옛 `PUT`과 같은 `{date: answer}` 모양으로 둔다
영향도: local · 출처: ai-selected

문제: 업로드 API의 요청 헤더 요구와 응답 모양을 어떻게 둘 것인가
옵션
  (A) `Content-Length`를 필수 헤더로 받는다(없으면 FastAPI 기본 422). 응답은 파일의 quiz 행으로 만든 `{date: {word, tag, description}}`
  (B) `Content-Length` 없는 chunked 요청도 받고 바이트 수 비교를 건너뛴다. 응답은 빈 본문
선택: A
근거: Dec-11의 바이트 수 비교는 `Content-Length`가 있어야 성립한다. Nginx는 요청 버퍼링(Dec-18)으로 `Content-Length`를 붙여 넘기므로 정상 경로에서는 항상 있다. B는 잘린 파일을 막는 검사가 조건부가 된다. 응답을 옛 `PUT /admin/quizzes`와 같게 두면 Airflow가 결과를 로그로 남기는 코드를 그대로 쓸 수 있다. 같은 이유로 `quiz_dir` 기본값은 컨테이너 경로 `/data/quizzes`로 둬 prod `.env`를 고치지 않아도 동작하게 했다. 게임이 Phase 2에서 쓸 조회 쿼리는 `app/features/common/quiz_db.py`에 두고 업로드 검증이 같은 쿼리를 쓴다
영향: `admin/routers.py`의 `upload_quiz`, `cores/config.py`, Airflow DAG(헤더·응답 처리), Phase 2 `game/repository.py`
상태: superseded by Dec-21

### Dec-21. `.db`는 Airflow가 SFTP로 퀴즈 디렉터리에 직접 올린다
영향도: significant · 출처: user-suggested

문제: Airflow가 만든 `.db`를 서버에 어떻게 전달할 것인가(Dec-8을 다시 정한다)
옵션
  (A) 업로드 API `PUT /admin/quizzes/{date}`(Dec-8, Dec-18, Dec-20)
  (B) SFTP. 같은 디렉터리에 `YYYY-MM-DD.db.<uuid>.tmp`로 `put(confirm=True)`한 뒤 `posix_rename`으로 `YYYY-MM-DD.db`에 덮어쓴다. 실패하면 임시 파일을 지운다
  (C) `rsync`
선택: B
근거: Airflow는 이미 게임 로그를 받으려고 SSH 키로 서버에 접속해 SFTP와 SSH 명령을 쓰고 있다. 그래서 Dec-8에서 SSH 쪽 옵션을 버린 이유(서버를 다시 만들 때 키를 손으로 설치하는 부담, 넓어지는 권한)는 이미 치른 비용이다. B는 업로드가 앱 프로세스를 거치지 않아, 이 작업의 출발점인 "등록 작업이 worker 안에서 돌아 guess가 멈추는 문제"가 구조적으로 사라진다. 업로드 라우터·서비스, Nginx 전용 location과 본문 크기 제한, 스트리밍·fsync 코드와 테스트도 필요 없다. 무결성은 `confirm=True`의 원격 크기 비교(잘린 파일)와 SSH MAC(전송 중 손상)이 맡는다. SFTP v3의 기본 `rename`은 대상이 있으면 실패해 같은 날짜 upsert와 오늘 핫픽스가 깨지므로, OpenSSH 확장 `posix-rename@openssh.com`(paramiko `posix_rename`)을 쓴다. 임시 파일을 같은 디렉터리에 두는 것은 rename이 원자적이려면 같은 파일 시스템이어야 하기 때문이고, 요청마다 다른 이름을 줘 같은 날짜 업로드가 겹쳐도 서로 덮어쓰지 않게 한다. fsync는 하지 않는다. paramiko가 `fsync@openssh.com`를 직접 지원하지 않고, 인스턴스가 사라지면 어차피 Airflow 재실행으로 복구한다. A는 앱 안에서 받으므로 업로드 중 guess p99를 따로 측정·관리해야 하고 코드가 많다. C는 원자적 교체와 체크섬을 자동으로 주지만, 날짜마다 새 파일이라 델타 전송 이득이 없고 양쪽에 `rsync` 바이너리와 별도 서브프로세스 호출이 필요하다. 2026-12-18 사용자가 B로 확정했다
영향: Dec-8·Dec-18·Dec-20 대체. 업로드 API 코드(`upload_quiz`, `quiz_file_repo.py`, `validate_upload_date`·`validate_quiz_file`, `test_quiz_upload.py`)와 Nginx regex location은 만들지 않는다. Dec-20에서 정한 `quiz_dir` 기본값 `/data/quizzes`와 `common/quiz_db.py`의 공용 쿼리는 그대로 쓴다. Dec-12의 날짜 규칙(과거 거부, 오늘은 핫픽스로 허용)은 Airflow가 지킨다. Dec-13의 재시작은 유지하되 서버의 WARNING 로그 대신 Airflow가 오늘 날짜를 올린 뒤 같은 SSH 연결로 `docker-compose restart fastapi`를 실행한다. Dec-15의 1단계는 "업로드 API 배포"에서 "파일 조회 API 배포와 Airflow SFTP 업로드"로 바뀐다. 검증은 Dec-22, 조회·삭제는 Dec-23, 디렉터리 권한은 Dec-24
상태: superseded by Dec-30 (재시작을 Airflow가 실행하는 부분만. SFTP 직접 업로드는 유효)

### Dec-22. 반영 전 서버 검증은 두지 않는다. Airflow가 올리기 전에 로컬 파일을 검사하고, 올린 뒤 `GET /admin/quizzes`로 확인한다
영향도: significant · 출처: ai-suggested

문제: 서버가 파일을 받지 않게 되면서(Dec-21) 업로드된 `.db`를 무엇으로 검증할 것인가(Dec-11을 다시 정한다)
옵션
  (A) 반영 전 서버 검증을 유지한다. SFTP로 임시 파일까지 올리고, 서버 API가 검사한 뒤 rename한다
  (B) 반영 전 서버 검증 없이, Airflow가 올리기 전에 로컬 파일을 검사하고 올린 뒤 서버 조회 API로 확인한다
  (C) 올린 뒤 확인도 하지 않는다
선택: B
근거: Dec-11의 세 검사 중 바이트 수는 SFTP 크기 비교와 SSH MAC이 대신한다. 도착한 파일이 로컬 파일과 같다는 것이 보장되므로, SQLite가 아닌 파일·WAL·날짜 불일치는 Airflow가 로컬에서 검사한 결과가 서버에서 검사한 결과와 같다. 보내는 쪽이 막지 못하는 것은 서버 코드가 기대하는 스키마와 빌더가 어긋나는 경우 하나다. 평소 업로드는 모두 미래 날짜라 그 날짜가 오기 전에는 아무도 파일을 읽지 않는다. 그래서 rename 뒤에 확인해도 반영 전에 확인한 것과 효과가 같고, 문제가 보이면 그 날짜 전에 다시 올리면 된다. 반영 즉시 사용자에게 보이는 경우는 오늘 날짜 핫픽스뿐이고, 사람이 직접 재시작까지 하는 드문 작업이라 그 자리에서 확인한다. A는 이 드문 경우 하나를 위해 admin 쓰기 API와 테스트를 다시 들인다. C는 스키마 불일치를 그 날짜 게임에서야 알게 된다. 올린 뒤 확인은 서버의 실제 조회 쿼리로 quiz 행과 rank 1 행을 읽는 `GET /admin/quizzes`(Dec-23)로 하고, Airflow는 응답의 정답이 자기가 만든 정답과 같은지 비교한다. 이 비교로 날짜를 잘못 붙여 올린 경우도 드러난다. 2026-12-18 사용자가 B로 확정했다
영향: Dec-11 대체. Airflow 업로드 전 검증(한글, 정답 제외, 단어 수 ≥ `max_rank`, rank 1..N 연속, WAL 아님, quiz 행 날짜 = 파일 이름 날짜)과 업로드 뒤 GET 비교. 서버의 `validate_quiz_file`은 만들지 않는다. 기존 `validator.validate_quiz`는 Phase 2에서 지운다
상태: active (`GET /admin/quizzes`가 rank 1 행을 읽는 부분만 Dec-37로 대체)

### Dec-23. 파일 조회는 `GET /admin/quizzes`로 새로 두고, `DELETE /admin/quizzes/{date}`는 없앤다
영향도: local · 출처: ai-suggested

문제: Redis를 쓰던 정답 조회·삭제 API를 SFTP 직접 업로드(Dec-21)에 맞춰 어떻게 할 것인가(Dec-16을 다시 정한다)
옵션
  경로: (A) 새 경로 `GET /admin/quizzes` (B) `GET /admin/quizzes/answers`를 그대로 두고 파일을 읽게만 바꾼다
  삭제: (가) 없애고 SFTP `remove`로 지운다 (나) Dec-16대로 파일 기반으로 유지한다
  Redis 퀴즈 key가 사라졌는지 확인: (1) Phase 3에서 SSH로 `redis-cli --scan --pattern 'quiz:*'` (2) Redis를 읽는 옛 GET을 Phase 3까지 남긴다
선택: A, 가, 1
근거: 새 GET은 정답만이 아니라 날짜별 quiz 행(정답·tag·설명)을 돌려주고, 파일이 읽히는지 확인하는 역할(Dec-22)도 하므로 `answers`라는 이름이 맞지 않는다. `/admin/quizzes`는 날짜별 퀴즈 목록이라는 뜻이다. 1단계 동안 옛 JSON `PUT /admin/quizzes`와 경로가 같지만 메서드가 달라 겹치지 않는다. 경로를 나누면 1단계 동안 옛 `GET /admin/quizzes/answers`(Redis)와 새 GET(파일)이 함께 있을 수 있다. Airflow는 옛 GET으로 Redis에 이미 등록된 정답을 받아 같은 정답으로 `.db`를 만들고(Dec-15), 새 GET으로 올린 파일을 확인한다. 옛 GET은 Redis 퀴즈 코드와 함께 Phase 2에서 지운다. B는 1단계에 Redis 조회와 파일 조회를 함께 둘 수 없다. DELETE는 SSH 없이 지우려고 남긴 API였는데(Dec-16), Airflow가 이미 SSH를 쓰므로 업로드와 같은 SFTP로 지우면 파일 쓰기 경로가 하나로 모인다. 미래 날짜만 지운다는 규칙(Dec-16의 (나))은 Airflow가 지킨다. Redis 확인은 (1)이 `scores`·`ranking` key까지 모두 보여준다. (2)는 `quiz:index`에 있는 정답 key만 보여서 다른 key가 남아도 모르고, Phase 3에서 배포가 한 번 더 필요하다. 2026-12-18 사용자가 A, 가, 1을 골랐다. GET의 세부 동작(어제 이후 날짜 파일만 읽기, 응답 모양을 옛 GET과 같은 `{date: {word, tag, description}}`로 두기, 읽지 못하는 파일이 있으면 그 날짜를 담아 500을 돌려주기)은 제가 고른 사항이다(ai-selected, 이 항목만)
영향: Dec-16 대체. admin 라우터·서비스에 파일 기반 `read_quizzes`(Phase 1), 옛 `read_all_answers`·`delete_quiz`·`validate_delete_date`·`fetch_all_answers` 삭제(Phase 2), Airflow DAG의 확인·삭제 처리, Phase 3 완료 기준
상태: active

### Dec-24. 퀴즈 디렉터리는 SSH 사용자 소유로 미리 만들고, 컨테이너에는 읽기 전용으로 mount한다
영향도: local · 출처: ai-selected

문제: 앱이 아니라 SSH 사용자가 파일을 쓰게 되면서(Dec-21) `quiz-data/`의 소유권과 mount를 어떻게 둘 것인가(Dec-17을 다시 정한다)
옵션
  (A) 위치는 Dec-17대로 `./quiz-data:/data/quizzes`. 호스트에서 SSH 사용자 소유로 미리 만들고, 컨테이너 mount는 `:ro`
  (B) Dec-17대로 root 소유·읽기 쓰기 mount를 두고, SFTP 사용자에게 쓰기 권한을 따로 준다
선택: A
근거: 앱은 퀴즈 파일에 쓰지 않으므로 `:ro`가 실제 동작과 맞고, 앱 버그로 파일이 바뀌는 일을 막는다. 디렉터리가 없을 때 docker가 만들면 root 소유가 되어 SFTP로 쓸 수 없으므로 배포 전에 만들어 둔다. 파일이 SSH 사용자 소유가 되어 Dec-14의 cron도 `sudo` 없이 그 사용자의 crontab에 둘 수 있다. 실패한 업로드의 `.tmp`도 같은 cron(`-type f -mtime +30`)이 지운다. B는 쓰지 않는 쓰기 권한을 앱에 남기고, root 소유 디렉터리에 다른 사용자의 쓰기를 허용하는 설정이 따로 든다
영향: Dec-17 대체(위치·파일 이름은 그대로). `docker-compose.yml` mount에 `:ro`, 서버 준비 절차(`mkdir quiz-data`와 소유권), Dec-14 crontab 위치. 2026-12-18 사용자 지적으로 컨테이너 경로를 `quiz_dir` 환경변수 대신 로그 경로처럼 코드 상수(`common/quiz_db.py`의 `QUIZ_DIR`)로 둔다. 환경마다 달라지는 값이 아니고 mount 대상과 짝을 이루는 값이다
상태: superseded by Dec-29 (디렉터리를 만드는 방법만. `:ro` mount와 위치는 유효)

### Dec-25. `.db` 스키마: `scores`는 `WITHOUT ROWID`, `quiz`는 `date` PK에 `answer` 열, 모든 열 `NOT NULL`, 서버는 `WHERE date = ?`와 `immutable=1`로 읽는다
영향도: significant · 출처: user-suggested

문제: Dec-10의 `.db` 계약에서 비어 있던 제약(NULL, 한 행, 날짜 불일치)과 테이블 구조를 어떻게 정할 것인가
옵션
  (A) 지금 계약대로 둔다. `quiz(date, word, tag, description)`에 제약 없음, `scores`는 일반 테이블
  (B) `quiz`에 `id INTEGER PRIMARY KEY CHECK (id = 1)`을 두어 한 행을 강제한다
  (C) `quiz(date TEXT PRIMARY KEY, answer, tag, description)`에 모두 `NOT NULL`, 서버는 파일 이름의 날짜로 `WHERE date = ?` 조회. `scores`는 `WITHOUT ROWID`
선택: C
근거: A는 `tag`·`description`이 NULL인 파일이 오면 `GET /admin/quizzes`가 정한 500(날짜 포함)이 아니라 처리되지 않은 Pydantic 오류로 실패하고, 다른 날짜의 quiz를 넣은 파일을 서버가 알아채지 못한다. B의 `INTEGER PRIMARY KEY`는 rowid 별칭이라 성능 이득이 없고, 한 행짜리 테이블이라 따질 성능도 없다. C는 `WHERE date = ?`로 읽어서 다른 날짜의 행이 든 파일이 "quiz 없음"으로 드러나고, 다른 날짜의 행이 더 있어도 읽지 않으니 한 행 제약이 따로 필요 없다. 아직 배포 전이라 `NOT NULL`을 지금 넣어도 비용이 없다. 열 이름은 `word` 대신 `answer`로 둔다(`scores.word`와 구분되고 뜻이 바로 보인다). `scores`를 `WITHOUT ROWID`로 두면 word 인덱스와 테이블 본체 두 B-tree가 하나로 합쳐진다. 합성 38만 단어로 잰 크기는 일반 테이블 17.9MB → 10.1MB이고, guess가 고르게 흩어지므로 캐시에 올라오는 페이지도 대략 절반이 된다. `quiz`는 한 행이라 `WITHOUT ROWID` 이득이 없어 일반 테이블로 둔다. `word NOT GLOB '*[^가-힣]*'` CHECK는 유지한다. CHECK는 INSERT 때만 계산되고 INSERT는 Airflow 데스크톱에서만 일어나므로, 서버의 SELECT에는 비용이 없다(연결을 열 때 스키마 문장 파싱만 µs 단위). 서버 연결은 `mode=ro&immutable=1`로 연다. 파일은 그 자리에서 고쳐지지 않고 rename으로만 교체되므로 잠금·변경 감지가 필요 없다. 아직 배포 전이라 `user_version`은 1로 둔다. 2026-12-19 사용자가 `NOT NULL`, `date` PK, `answer` 열 이름, `WITHOUT ROWID`, `immutable=1`을 골랐다. GLOB 유지와 `quiz`를 일반 테이블로 두는 것은 제가 추천했고 사용자가 반대하지 않은 사항이다
영향: plan Context의 `.db` 계약, `docs/rules/quiz-sqlite.md`, `common/quiz_db.py`(`SELECT_QUIZ_SQL`, `QuizRow`, `open_readonly`), Airflow 빌더와 업로드 전 검증, Dec-6(rank 인덱스는 Dec-26의 부분 인덱스로 바뀜)
상태: active

### Dec-26. 순위 공개 범위(max_rank)는 퀴즈 데이터로 보고 Airflow가 파일에 담는다. 범위 밖 rank는 NULL이고, 서버는 max_rank 설정을 갖지 않는다
영향도: significant · 출처: user-suggested

문제: max_rank를 서버 설정으로 둘 것인가, 퀴즈를 만드는 쪽(Airflow)이 정해 파일에 담을 것인가
옵션
  (A) Dec-10대로 파일에 rank 1..N을 모두 넣고, 서버가 `configs.max_rank`로 범위 밖을 -1로 바꾸고 hint 요청을 `Path(le=max_rank)`로 막는다
  (B) Airflow가 rank를 1..max_rank까지만 넣고 나머지는 NULL로 둔다. rank 인덱스는 `WHERE rank IS NOT NULL` 부분 인덱스. 서버는 NULL을 -1로 바꾸고, hint는 `WHERE rank = ?`로 찾아서 행이 없으면 422(`Invalid hint request`)를 돌려준다
선택: B
근거: 몇 위까지 공개할지는 퀴즈 설정이라 퀴즈를 만드는 쪽에 두는 것이 맞다. A는 같은 값을 서버 환경변수와 Airflow가 따로 알아야 하고, 바꿀 때 서버도 다시 배포해야 한다. B는 기준이 파일 하나라 어긋날 수 없고, 날짜마다 다른 값도 쓸 수 있다. 퀴즈 로직(단어, 점수, 순위, 공개 범위)은 Airflow와 파일이, 게임 로직(정답 판정, 반올림, 범위 밖 -1 표시, 초성 힌트, 날짜 접근 규칙)은 서버가 맡도록 경계를 분명히 한다. B는 범위 밖 hint 요청도 DB 조회를 거치지만, 프론트가 정상 동작하면 그런 요청은 거의 없고 지금 validation으로 걸러지는 수도 매우 적다. 조회는 부분 인덱스 탐색 한 번이다(`EXPLAIN QUERY PLAN`으로 인덱스 사용 확인). 부분 인덱스로 rank 인덱스가 max_rank 행만 담아 파일이 23.5MB → 17.9MB로 준다(합성 데이터). 범위 밖 hint의 상태 코드는 API 문서의 422를 유지하고, 본문만 FastAPI 기본 validation 형식에서 날짜 오류와 같은 `{"detail": "Invalid hint request"}`로 바뀐다. 2026-12-19 사용자가 B와 422 유지를 골랐다
영향: Dec-10의 rank 부분을 대체한다(원본 1..N → 1..max_rank, 나머지 NULL. 반올림·초성 힌트는 그대로 서버). Dec-6의 rank 인덱스는 부분 인덱스가 된다. Phase 2: `configs.max_rank`와 `Path(le=max_rank)` 제거, game service가 NULL을 -1로 표시하고 없는 rank를 도메인 예외로 내기, `docs/api/game-v2.md`의 422 본문 갱신. 1단계 동안 옛 Redis 빌더·validator는 `configs.max_rank`를 계속 쓴다. Airflow 업로드 전 검증: rank가 1..max_rank로 이어지고 나머지는 NULL인지
상태: active

### Dec-27. 읽기 연결은 `mmap_size`를 64MB로 켜고, `cache_size`는 기본값으로 둔다
영향도: local · 출처: user-suggested

문제: 서버가 퀴즈 파일을 읽을 때 SQLite cache와 mmap을 어떻게 설정할 것인가(Dec-19의 읽기 쪽을 다시 정한다)
옵션
  (A) Dec-19대로 기본값(`cache_size` 약 2MB, `mmap_size` 0)
  (B) `cache_size`를 파일보다 크게(64MB), mmap은 끈다
  (C) `mmap_size` 64MB, `cache_size` 기본값
  (D) `mmap_size` 256MB, `cache_size` 기본값
선택: C
근거: Dec-19는 `cache_size`와 `mmap_size`를 함께 "1GB 서버에서 키우면 손해"로 묶었지만, 이 이유는 `cache_size`에만 맞는다. `cache_size`는 OS page cache에 있는 페이지를 연결마다 힙에 한 벌 더 복사하고, mmap은 page cache를 그대로 매핑해 복사도 중복도 없다. `mmap_size` 기본값은 0이라 켜야 동작한다(로컬 SQLite 3.37.2와 테스트 컨테이너에서 확인). 로컬 측정(2026-12-19, 합성 38만 단어 10.1MB, page cache에 올린 상태, 3~5회 중앙값)에서 PK 조회는 A 3.71μs, B 2.84μs, C 2.87μs였고, 연결 하나가 전체 페이지를 읽은 뒤 힙은 A +2.8MB, B +11.1MB, C +1.1MB 늘었다. 3배(114만 단어, 30.5MB)에서는 A 3.98μs, B 3.08μs, C 3.06μs, 힙은 A +5.1MB, B +34.4MB, C +3.4MB였다. B는 속도가 C와 같으면서 연결마다 파일 크기만큼 힙을 써서, worker 2개 × 연결 2개(오늘·어제)면 3배 풀에서 약 140MB가 된다. 파일 10.1MB 기준 SQLite cache(약 500페이지)는 내부 노드 19페이지는 늘 담지만 리프 2,460페이지 중 약 20%만 담아, A에서는 대부분의 조회가 page cache에서 리프 한 장을 복사한다. 이 복사가 C에서 줄어드는 약 0.8μs다. 요청 전체에 비하면 작은 이득이지만 메모리 비용이 없다. `mmap_size`는 할당량이 아니라 상한이다. 256MB로 설정해도 매핑은 파일 크기(10.2MB)만 잡혔고 힙은 늘지 않았다. D와 C는 실제 메모리가 같은데, 1GB 서버에서 숫자가 덜 오해를 사고 3배 풀(약 30MB)까지 전부 매핑되는 C를 골랐다. 상한을 넘는 부분은 원래대로 `pread`로 읽혀 동작이 틀어지지 않는다. 위험은 매핑된 파일을 그 자리에서 자르면 worker가 `SIGBUS`로 죽는다는 것이다. Python에서 이 신호는 요청 단위 예외로 바꿀 수 없다. 하지만 교체는 rename으로만 하고(Dec-21) 컨테이너 mount는 `:ro`라서(Dec-24), 임시 이름을 거치지 않고 최종 이름에 직접 `put`하는 실수나 디스크 읽기 오류에서만 생긴다. 이때는 mmap이 없어도 그 날짜 조회가 실패하므로, 차이는 장애가 "요청마다 500"이냐 "worker 재시작"이냐뿐이다. rename 교체는 여기에 해당하지 않는다. 2026-12-20 로컬에서 mmap을 켠 연결로 확인했다. rename 뒤 같은 연결은 옛 inode(`/proc/self/maps`에 `(deleted)`)를 끝까지 정상으로 읽었고, 새 연결은 새 파일을 읽었다. 열린 파일을 그 자리에서 비우고 읽은 프로세스만 `SIGBUS`(반환 코드 -7)로 끝났다. 2026-12-19 사용자가 mmap을 켜자고 제안했고 64MB를 골랐다
영향: Dec-19의 읽기 쪽 대체. `common/quiz_db.py`의 `open_readonly`(`MMAP_SIZE`)라 `GET /admin/quizzes`와 Phase 2 game 연결 캐시 모두에 적용된다. Phase 2 연결 캐시는 `open_readonly`로 열어야 한다. `docs/rules/quiz-sqlite.md`의 읽기 규칙. 단어 풀이 3배를 넘게 커지면 `MMAP_SIZE`를 다시 본다
상태: active

### Dec-28. admin `Validator` 클래스는 Phase 2에서 지우고, 남는 검사는 service 안에 둔다
영향도: local · 출처: ai-suggested

문제: Phase 2에서 옛 PUT·DELETE를 지운 뒤에도 admin `Validator` 클래스를 유지할 것인가
옵션
  (A) 유지하고 `read_quizzes`의 누락 검사(quiz 행, rank 1 행)를 `validate_quiz_file`로 옮긴다
  (B) Phase 2에서 클래스를 지우고, 남는 검사는 지금처럼 service 안에 둔다
선택: B
근거: `Validator`는 `6c18ee0`(2025-10-01)에서 커진 `AdminService`의 무거운 입력 검증(날짜, 한글, 정답 포함, 단어 수, 38만 단어 스캔)을 떼어 내고 따로 테스트하려고 만들었다. 그 검증은 Dec-22로 Airflow로 갔고, Phase 2에서 `validate_quiz`·`validate_delete_date`·`validate_deleted_cnt`와 생성자의 `max_rank`(Dec-26)·`today`가 모두 쓸 곳을 잃는다. A는 상태 없는 클래스에 `if` 두 개짜리 메서드 하나를 남기려고 DI 연결과 생성자 인자를 유지하고, 테스트도 이미 service 단위 테스트(stub repo)로 확인하는 것을 옮기기만 한다. 프로젝트에서 규칙이 한두 개인 곳은 service 안에 둔다(game `_validate_date`, stats `start_date > end_date`). Phase 2의 "없는 rank의 hint는 422"(Dec-26)도 같은 기준으로 game service 안에 둔다. 2026-12-20 사용자가 B를 골랐다
영향: Phase 2 삭제 목록(`Validator`, DI 연결, `test_admin_validator.py`). `app/utils`의 `is_past`·`is_today`·`is_hangul_string`은 `Validator`만 부르므로 함께 쓸 곳이 없어지는지 Phase 2에서 확인한다
상태: active

### Dec-29. 퀴즈 디렉터리는 저장소의 `quiz-data/.gitkeep`으로 git이 만든다
영향도: local · 출처: user-suggested

문제: `quiz-data/`를 SSH 사용자 소유로 만드는 일을 누가 할 것인가(Dec-24의 "미리 손으로 만든다"를 다시 정한다)
옵션
  (A) Dec-24대로 배포 전에 서버에서 손으로 `mkdir`한다
  (B) Airflow가 업로드할 때 SFTP로 없으면 만든다
  (C) 저장소에 `quiz-data/.gitkeep`을 넣어 git clone·pull이 만든다
선택: C
근거: B는 순서 문제가 남는다. 서버를 새로 만들거나 배포할 때는 `docker compose up`이 Airflow보다 먼저 돌고, 그때 디렉터리가 없으면 docker가 root 소유로 만들어 Airflow의 `mkdir`는 "이미 있음"으로 넘어가고 쓰기가 실패한다. A는 서버를 새로 만들 때마다 잊기 쉬운 수동 단계다. C는 저장소를 SSH 사용자로 clone·pull하면 git이 compose보다 먼저 그 사용자 소유로 만들어 수동 단계가 없다. 조건은 서버에서 git을 실행하는 사용자가 Airflow SSH 사용자와 같다는 것이다. 권한 문제가 생기면 그때 `chown`으로 고친다. 30일 정리 cron은 `.gitkeep`을 지우지 않게 `! -name .gitkeep`을 붙인다. 2026-12-20 사용자가 C를 골랐다
영향: Dec-24 대체(`:ro` mount와 위치는 그대로, 디렉터리를 만드는 방법만 바뀐다). `.gitignore`(`quiz-data/*`, `!quiz-data/.gitkeep`), plan Phase 1 서버 준비·Phase 3 cron과 runbook, `docs/rules/quiz-sqlite.md`
상태: active (디렉터리 위치는 Dec-31로 대체, `.gitkeep`으로 만드는 방법은 그대로)

### Dec-30. 오늘 파일을 교체한 뒤 fastapi 재시작은 Airflow가 아니라 사람이 한다
영향도: local · 출처: user-suggested

문제: 오늘 퀴즈 파일 교체(핫픽스) 뒤 필요한 `docker-compose restart fastapi`를 누가 실행할 것인가(Dec-21은 Airflow가 같은 SSH 연결로 실행한다고 적었다)
옵션
  (A) Dec-21대로 Airflow가 오늘 날짜를 올린 뒤 재시작한다
  (B) Airflow는 로그로 알리기만 하고 사람이 재시작한다
선택: B
근거: 재시작이 필요한 것은 2단계 이후 오늘 파일 교체뿐이고, 사람이 Airflow `upsert_answer`(또는 `quiz_register_producer`)를 오늘 날짜로 직접 돌리는 드문 작업이라 그 자리에서 재시작하고 확인하면 된다. A는 1단계(game이 Redis를 읽어 재시작이 필요 없음)의 첫 업로드에서도 불필요한 재시작을 일으키고, Airflow가 SSH로 실행하는 셸 명령의 범위를 늘린다. Airflow 저장소(newmantle-quiz) `docs/specs/quiz-sqlite-upload/decisions.md` Dec-3에서 2026-12-20 사용자가 B를 골랐고, 이 문서는 그 결정에 맞춘다
영향: Dec-21의 재시작 부분 대체(SFTP 직접 업로드는 유효). `docs/rules/quiz-sqlite.md` "파일을 올릴 때", plan Phase 3 runbook
상태: active

### Dec-31. 퀴즈 디렉터리를 `quiz-data/`에서 `sqlite/data/`로 옮긴다
영향도: local · 출처: ai-suggested

문제: 최상위의 `quiz-data/`가 저장소의 폴더 규칙(저장소마다 최상위 폴더, 데이터는 그 안의 `data/`)과 어긋나는데, 어디에 둘 것인가
옵션
  (A) `quiz-data/`를 그대로 둔다
  (B) `sqlite/data/`. `redis/data`처럼 저장소 이름 폴더 안의 `data/`
  (C) `quiz/data/`. 내용이 이름에 드러난다
  (D) `fastapi/data/quizzes/`
선택: B
근거: `redis/data`와 같은 모양이고, `.gitignore`의 공통 규칙(`*/data/*`, `!*/data/.gitkeep`)이 그대로 적용되어 `quiz-data` 전용 줄이 필요 없다. C는 다른 폴더가 저장소 이름(`redis/`, `postgres/`)이라 기준이 섞인다. D는 `./fastapi`가 컨테이너 `/src`에 쓰기 가능으로 mount되어 `:ro`가 의미를 잃고 테스트·lint 범위에 들어간다. 컨테이너 경로 `/data/quizzes`와 상수 `QUIZ_DIR`은 컨테이너 안에서 퀴즈라는 뜻이 드러나도록 그대로 둔다. 1단계를 배포하기 전(PR #9 병합 전)이라 서버에서 폴더를 옮길 일이 없다. 2026-12-21 사용자가 B를 골랐다
영향: Dec-29의 위치 대체(`.gitkeep`으로 만드는 방법은 그대로). `docker-compose.yml` mount, `.gitignore`, `sqlite/data/.gitkeep`, `quiz_db.py` 주석, rules의 디렉터리·cron 경로, plan의 서버 준비·cron·runbook. Airflow `GAME_QUIZ_DIR`을 `<repo>/sqlite/data`로 바꿔야 한다
상태: active

### Dec-32. v1 game 라우터를 통째로 지운다
영향도: local · 출처: ai-suggested

문제: v1 hint 라우터가 `Path(le=configs.max_rank)`로 `configs.max_rank`를 쓰는데, Dec-26대로 이 설정을 지우면서 v1을 어떻게 할 것인가
옵션
  (A) v1에서 `le=` 한 곳만 지운다. 범위 밖 rank가 422 대신 410을 받는다
  (B) `configs.max_rank`를 v1 용도로 남긴다
  (C) v1 라우터(모든 요청에 410을 돌려주는 deprecated 엔드포인트)를 통째로 지운다
선택: C
근거: v1은 이미 모든 요청에 410을 돌려줄 뿐 로직이 없다. B는 Dec-26의 "서버는 max_rank 설정을 갖지 않는다"를 v1 하나 때문에 어긴다. A는 쓰이지 않는 라우터를 고치면서 계속 남긴다. C는 v1 호출이 410 안내 대신 404를 받고 v1 호출 경고 로그가 사라지지만, 설정과 코드가 함께 정리된다. CLAUDE.md의 "v1을 수정하지 말 것" 규칙도 대상이 없어져 지운다. 2026-12-21 사용자가 C를 골랐고, 규칙 삭제도 사용자가 요청했다
영향: `app/features/game/v1/` 삭제, `app/main.py`, CLAUDE.md Rules, Dec-26
상태: active

### Dec-33. 날짜별 연결은 lifespan에서 만든 `QuizConnections`가 갖고, repo는 요청마다 만들어 쿼리만 한다. 오래된 연결은 플레이 기간 상수로 닫는다
영향도: local · 출처: ai-suggested

문제: worker별 날짜 연결 캐시를 어디에 두고, "오늘·어제가 아닌 연결"을 오늘 날짜 없이 어떻게 고를 것인가. 정답 행도 캐시할 것인가. 파일이 없을 때는 어떻게 할 것인가. 동기 조회를 service에서 어떻게 부를 것인가
옵션
  (A) `GameRepo`가 `{date: (conn, quiz row)}`를 갖고, `get_game_repo`에 `functools.cache`를 붙여 worker당 하나만 만든다. 날짜 D를 열 때 D-1보다 오래된 연결을 닫는 함수를 repo 모듈에 둔다
  (B) (A)의 `GameRepo`를 lifespan에서 만들어 `app.state`에 둔다
  (C) 연결만 관리하는 `QuizConnections`(`{date: conn}`)를 `common/quiz_db.py`에 두고 lifespan에서 만든다. `GameRepo`는 요청마다 만들어 연결을 받아 쿼리만 한다. 정답 행은 캐시하지 않는다
  (D) (C)의 `QuizConnections`를 모듈 전역 인스턴스로 둔다
  (E) 연결 관리자가 오늘 날짜(시계)를 받아 오늘·어제가 아닌 연결을 닫는다
선택: C. 플레이 기간 `PLAYABLE_DAYS`와 `is_playable`, `dates_to_close`는 `app/utils`에 두어 service의 날짜 검사와 연결 정리가 같은 상수를 쓴다. service 메서드는 `def`로 둔다
근거: FastAPI는 `Depends` 함수를 요청마다 부르므로, 상태를 가진 객체는 따로 한 번만 만들어야 한다. A의 `functools.cache`는 기존 패턴(Redis pool·DB engine은 lifespan에서 만들어 `app.state`에 둔다)과 다르다. B는 `cores/event.py`가 feature 계층의 repo를 import하는 어색한 의존을 만들고, repo 하나가 연결 관리와 쿼리를 함께 맡는다. C는 오래 사는 인프라(연결)와 요청 단위 작업(쿼리)을 Redis pool/client, DB engine/session처럼 나눈다. 날짜마다 DB가 달라 일반 pool과 성격은 다르지만, 연결을 들고 있다가 빌려준다는 역할은 같다. D는 코드가 가장 적지만 전역 상태라 라우터 테스트끼리 연결이 공유될 수 있다(테스트 규칙 6). C는 `TestClient` 앱마다 새로 만들고 닫는다. 정답 행은 한 행짜리 테이블의 PK 조회(수 μs)라 캐시가 얻는 것보다 "캐시와 파일이 다를 수 있다"는 경우가 늘어나는 비용이 크다. A의 "D-1"은 service의 플레이 기간(2일)을 따로 하드코딩한 것이라 한 상수로 묶는다. service가 플레이 가능한 날짜만 통과시키므로 여는 날짜는 늘 플레이 가능하고, 열린 연결은 많아야 `PLAYABLE_DAYS + 1`개다. E는 시계가 들어가 테스트가 시간에 묶인다. 파일이 없으면 기억하지 않는다. 핫픽스로 오늘 파일이 늦게 올라와도 다음 요청에서 열기 위해서다. repo가 `QuizNotFound`(500)로 바꾸고, 정답 행이 없으면 repo는 None을 돌려주고 service가 `QuizInconsistentError`를 낸다. 조회는 mmap 파일에 인덱스 조회 한 번(약 3μs)이라 이벤트 루프에서 직접 부른다. `await`할 I/O가 없으므로 service 메서드를 `def`로 두어 동기임을 드러낸다. 2026-12-21 사용자가 A를 검토해 B로, 다시 C로 바꾸게 했고, 테스트를 고려해 D 대신 C를 골랐다
영향: `common/quiz_db.py`(`QuizConnections`), `cores/event.py` lifespan, `dependencies/services.py`(`get_quiz_connections`, `get_game_repo`), `game/repository.py`, `game/v2/service.py`·`routers.py`, `utils/utils.py`, `docs/rules/quiz-sqlite.md` '파일을 읽을 때', Phase 2
상태: active

### Dec-34. score 반올림은 서버가 아니라 Airflow가 하고, 파일에는 반올림된 값을 넣는다
영향도: local · 출처: ai-suggested

문제: Dec-10은 서버가 응답할 때 score를 반올림한다고 정했지만, Airflow Dec-11(2026-12-20)은 Airflow가 반올림 전 점수로 정렬한 뒤 반올림해 파일에 넣기로 했다. 서버 반올림을 남길 것인가
옵션
  (A) 서버도 `round(score, 2)`를 계속 한다
  (B) 서버 반올림을 지우고, 파일의 score를 그대로 응답한다. `.db` 계약에 "score는 소수 둘째 자리로 반올림된 값"을 적는다
선택: B
근거: 동점 단어의 순위는 반올림 전 점수로 정해야 하므로, 순위를 정하는 Airflow가 반올림까지 맡는 것이 일관된다(Airflow Dec-11). 파일의 score가 이미 둘째 자리라 A의 서버 반올림은 값을 바꾸지 않는 중복 코드이고, 그 테스트도 실제 파일에 없는 값(`95.456`)에 기대게 된다. 이 결정이 Phase 2 구현 뒤에야 서버 문서에 반영된 것은 Airflow Dec-11이 game 쪽에 "서버 계약 변경 없음"으로 전달되었기 때문이다. 2026-12-21 사용자가 B를 골랐다
영향: Dec-10의 반올림 부분 대체. `game/v2/service.py`, `common/quiz_db.py` docstring, `docs/rules/quiz-sqlite.md`의 `.db` 계약
상태: active


### Dec-35. guess는 scores를 먼저 읽고, 없을 때만 quiz 행으로 정답을 확인한다. scores에 정답 표시는 두지 않는다
영향도: local · 출처: user-suggested

문제: 정답이 `scores`에 없으므로 guess는 quiz 행과 scores 두 곳을 읽어야 한다. 지금은 매번 quiz 행을 먼저 읽어 쿼리가 늘 두 번이다. 이것을 줄일 것인가
옵션
  (A) 그대로 둔다. quiz 행을 먼저 읽고 정답이 아니면 scores를 읽는다
  (B) scores를 먼저 읽고, 없을 때만 quiz 행을 읽어 정답인지 본다
  (C) Redis 때의 정답 indicator처럼 scores에 정답을 표시한다(특수 행이나 열). 어떤 입력이든 쿼리 한 번이다
선택: B
근거: 입력 대부분은 순위가 있는 단어이고 정답은 드물다. B는 흔한 경우를 쿼리 한 번으로 끝내고, 정답이 scores에 없다는 계약(Airflow가 업로드 전에 검증)에 기대므로 결과가 A와 같다. 옛 Redis 코드도 scores를 먼저 읽었다. 조회 한 번이 약 3μs라 성능 차이는 사소하지만 계약을 바꾸지 않아 비용이 없다. C는 없는 단어와 정답에서 쿼리 한 번을 더 줄이지만, scores에 뜻이 다른 행이 생겨 정답 행의 score·rank 값, Airflow 빌드와 검증("정답이 scores에 없다"가 뒤집힌다), hint와 admin의 rank 조회가 모두 그 예외를 알아야 한다. 하나라도 놓치면 오류 없이 틀린 응답이 나가므로 이득에 비해 위험이 크다. B에서는 quiz 행이 빠진 파일이 순위 단어 guess로는 드러나지 않지만, 그런 파일은 업로드 직후 `GET /admin/quizzes`가 잡는다. 2026-12-21 사용자가 정답 확인을 뒤로 미루는 안(B)과 indicator(C)를 제안했고 B를 골랐다
영향: `game/v2/service.py`의 `guess`, 단위 테스트 stub의 `get_score` 기본값(None)
상태: active

### Dec-36. Redis와 SQLite의 정합성 비교는 prod가 아니라 로컬에서, 같은 입력으로 만든 두 결과를 비교한다
영향도: local · 출처: user-suggested

문제: 퀴즈 데이터 변환(score 반올림, max_rank 밖 rank를 NULL로, 정답을 scores에서 빼기)이 서버 `QuizBuilder`에서 Airflow로 옮겨갔다. 옮긴 변환이 Redis 때와 같은 결과를 내는지 어디서 어떻게 확인할 것인가
옵션
  (A) prod에서 Phase 1 동안 겹치는 Redis 퀴즈 key와 업로드된 `.db`를 날짜마다 모든 단어로 비교한다
  (B) 로컬에서 같은 입력으로 옛 서버 변환(`QuizBuilder`, git 이력)의 결과와 Airflow가 만든 `.db`를 모든 단어로 비교한다
  (C) 따로 확인하지 않고 업로드 전 검증과 `GET /admin/quizzes`만 믿는다
선택: B
근거: 확인할 대상은 변환 로직이 같은 결과를 내는지이고, 같은 입력을 두 변환에 넣는 B가 이것을 가장 직접 확인한다. prod를 건드리지 않고 원하는 만큼 다시 돌릴 수 있다. A는 prod Redis가 만들어진 뒤 입력이 다시 생성되면 차이가 변환 때문인지 입력 때문인지 가를 수 없고, 1GB 서버에서 날짜마다 수십만 단어를 읽는다. 파일 전송 자체는 SQLite 파일이 열리는지와 `GET /admin/quizzes`의 정답 비교로 업로드마다 확인되므로 prod 비교가 따로 필요하지 않다. C는 계약 형식만 확인하고 값이 Redis 때와 같은지는 보지 않는다. 부하 테스트는 하지 않는다: 조회 경로가 Redis 왕복에서 로컬 mmap 조회로 짧아져 Redis 때 Locust 결과가 상한이고, 남은 위험(1GB 서버의 메모리, 새 파일의 빈 page cache)은 로컬 부하 테스트로 드러나지 않아 배포 뒤 지표로 본다(ai-suggested, 이 문장만). 2026-12-21 사용자가 B를 제안했다
영향: Phase 2 배포 전 확인 항목, Phase 2 완료 기준
상태: active

### Dec-37. `GET /admin/quizzes`는 quiz 행만 읽고 scores는 읽지 않는다
영향도: local · 출처: user-suggested

문제: 업로드 확인 API가 정답(quiz 행)과 함께 scores의 rank 1 행까지 읽어 스키마를 점검할 것인가
옵션
  (A) 지금처럼 game과 같은 쿼리로 rank 1 행도 읽고, 없거나 읽히지 않으면 500을 낸다
  (B) quiz 행만 읽는다. 응답에 쓰는 것만 읽는다
선택: B
근거: rank 1 행은 응답에 들어가지 않고, 빌더와 서버 쿼리가 어긋나는지 보는 점검이었다. 그 어긋남은 Airflow의 업로드 전 검사와 배포 전 정합성 비교(Dec-36)에서 이미 확인했다. 또 데이터 조회 API가 파일 상태 점검까지 맡으면 역할이 섞인다. 그런 점검이 필요해지면 별도의 health check API로 둔다. A는 두 repo가 scores 테이블을 함께 알게 하고, 확인 목적이 이미 다른 곳에서 채워졌다. 2026-12-22 사용자가 B를 제안했다
영향: `QuizFileRepo.read_quiz`가 `QuizRow | None`을 돌려준다(`QuizFileContent` 삭제), `AdminService.read_quizzes`, `docs/rules/quiz-sqlite.md` 업로드 절차. scores 스키마 어긋남은 이제 그 날짜 게임 요청에서야 드러난다(500). Dec-22 일부 대체
상태: active

### Dec-38. 퀴즈 파일의 위치·열기·연결 관리는 `app/cores/sqlite.py`에, 스키마와 쿼리는 `features/common/quiz_db.py`에 둔다
영향도: local · 출처: user-suggested

문제: `features/common/quiz_db.py` 한 곳에 파일 경로, 파일 이름 규칙, 연결 열기, worker별 연결 관리(`QuizConnections`), 스키마, 쿼리가 모두 들어 있다. 어떻게 나눌 것인가
옵션
  (A) 그대로 둔다
  (B) 자원 생명주기(`QUIZ_DIR`, `MMAP_SIZE`, 파일 이름 규칙, `connect_readonly`·`open_readonly`, `QuizConnections`, `create_quiz_connections`)는 `app/cores/sqlite.py`로, 스키마(`QuizRow`)와 쿼리(`read_*`)는 `features/common/quiz_db.py`에 남긴다
선택: B
근거: 이 프로젝트는 Redis pool과 DB engine을 `app/cores`에서 만들고, 키 규칙과 쿼리는 features에 둔다. B는 같은 구분을 따르고, `cores/event.py`가 features 모듈을 import하지 않게 된다. 파일 이름 규칙(`YYYY-MM-DD.db`)은 `QuizConnections`가 날짜로 파일을 찾는 데 쓰므로 cores에 함께 둔다. cores가 features를 import하면 의존 방향이 거꾸로 되기 때문이다. A는 한 모듈이 인프라와 저장소 지식을 함께 갖는다. 2026-12-22 사용자가 제안했다
영향: `app/cores/sqlite.py`(새 파일), `features/common/quiz_db.py`, `cores/event.py`, `dependencies/services.py`, `game/repository.py`, `admin/quiz_file_repo.py`, 테스트 import, `tests/unit/test_quiz_db.py` → `test_sqlite.py`, `docs/rules/quiz-sqlite.md`. Dec-33
상태: superseded by Dec-39

### Dec-39. cores에는 내용을 모르는 SQLite 열기만 두고, 퀴즈 파일 지식은 `features/common/quiz_db.py`에 모은다. lifespan은 `app/lifespan.py`로 옮긴다
영향도: significant · 출처: user-suggested

문제: Dec-38로 파일 이름 규칙과 `QuizConnections`를 cores에 두자, 같은 종류의 Redis 키 규칙(`features/common/redis_keys.py`)과 위치가 어긋났고, cores가 게임 규칙(`utils`의 플레이 기간)을 import하게 되었다. cores·features·utils의 경계를 무엇으로 정할 것인가
옵션
  (A) Dec-38 유지. 연결 생명주기에 쓰이는 것은 파일 이름 규칙까지 cores에 둔다
  (B) 무엇을 아는지로 나눈다. cores는 퀴즈를 모르는 인프라(`QUIZ_DIR`, `MMAP_SIZE`, `connect_readonly`, `open_readonly`)만, 파일 이름 규칙·스키마·쿼리·`QuizConnections`·`create_quiz_connections`는 `features/common/quiz_db.py`에 둔다. lifespan은 조립하는 곳이라 `app/lifespan.py`로 옮겨 cores가 features를 import하지 않게 한다
  (C) features를 도메인 기준(quiz, game, stats, outage, admin은 라우터만)으로 다시 나눈다
선택: B. C는 Backlog로 미룬다
근거: 키 규칙과 파일 이름 규칙은 도메인 규칙이 아니라 저장소 매핑이다. 저장소가 바뀌면 바뀌고(Redis→SQLite 때 퀴즈 키가 통째로 사라졌다), 게임 규칙이 바뀌어도 그대로다. 그래서 repository 쪽(features)에 둔다. cores의 기준은 "퀴즈 게임이 아닌 프로젝트에서도 그대로 쓸 수 있는가"다. lifespan은 오래 사는 자원을 만들어 조립하므로 `dependencies/`처럼 cores와 features를 함께 import하는 자리로 본다. cores 밖으로 옮기면 "cores는 features를 import하지 않는다"를 예외 없이 지킬 수 있다. A는 같은 종류의 지식이 두 곳에 나뉜다. C는 `features/common`이 잡동사니가 되는 근본 원인(feature를 도메인이 아니라 API 사용자 기준으로 나눠 admin이 다른 도메인을 만질 때마다 common으로 올라감)을 없애지만, stats·outage까지 건드려 이번 작업 범위를 넘는다. 2026-12-22 사용자가 B와 lifespan 이동을 정하고 C를 Backlog로 보냈다. 경계 기준은 CLAUDE.md Conventions의 Directories에 적었다
영향: `app/cores/sqlite.py`, `features/common/quiz_db.py`, `app/lifespan.py`(`cores/event.py`에서 이동), `main.py`, `dependencies/services.py`, `game/repository.py`, `admin/quiz_file_repo.py`, 테스트 import, CLAUDE.md. Dec-38 대체
상태: active

### Dec-40. admin 퀴즈 목록 경로는 def로 두고 FastAPI 스레드 풀에서 실행한다
영향도: local · 출처: user-suggested

문제: `GET /admin/quizzes`의 블로킹 파일 I/O(디렉터리 목록, 날짜별 파일 열기·읽기·닫기)를 어디서 실행할 것인가
옵션
  (A) `async def` 라우터에서 repo가 파일마다 `asyncio.to_thread`로 넘긴다 (기존)
  (B) (A)와 같되 Starlette `run_in_threadpool`을 쓴다
  (C) router·service·repo를 `def`로 두어 FastAPI가 요청 전체를 스레드 풀에서 실행한다
선택: C
근거: 이 경로에는 `await`할 비동기 I/O가 없고 모두 블로킹 동기 I/O다. A는 디렉터리 목록 읽기가 이벤트 루프에서 그대로 돌았고, 파일마다 스레드를 넘기는 코드가 repo에 들어갔다. B는 스레드 풀을 FastAPI 동기 dependency와 하나로 모으지만 나머지 문제는 A와 같다. C는 요청 전체가 FastAPI의 스레드 풀(anyio) 스레드 하나에서 돌아 이벤트 루프를 막지 않고, 코드가 동기임을 그대로 드러낸다. game 조회(Dec-9)는 열어 둔 연결로 수 μs에 끝나 이벤트 루프에서 직접 부르지만, admin은 요청마다 파일을 여닫아 스레드로 넘기는 비용을 낼 만하다. 2026-12-23 사용자가 C를 제안했다
영향: `admin/routers.py`, `admin/service.py`의 `read_quizzes`, `admin/quiz_file_repo.py`의 `read_quiz`. Dec-9, Dec-37
상태: active

### Dec-41. 업로드 확인 API에 성공 로그를 남기지 않는다
영향도: local · 출처: ai-suggested

문제: Redis 등록 때 `PUT /admin/quizzes`가 남기던 등록 성공 로그를 SFTP 업로드로 바뀐 뒤에도 서버에 남길 것인가
옵션
  (A) `GET /admin/quizzes` 성공 시 서버가 가진 날짜 목록을 `logger.success`로 남긴다 (outage 엔드포인트와 같은 방식)
  (B) 남기지 않는다. 업로드 기록은 Airflow task 로그로 본다
선택: B
근거: 업로드는 SFTP로 파일만 쓰고 앱을 거치지 않아, 앱이 남길 등록 이벤트가 없다. Airflow의 `upload_quiz_db`가 업로드 결과와 `GET /admin/quizzes` 비교 결과를 이미 남긴다. A는 같은 정보를 서버에 한 번 더 남길 뿐이다. 서버에는 uvicorn access log의 `GET /admin/quizzes` 한 줄이 남아 확인 시각은 알 수 있다. 2026-12-23 Claude가 B를 권했고 사용자가 동의했다
영향: `admin/routers.py`의 `read_quizzes`(변경 없음), `docs/rules/quiz-sqlite.md` 업로드 절
상태: active
