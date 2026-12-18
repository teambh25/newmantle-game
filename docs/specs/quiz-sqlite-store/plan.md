# 퀴즈 데이터를 Redis에서 날짜별 SQLite 파일로 옮긴다
> Airflow가 날짜별 `.db`를 만들어 업로드하고, game은 그 파일을 직접 읽는다. Redis에는 기록(stat)과 장애일 캐시만 남는다 (Dec-4, Dec-5, Dec-7, Dec-8)

## 1. Context
- 배경
  - 지금은 Airflow가 `PUT /admin/quizzes`로 7일 치를 Redis에 바로 등록한다. 등록하는 동안 게임 요청에서 Redis `TimeoutError`가 나고 worker가 멈춘다. 경과는 `docs/todo/quiz-upsert-load.md`, 로그는 같은 폴더의 `logs.md`에 있다
  - 1만 개 단위 청킹(`1d194c2`)을 적용한 뒤에도 같은 증상이 다시 났다(2026-11, 2026-12-17)
  - 원인은 확정하지 못했다. 후보는 스왑 압박, 등록 요청의 파싱·빌드가 이벤트 루프를 막는 것, AOF rewrite다. 이 설계는 세 후보를 모두 없앤다. 등록 요청에 JSON 파싱·빌드가 없고, Redis에 대용량 쓰기가 없으며, 퀴즈 데이터가 Redis 메모리에서 빠진다
- 측정 (2026-12-18)
  - prod: `quiz:{date}:scores` 하나가 약 26.4MiB이고 Redis `used_memory` 173.5MiB의 대부분이 퀴즈 데이터다. `Swap 590Mi used`, redis-server 스왑 137MiB, uvicorn worker 2개가 각각 스왑 약 120MiB다
  - 로컬: 38만 단어 `.db`는 약 19MB, 빌드 1.85s다. 단어 조회는 SQLite 직접 호출 4.9μs, Redis pipeline 115μs다(Dec-9). 요청마다 새로 열면 90μs다(Dec-13)
  - 사용 패턴: 전체 어휘 384,310개 중 하루 유효 단어는 평균 약 1.3만 개, guess의 약 10%는 없는 단어다. PK 조회라 없는 단어도 같은 비용이다
- 외부 제약
  - 서버 한 대(2 vCPU / 1GB RAM)에 FastAPI(Uvicorn worker 2개), Redis, Nginx가 함께 돈다
  - Airflow는 개인 데스크톱에서 수·금·일 17:00 KST에 돌고, 미래 날짜만 호출한다. 꺼져 있으면 실행이 빠진다. 7일 앞까지 등록한다(Dec-3)
  - 서버 인스턴스는 예고 없이 사라질 수 있다. 복구는 Airflow 재실행에 맡긴다
  - game v2 응답 형식은 바뀌지 않는다. v1(`app/features/game/v1`)은 고치지 않는다(지금도 410만 돌려준다)
  - 기록 key(`user|guest:...:quiz:{date}:stat`)와 `outage:dates`는 Redis에 그대로 둔다(Dec-5)
  - 같은 날짜를 다시 올리면 파일이 통째로 교체된다(upsert). 실패하면 기존 파일은 그대로다
- `.db` 계약 (Airflow ↔ 서버, Dec-10)
  - `scores(word TEXT PRIMARY KEY CHECK (word NOT GLOB '*[^가-힣]*'), score REAL, rank INTEGER)`, `rank`에 UNIQUE 인덱스. 정답 단어는 넣지 않는다. rank는 1..N 연속
  - `quiz(date, word, tag, description)` 한 행
  - `PRAGMA user_version = 1`, `journal_mode=OFF`(WAL 금지, Dec-19). 빌드·읽기 설정은 `docs/rules/quiz-sqlite.md`
  - 서버가 응답할 때 적용하는 규칙: score 소수 둘째 자리 반올림, `max_rank` 밖 rank는 -1, 정답 판정은 캐시한 정답과 비교, hint 0은 정답의 초성
- 참고할 기존 패턴
  - `AdminRepo.upsert_quiz`: 임시에 다 쓰고 검증한 뒤 rename으로 교체한다. 같은 구조를 파일로 옮긴다
  - `game/v2/service.py`의 `_validate_date`: game은 오늘과 어제만 받는다

