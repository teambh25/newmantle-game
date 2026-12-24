# 퀴즈 데이터를 Redis에서 날짜별 SQLite 파일로 옮긴다
> Airflow가 날짜별 `.db`를 만들어 SFTP로 서버에 올리고, game은 그 파일을 직접 읽는다. Redis에는 기록(stat)과 장애일 캐시만 남는다 (Dec-4, Dec-5, Dec-7, Dec-21)

## 1. Context
- 배경
  - 지금은 Airflow가 `PUT /admin/quizzes`로 7일 치를 Redis에 바로 등록한다. 등록하는 동안 게임 요청에서 Redis `TimeoutError`가 나고 worker가 멈춘다. 로그는 같은 폴더의 `logs.md`에 있다
  - 1만 개 단위 청킹(`1d194c2`)을 적용한 뒤에도 같은 증상이 다시 났다(2026-11, 2026-12-17)
  - 원인은 확정하지 못했다. 후보는 스왑 압박, 등록 요청의 파싱·빌드가 이벤트 루프를 막는 것, AOF rewrite다. 이 설계는 세 후보를 모두 없앤다. 업로드가 앱 프로세스를 거치지 않고(SFTP), Redis에 대용량 쓰기가 없으며, 퀴즈 데이터가 Redis 메모리에서 빠진다
- 측정 (2026-12-18)
  - prod: `quiz:{date}:scores` 하나가 약 26.4MiB이고 Redis `used_memory` 173.5MiB의 대부분이 퀴즈 데이터다. `Swap 590Mi used`, redis-server 스왑 137MiB, uvicorn worker 2개가 각각 스왑 약 120MiB다
  - 로컬: 38만 단어 `.db`는 약 10MB다(`scores` `WITHOUT ROWID`와 rank 부분 인덱스 적용 뒤, Dec-25·Dec-26. 적용 전 약 19MB, 빌드 1.85s). 단어 조회는 SQLite 직접 호출 4.9μs, Redis pipeline 115μs다(Dec-9). mmap을 켜면 약 3μs다(Dec-27). 요청마다 새로 열면 90μs다(Dec-13)
  - 사용 패턴: 전체 어휘 384,310개 중 하루 유효 단어는 평균 약 1.3만 개, guess의 약 10%는 없는 단어다. PK 조회라 없는 단어도 같은 비용이다
- 외부 제약
  - 서버 한 대(2 vCPU / 1GB RAM)에 FastAPI(Uvicorn worker 2개), Redis, Nginx가 함께 돈다
  - Airflow는 개인 데스크톱에서 수·금·일 17:00 KST에 돌고, 미래 날짜만 호출한다. 꺼져 있으면 실행이 빠진다. 7일 앞까지 등록한다(Dec-3)
  - Airflow는 이미 게임 로그를 받으려고 SSH 키로 서버에 접속해 SFTP와 SSH 명령을 쓴다(Dec-21)
  - 서버 인스턴스는 예고 없이 사라질 수 있다. 복구는 Airflow 재실행에 맡긴다
  - game v2 응답 형식은 바뀌지 않는다. v1(`app/features/game/v1`)은 고치지 않는다(지금도 410만 돌려준다)
  - 기록 key(`user|guest:...:quiz:{date}:stat`)와 `outage:dates`는 Redis에 그대로 둔다(Dec-5)
  - 같은 날짜를 다시 올리면 파일이 통째로 교체된다(upsert). 실패하면 기존 파일은 그대로다
- `.db` 계약 (Airflow ↔ 서버, Dec-10, Dec-25, Dec-26)
  - `scores(word TEXT PRIMARY KEY CHECK (한글), score REAL NOT NULL, rank INTEGER) WITHOUT ROWID`, `rank`에 `WHERE rank IS NOT NULL` UNIQUE 부분 인덱스. 정답 단어는 넣지 않는다. rank는 1..max_rank로 이어지고 그 밖은 NULL이다. 몇 위까지 공개할지(max_rank)는 Airflow가 정한다
  - `quiz(date TEXT PRIMARY KEY, answer TEXT NOT NULL CHECK (한글), tag TEXT NOT NULL, description TEXT NOT NULL)`. 서버는 파일 이름의 날짜로 `WHERE date = ?` 조회
  - `PRAGMA user_version = 1`, `journal_mode=OFF`(WAL 금지, Dec-19). 빌드·읽기·업로드 규칙은 `docs/rules/quiz-sqlite.md`
  - 서버가 응답할 때 적용하는 규칙: NULL rank는 -1, 없는 rank의 hint는 422, 정답 판정은 파일의 `quiz.answer`와 비교, hint 0은 정답의 초성. score는 Airflow가 반올림한 값을 그대로 쓴다 (Dec-34)
  - 전달: `sqlite/data/YYYY-MM-DD.db.<uuid>.tmp`로 SFTP `put(confirm=True)` → `posix_rename`으로 `YYYY-MM-DD.db`에 덮어쓰기. 실패하면 임시 파일 삭제 (Dec-21)
- 참고할 기존 패턴
  - `AdminRepo.upsert_quiz`: 임시에 다 쓰고 검증한 뒤 rename으로 교체한다. 같은 구조를 Airflow의 SFTP 업로드로 옮긴다
  - `game/v2/service.py`의 `_validate_date`: game은 오늘과 어제만 받는다

## 2. Scope
- In
  - 파일 조회 API `GET /admin/quizzes`: 어제 이후 날짜 파일의 quiz 행을 읽어 `{date: {word, tag, description}}`로 돌려준다. 올린 파일 확인에 쓴다 (Dec-22, Dec-23, Dec-37)
  - 퀴즈 디렉터리: `./sqlite/data`는 저장소의 `.gitkeep`으로 git이 만들어 pull한 사용자(SSH 사용자) 소유가 된다. 컨테이너에 `:ro`로 mount, 컨테이너 경로는 코드 상수 `QUIZ_DIR` (Dec-24, Dec-29, Dec-31)
  - game v2의 guess·hint·give_up이 SQLite를 동기로 직접 읽는다. worker별로 날짜 파일 연결을 열어 두고, 정답 행은 캐시하지 않는다 (Dec-9, Dec-13, Dec-14, Dec-33)
  - 2단계 배포와 Redis 퀴즈 코드·key 정리. 옛 `GET /admin/quizzes/answers`, `DELETE /admin/quizzes/{date}` 삭제 포함 (Dec-15, Dec-23)
  - 운영 문서: 서버 준비(디렉터리), crontab 등록, 오늘 퀴즈 핫픽스 절차 (Dec-13, Dec-14, Dec-24)
- Out
  - Airflow `.db` 빌더, 업로드 전 검증, SFTP 업로드·삭제, 날짜 규칙(과거 업로드 거부, 미래만 삭제), 업로드 뒤 GET 비교, 오늘 날짜 업로드 뒤 재시작 구현. Airflow 저장소에서 한다. 이 저장소는 위 계약만 정한다 (Dec-7, Dec-12, Dec-21, Dec-22, Dec-23)
  - 서버 쪽 업로드·삭제 API와 반영 전 서버 검증 (Dec-21, Dec-22)
  - 기록(stat)을 SQLite로 옮기는 것 (Dec-5)
  - 오늘 파일 교체를 자동으로 감지하는 것(inode 확인, pub/sub) (Dec-13)
  - worker 수 변경, Redis `maxmemory`·`maxmemory-policy` 변경
  - vocabulary 축소, 등록 일수 변경(Dec-3)

## 3. Plan

### Phase 0. 설계 결정
- 진행: [x] 완료 (2026-12-18, 같은 날 업로드 방식을 SFTP로 다시 정함: Dec-21~Dec-24)
- 완료 기준: 업로드·검증·조회·교체·삭제·전환·경로가 Dec-4~Dec-24로 기록되어 있다