## 2. Scope
- In
  - 업로드 API `PUT /admin/quizzes/{date}`: `.db`를 스트리밍으로 받아 임시 파일에 쓰고, 검증한 뒤 `os.replace`로 교체한다 (Dec-8, Dec-11, Dec-17, Dec-18)
  - 날짜 규칙: 업로드는 과거만 거부, 삭제는 미래만 허용 (Dec-12, Dec-16)
  - game v2의 guess·hint·give_up이 SQLite를 동기로 직접 읽는다. worker별 연결·정답 캐시 (Dec-9, Dec-13, Dec-14)
  - `GET /admin/quizzes/answers`, `DELETE /admin/quizzes/{date}`를 파일 기반으로 바꾼다 (Dec-16)
  - Nginx location, docker volume, `quiz_dir` 설정 (Dec-17, Dec-18)
  - 2단계 배포와 Redis 퀴즈 key 정리 (Dec-15)
  - 운영 문서: crontab 등록, 오늘 퀴즈 핫픽스 절차 (Dec-13, Dec-14)
- Out
  - Airflow `.db` 빌더와 업로드 전 검증 구현. Airflow 저장소에서 한다. 이 저장소는 위 계약만 정한다 (Dec-7, Dec-11)
  - 기록(stat)을 SQLite로 옮기는 것 (Dec-5)
  - 오늘 파일 교체를 자동으로 감지하는 것(inode 확인, pub/sub) (Dec-13)
  - worker 수 변경, Redis `maxmemory`·`maxmemory-policy` 변경
  - vocabulary 축소, 등록 일수 변경(Dec-3)

## 3. Plan

### Phase 0. 설계 결정
- 진행: [x] 완료 (2026-12-18)
- 완료 기준: 업로드·검증·조회·교체·삭제·전환·경로가 Dec-4~Dec-18로 기록되어 있다

### Phase 1. 업로드 API 배포 (1단계 배포)
- 진행: [ ] 대기
- 목표: `.db` 업로드가 동작하고, game은 계속 Redis를 읽는다 (Dec-15)
- 할 일
  - 업로드 라우터·서비스·repository: 64KB 조각을 `to_thread`로 `YYYY-MM-DD.db.<uuid>.tmp`에 쓰고 fsync한다
  - 검증: 받은 바이트 수 = `Content-Length`, 게임 쿼리로 정답 행·rank 1 행을 읽고 파일 날짜 = URL 날짜. 실패하면 임시 파일을 지우고 422
  - 날짜 규칙: 과거 거부. 오늘 날짜가 반영되면 WARNING 로그(재시작 필요)
  - `quiz_dir` 설정, `.env.example`, docker-compose `./quiz-data:/data/quizzes`, `.gitignore`
  - Nginx `location ~ ^/admin/quizzes/[0-9]{4}-[0-9]{2}-[0-9]{2}$`(50M) 추가. 옛 `location = /admin/quizzes`는 남긴다
  - `GET /admin/quizzes/answers`는 아직 Redis를 읽는다(Airflow가 이미 등록된 날짜의 정답을 받는 데 쓴다)
- 완료 기준
  - 테스트 통과(업로드 성공, 바이트 수 불일치·날짜 불일치·SQLite 아닌 파일 거부, 과거 날짜 거부, 실패 시 기존 파일 유지와 임시 파일 삭제)
  - prod에서 Airflow가 오늘~+7일 `.db`를 올렸고 `quiz-data/`에 파일이 모두 있다
  - 업로드하는 동안 guess에 `TimeoutError`가 없다

### Phase 2. game을 SQLite로 전환 (2단계 배포)
- 진행: [ ] 대기
- 목표: game이 파일을 읽고, Redis 퀴즈 쓰기가 사라진다 (Dec-9, Dec-10, Dec-15, Dec-16)
- 할 일
  - `game/repository.py`: worker별 `{date: (conn, answer)}` 캐시. 그 날짜의 첫 요청에서 `mode=ro&immutable=1`로 열고, 새 날짜를 열 때 오늘·어제가 아닌 연결을 닫는다. 무효화 로직은 두지 않는다
  - `game/v2/service.py`: guess·hint·give_up에 표시 규칙 적용. 응답 형식은 그대로
  - `GET /admin/quizzes/answers`: 어제 이후 날짜의 파일만 읽는다. `DELETE /admin/quizzes/{date}`: 파일을 지우고 미래 날짜만 허용한다
  - 지운다: 옛 `PUT /admin/quizzes`, `QuizBuilder`, `RedisQuizData`, `validator.validate_quiz`, Redis 퀴즈 key 코드, Nginx `location = /admin/quizzes`