### Phase 1. 파일 조회 API 배포와 SFTP 업로드 시작 (1단계 배포)
- 진행: [x] 완료 (2026-12-18 업로드 API로 구현했다가 SFTP 직접 업로드로 바꿈. 같은 날 업로드 코드를 걷어내고 mount를 `:ro`로 바꿈. 2026-12-21 prod에서 Redis에 있는 오늘~+2일 `.db`를 올리고 `GET /admin/quizzes`로 확인)
- 목표: Airflow가 `.db`를 SFTP로 올리고 서버 조회 API로 확인할 수 있다. game은 계속 Redis를 읽는다 (Dec-15, Dec-21)
- 할 일
  - [x] (2026-12-18) 업로드 API로 짰던 미커밋 코드를 걷어낸다: `upload_quiz` 라우터, 서비스의 업로드 메서드, `quiz_file_repo.py`(읽기 부분도 쓸 곳이 없어 파일째 지움), `validate_upload_date`·`validate_quiz_file`과 그 테스트, `test_quiz_upload.py`, Nginx regex location. `common/quiz_db.py`, `.gitignore`는 남긴다 (Dec-21). 2026-12-18 `quiz_dir` 환경변수 설정은 로그 경로처럼 상수 `QUIZ_DIR`로 바꿨다
  - [x] (2026-12-18) `GET /admin/quizzes`: `QUIZ_DIR`에서 어제 이후 날짜의 `YYYY-MM-DD.db`를 `mode=ro`로 열어 `read_quiz_row`와 `read_word_by_rank(conn, 1)`을 읽는다. 읽지 못하는 파일이 있으면 그 날짜를 담아 500 (Dec-22, Dec-23)
  - [x] (2026-12-18) docker-compose mount를 `./quiz-data:/data/quizzes:ro`로 바꾼다 (Dec-24)
  - 옛 `GET /admin/quizzes/answers`(Redis)는 그대로 둔다. Airflow가 이미 등록된 정답을 받아 같은 정답으로 `.db`를 만드는 데 쓴다 (Dec-15, Dec-23)
  - [x] (2026-12-19) 스키마 갱신 반영: `quiz.answer` 열, `WHERE date = ?` 조회(다른 날짜의 행이 든 파일은 quiz 없음 → 500), `open_readonly`에 `immutable=1`, 테스트 픽스처를 계약 스키마로 (Dec-25)
  - [x] (2026-12-19) `open_readonly`에 `mmap_size` 64MB. `cache_size`는 기본값 (Dec-27)
  - [x] (2026-12-20) `quiz-data/.gitkeep`을 저장소에 넣어 git pull이 디렉터리를 SSH 사용자 소유로 만들게 한다. 배포 후 `ls -ld quiz-data`로 소유자만 확인한다 (Dec-29)
  - [x] (2026-12-21) 퀴즈 디렉터리를 `quiz-data/`에서 `sqlite/data/`로 옮긴다. mount는 `./sqlite/data:/data/quizzes:ro`, `.gitignore`는 공통 규칙 `*/data/*`를 쓴다. 배포 후 `ls -ld sqlite/data`로 소유자를 확인한다 (Dec-31)
- 완료 기준
  - 테스트 통과(`GET /admin/quizzes`: 정상 파일 목록, 어제보다 이전 파일 제외, quiz 행이나 rank 1 행이 없는 파일에서 500)
  - prod에서 Airflow가 Redis에 등록된 날짜(오늘~+2일)의 `.db`를 SFTP로 올렸고, `GET /admin/quizzes`가 그 날짜를 모두 돌려주며 정답이 옛 `GET /admin/quizzes/answers`와 같다. 처음에는 오늘~+7일 8개로 잡았지만 Redis에 있는 날짜만 겹치므로 그만큼만 올렸다. 그 뒤 날짜는 정기 실행이 Redis와 `.db`를 함께 올린다

### Phase 2. game을 SQLite로 전환 (2단계 배포)
- 진행: [x] 완료 (2026-12-23). 업로드 시간대 5xx 로그는 따로 보지 않았다. 업로드가 앱과 Redis를 거치지 않고, Airflow 적재 시간이 3~6분에서 약 30초로 줄어 막힘이 없어진 것으로 본다
  - [x] (2026-12-21) 코드와 테스트. 날짜별 연결은 `QuizConnections`가 갖고, lifespan에서 만들어 `app.state`에 두고 종료 때 닫는다. 날짜를 새로 열 때 플레이 기간(`PLAYABLE_DAYS`) 밖의 연결을 닫는다. `GameRepo`는 요청마다 만들고 쿼리만 한다. 정답 행은 캐시하지 않는다. service는 동기 `def`다. 파일이 없으면 기억하지 않고 `QuizNotFound`(500)를 낸다 (Dec-33). 전체 테스트 통과
  - [x] (2026-12-21) v1 라우터(410 응답)를 통째로 지웠다. CLAUDE.md의 v1 수정 금지 규칙도 지웠다 (Dec-32)
  - [x] (2026-12-22) `GET /admin/quizzes`가 rank 1 행을 읽지 않고 quiz 행만 읽는다 (Dec-37)
  - [x] (2026-12-22) cores에는 SQLite 열기만 두고 퀴즈 파일 지식은 `features/common/quiz_db.py`에 모은다. lifespan을 `app/lifespan.py`로 옮기고 CLAUDE.md에 디렉터리 경계 기준을 적는다 (Dec-39)
  - [x] (2026-12-23) Phase 1 완료 확인 뒤 배포. nginx 설정이 바뀌므로 nginx도 다시 읽게 한다. PR #13 머지 뒤 자동 배포가 `nginx/newmantle.conf` 때문에 pull 전에 멈춰, 서버에서 직접 `git pull --ff-only`(`e82d22a` → `8d93d67`), `docker compose restart fastapi`, `nginx -t`, `nginx -s reload`로 배포했다. 공개 주소 200과 앱 동작을 확인했다
  - [x] (2026-12-21) 배포 전, 로컬에서 같은 입력으로 옛 `QuizBuilder` 결과와 Airflow `.db`가 모든 단어의 score·rank와 정답에서 같은지 비교한다 (Dec-36)
    - 방법: 로컬 Postgres로 12-21 퀴즈 JSON을 만들고, 옛 서버(`9de7031`, `PUT /admin/quizzes`로 Redis 등록)와 새 서버(같은 JSON으로 만든 `.db`)에 같은 요청을 보내 응답을 비교했다
    - 결과: 4,047건(guess 3,044: 1~999위 전부, 순위 밖 2,042, 정답 1, 없는 단어 2 / hint -1·0~1000 / give_up)에서 값 불일치 0. 994~1001위 동점 그룹도 양쪽 모두 999위까지만 순위를 줬다
    - 차이: hint 1000은 둘 다 422이고 에러 본문 문구만 다르다. 프론트는 상태 코드만 읽는다
    - 한계: 날짜는 12-21 하나다(옛 업로드가 과거 날짜를 받지 않음). guess는 38만 단어 중 표본이다
  - [x] (2026-12-23) 배포 시점에 그날과 전날의 `.db`가 모두 있어야 한다. game은 오늘·어제를 받는다. 12-22·12-23 파일이 있는 상태로 배포했다
  - [x] (2026-12-23) 배포와 함께 Airflow에서 Redis 갈래(`PUT /admin/quizzes`)와 옛 `GET /admin/quizzes/answers` 호출을 지운다. 남겨 두면 다음 정기 실행(수·금·일 17:00)이 404로 실패한다. Redis 갈래만 지웠다(`GET /admin/quizzes/answers` 호출은 원래 없었다). 12-23 17:00 정기 실행이 SQLite 업로드에 성공했고 `GET /admin/quizzes`로 새 날짜를 확인했다