- 완료 기준
  - 테스트 통과(guess 적중·정답·없는 단어, hint 0과 rank, give_up, 파일 없는 날짜, 표시 규칙, 연결 정리)
  - prod 전환 직후 guess·hint·give_up이 Redis 때와 같은 응답을 준다(같은 날짜 샘플 비교)

### Phase 3. 운영 정리
- 진행: [ ] 대기
- 목표: 남은 Redis 퀴즈 key와 수동 작업을 정리한다
- 할 일
  - 기존 Redis 퀴즈 key가 TTL로 사라진 뒤(2단계 후 최대 약 9일) `DEL quiz:index`
  - `sudo crontab`에 `0 4 * * * find <repo>/quiz-data -type f -mtime +30 -delete` 등록, runbook에 기록
  - runbook: 오늘 퀴즈 핫픽스는 업로드한 뒤 `docker-compose restart fastapi`
- 완료 기준
  - Redis `KEYS quiz:*`가 비어 있다
  - Redis `used_memory`가 기록 key 수준으로 줄었다
  - crontab이 등록되어 있고 runbook에 절차가 있다

## 4. Verification
- 테스트 규칙은 `fastapi/tests/README.md`를 따른다
- 각 Phase의 완료 기준
- 배포 후 관찰
  - guess p99와 느린 조회(1ms 초과) 횟수. 나빠지면 Dec-9의 `to_thread`로 바꾼다
  - 업로드 중 guess p99(dev에서 먼저 측정)
  - 시스템 스왑 사용량과 worker RSS가 등록 전후로 커지지 않는다
  - 실제 어휘로 만든 `.db` 크기
- 환경 확인
  - 서버 이미지 SQLite 버전에서 CHECK 제약의 한글 GLOB 범위가 같게 동작한다(로컬 3.37.2)

## 5. Prerequisites
- Airflow 저장소에서 `.db` 빌더와 업로드 전 검증(한글, 정답 제외, 단어 수 ≥ `max_rank`, rank 1..N 연속, WAL 아님)이 준비되어 있다
- [x] Airflow가 이미 Redis에 등록된 날짜의 `.db`를 같은 정답으로 다시 만들 수 있다. 2026-12-18 사용자가 확인했다 (Dec-15)
- 서버 `sudo` 권한(crontab, Nginx reload)
- 테스트 환경: `docker compose -f docker-compose.test.yml`

## 6. Glossary
- 업로드: Airflow가 `PUT /admin/quizzes/{date}`로 `.db` 파일을 서버에 보내는 것
- 교체: 검증을 마친 임시 파일을 `os.replace`로 `YYYY-MM-DD.db`에 덮어쓰는 것. 열려 있는 연결은 예전 파일을 계속 읽는다
- 1단계·2단계 배포: Dec-15의 전환 순서. 1단계는 업로드 API만, 2단계는 game 전환과 Redis 퀴즈 코드 삭제
- 연결 캐시: worker마다 두는 `{date: (conn, answer)}` dict. 날짜별 파일의 연결을 키로 찾아 다시 쓰고, 오늘·어제가 아닌 항목은 닫는다. 같은 DB로 가는 연결 여러 개를 빌려주고 돌려받는 커넥션 풀과 다르다. 연결끼리 바꿔 쓸 수 없고 빌림·반납도 없다

## 7. Backlog
- 로그 포맷에 PID 추가(worker별 원인 구분)
- docker 로그 rotation 설정
- worker 수 2 → 1 검토
- `maxmemory-policy`를 명시적으로 설정할지 검토
- 오늘 파일 교체 자동 감지(inode 확인). 핫픽스가 잦아지면 다시 본다 (Dec-13)