- 목표: game이 파일을 읽고, Redis 퀴즈 쓰기와 조회 코드가 사라진다. 서버는 max_rank 설정을 갖지 않는다 (Dec-9, Dec-10, Dec-15, Dec-23, Dec-26)
- 할 일
  - `common/quiz_db.py`의 `QuizConnections`: worker별 `{date: conn}`. 그 날짜의 첫 요청에서 `mode=ro&immutable=1`, mmap 64MB로 열고, 새 날짜를 열 때 오늘·어제가 아닌 연결을 닫는다. 무효화 로직은 두지 않는다. `game/repository.py`는 요청마다 만들어 쿼리만 한다 (Dec-33)
  - `game/v2/service.py`: guess는 scores를 먼저 읽고 없을 때만 quiz 행으로 정답을 확인한다 (Dec-35). guess·hint·give_up에 표시 규칙 적용(score 반올림은 Airflow, Dec-34). 응답 형식은 그대로. NULL rank는 -1, 파일에 없는 rank의 hint는 도메인 예외 → 라우터가 422 `Invalid hint request` (Dec-26)
  - `configs.max_rank`와 hint 라우터의 `Path(le=max_rank)`를 지운다(`ge=0`은 남김). `docs/api/game-v2.md`의 rank 범위 422 본문을 고친다 (Dec-26)
  - 지운다: v1 라우터 전체 (Dec-32), 옛 `PUT /admin/quizzes`, `GET /admin/quizzes/answers`, `DELETE /admin/quizzes/{date}`, `QuizBuilder`, `RedisQuizData`, `Validator` 클래스 전체(`validate_quiz`·`validate_delete_date`·`validate_deleted_cnt`)와 DI 연결(`get_admin_service`의 `validator` 인자), `test_admin_validator.py` (Dec-28), Redis 퀴즈 key 코드(`fetch_all_answers` 포함), Nginx `location = /admin/quizzes`
- 완료 기준
  - 테스트 통과(guess 적중·정답·없는 단어·공개 범위 밖 단어, hint 0과 rank·범위 밖 rank 422, give_up, 파일 없는 날짜, 표시 규칙, 연결 정리)
  - prod 전환 직후 guess·hint·give_up이 Redis 때와 같은 응답을 준다(같은 날짜 샘플 비교)
  - 배포 뒤 fastapi 메모리(`docker stats`), 5xx, 응답 시간이 전환 전 수준이다. 부하 테스트는 하지 않는다 (Dec-36)

### Phase 3. 운영 정리
- 진행: [ ] 대기
- 목표: 남은 Redis 퀴즈 key와 수동 작업을 정리한다
- 할 일
  - [x] (2026-12-25) 기존 Redis 퀴즈 key가 TTL로 사라진 뒤(옛 코드의 만료 시각은 퀴즈 날짜 + 2일 00:05 KST라 12-25 00:05) `DEL quiz:index`. TTL이 없는 `quiz:index`만 남아 지웠다. `used_memory` 2.77MiB, `used_memory_rss` 4.94MiB(전환 전 173.5MiB)
  - SSH 사용자의 crontab에 `0 4 * * * find <repo>/sqlite/data -type f ! -name .gitkeep -mtime +30 -delete` 등록, runbook에 기록 (Dec-14, Dec-24, Dec-31)
  - runbook: 서버를 새로 만들 때 저장소를 SSH 사용자로 clone한다(`sqlite/data/`가 그 사용자 소유로 생긴다). 오늘 퀴즈 핫픽스는 Airflow `upsert_answer`(또는 `quiz_register_producer`)를 오늘 날짜로 돌려 올린 뒤 사람이 `docker compose restart fastapi` (Dec-13, Dec-29, Dec-30)
- 완료 기준
  - SSH에서 `redis-cli --scan --pattern 'quiz:*'`가 아무것도 내지 않는다 (Dec-23)
  - Redis `used_memory`가 기록 key 수준으로 줄었다
  - crontab이 등록되어 있고 runbook에 절차가 있다

## 4. Verification
- 테스트 규칙은 `fastapi/tests/README.md`를 따른다
- 각 Phase의 완료 기준
- 예상 효과 (전환 전후 비교. "지금"은 prod 측정, 조회 시간은 로컬 측정)

  | 항목 | 지금 | 예상 | 확인 방법 |
  |---|---|---|---|
  | 등록 중 게임 요청 실패 | 등록 7번 중 1~3번 500, 같은 초에 게임 Redis `TimeoutError` 수십 건, worker 재시작(2026-11-19, 2026-12-17) | 없음. 업로드가 앱과 Redis를 거치지 않는다 | 업로드 시간대(수·금·일 17:00 KST) 앱 로그의 `TimeoutError`·5xx 수, uvicorn worker 재시작 로그 |
  | 등록 때 서버 작업 | worker 이벤트 루프 정지(파싱 0.9~2.3s + 빌드 2.3~6.5s), Redis 쓰기 6.7~14.0s, CPU 2%→85% | 앱 작업 없음. sshd가 날짜별 파일(약 10MB)을 디스크에 쓰는 것뿐이다 | 업로드 중 Oracle 콘솔 CPU, guess p99 |
  | Redis 메모리 | `used_memory` 173.5MiB / `maxmemory` 256MiB, 대부분 퀴즈 7일 치(1일 `scores` 약 26.4MiB) | 퀴즈 key가 빠져 기록 key 수준으로 준다(약 170MiB 감소). `maxmemory` 초과로 쓰기가 실패할 위험도 사라진다 | Phase 3 뒤 `INFO memory` |
  | 퀴즈 데이터가 차지하는 메모리 | Redis 안 약 170MiB, 커널이 회수할 수 없다 | OS page cache 약 20MB(오늘·어제 파일 2개, worker끼리 공유, 회수 가능). worker 힙은 연결당 약 1MB (Dec-27) | `fincore`나 `vmtouch`로 퀴즈 파일 cache 상태, worker RSS |
  | 스왑 | 590MiB 사용(redis-server 137MiB, worker 각각 약 120MiB) | 준다. 얼마나 줄지는 예측하지 않는다. worker 스왑에는 퀴즈와 무관한 부분도 있다 | `free -h`, 프로세스별 `VmSwap` |
  | guess 단어 조회 | Redis pipeline 약 115μs(네트워크 왕복 포함) | 약 3μs(SQLite 직접 호출, mmap). 요청 전체 시간에서는 작은 차이다 | guess p99가 나빠지지 않는다 |
  | AOF rewrite | 대용량 퀴즈 쓰기가 AOF를 키운다(2026-12-17 rewrite 85초) | 퀴즈 쓰기가 없어 AOF 크기와 rewrite 시간이 준다 | `INFO persistence`의 `aof_current_size`, rewrite 소요 시간 |
  | 새로 생기는 비용: 디스크 | 없음 | 파일 약 10MB × 30일 보관 ≈ 300MB. 단어가 3배로 늘면 약 900MB | `du -sh sqlite/data` |

  - 원인은 확정하지 못했다(Context). 첫 줄의 실패가 사라지면 세 후보(스왑 압박, 이벤트 루프 정지, AOF rewrite) 중 무엇이었든 이 설계로 없어진 것으로 본다. 남아 있으면 퀴즈 등록 밖에 다른 원인이 있다는 뜻이라 다시 조사한다
- 배포 후 관찰
  - guess p99와 느린 조회(1ms 초과) 횟수. 나빠지면 Dec-9의 `to_thread`로 바꾼다
  - SFTP 업로드 중 guess p99가 평소와 같다(업로드가 앱을 거치지 않으므로 디스크 쓰기 영향만 본다)
  - 시스템 스왑 사용량과 worker RSS가 등록 전후로 커지지 않는다
  - 실제 어휘로 만든 `.db` 크기
  - 2026-12-23 17:00 정기 실행: Airflow 적재(빌드·업로드) 약 30초. Redis 등록 때는 3~6분 걸렸다
  - 2026-12-23 배포 직후 Redis: `used_memory` 53.74MiB, `used_memory_rss` 32.94MiB, `maxmemory` 256MiB. 새 퀴즈 등록이 멈춰 남은 건 12-22·12-23 퀴즈 key 2일 치(약 52.8MiB)뿐이다. rss가 used보다 작은 것은 손대지 않는 퀴즈 key 일부가 스왑에 나가 있기 때문으로 본다
  - 같은 날 `quiz:*` key 7개, TTL은 약 21시간(12-22 key)과 약 45시간(12-23 key)으로 그 날짜가 어제에서도 빠지는 자정 무렵 사라진다. `free -h` 스왑 163MiB 사용(전환 전 590MiB), available 377MiB
- 환경 확인
  - 서버 이미지 SQLite 버전에서 CHECK 제약의 한글 GLOB 범위가 같게 동작한다(로컬 3.37.2)
  - 서버 sshd가 `posix-rename@openssh.com` 확장을 지원한다(OpenSSH면 지원)

## 5. Prerequisites
- Airflow 저장소에서 `.db` 빌더, 업로드 전 검증(한글, 정답 제외, 단어 수 ≥ `max_rank`, rank 1..N 연속, WAL 아님, quiz 행 날짜 = 파일 이름 날짜), SFTP 업로드(`put(confirm=True)` + `posix_rename`)와 업로드 뒤 GET 비교가 준비되어 있다 (Dec-21, Dec-22)
- [x] Airflow가 이미 Redis에 등록된 날짜의 `.db`를 같은 정답으로 다시 만들 수 있다. 2026-12-18 사용자가 확인했다 (Dec-15)
- [x] Airflow가 서버에 SSH 키로 접속해 SFTP와 SSH 명령을 쓸 수 있다(게임 로그 수집에서 이미 쓴다). 2026-12-18 사용자가 확인했다 (Dec-21)
- TODO: 로그 수집용 SSH 키에 `authorized_keys`의 `command=` 같은 제한이 없는지. 있으면 쓰기용 키를 따로 만든다
- 서버 `sudo` 권한(2단계 Nginx reload. `sqlite/data/` 소유권 문제가 생기면 `chown`)
- 테스트 환경: `docker compose -f docker-compose.test.yml`

## 6. Glossary
- 업로드: Airflow가 SFTP로 `.db`를 임시 이름으로 올리고 `posix_rename`으로 `YYYY-MM-DD.db`에 덮어쓰는 것
- 교체: 임시 파일을 rename으로 `YYYY-MM-DD.db`에 덮어쓰는 것. 원자적이고, 열려 있는 연결은 예전 파일을 계속 읽는다
- 올린 뒤 확인: Airflow가 업로드 뒤 `GET /admin/quizzes`를 불러 응답의 정답이 자기가 만든 정답과 같은지 비교하는 것
- 1단계·2단계 배포: Dec-15의 전환 순서. 1단계는 파일 조회 API와 SFTP 업로드, 2단계는 game 전환과 Redis 퀴즈 코드 삭제
- 연결 캐시: worker마다 두는 `{date: conn}` dict(`QuizConnections`). 날짜별 파일의 연결을 키로 찾아 다시 쓰고, 오늘·어제가 아닌 항목은 닫는다. 같은 DB로 가는 연결 여러 개를 빌려주고 돌려받는 커넥션 풀과 다르다. 연결끼리 바꿔 쓸 수 없고 빌림·반납도 없다

## 7. Backlog
- 로그 포맷에 PID 추가(worker별 원인 구분)
- docker 로그 rotation 설정
- worker 수 2 → 1 검토
- `maxmemory-policy`를 명시적으로 설정할지 검토
- 오늘 파일 교체 자동 감지(inode 확인). 핫픽스가 잦아지면 다시 본다 (Dec-13)
- features를 도메인 기준으로 재구성: `docs/todo/domain-features.md`로 옮김 (Dec-39)
- 퀴즈 파일 상태 점검 API: `docs/todo/quiz-file-health-check.md`로 옮김 (Dec-37)
