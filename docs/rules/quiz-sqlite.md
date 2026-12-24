# 퀴즈 SQLite 파일 설정 규칙

퀴즈 데이터는 날짜마다 SQLite 파일(`YYYY-MM-DD.db`) 하나에 들어 있다. Airflow가 파일을 만들어 SFTP로 서버의 퀴즈 디렉터리에 올리고, 서버는 읽기만 한다. 파일을 만들 때, 올릴 때, 읽을 때의 설정을 정리한다.

## 전제
- 퀴즈 파일은 한 번 만들면 내용이 바뀌지 않는다. 고칠 때는 파일을 통째로 새로 만들어 교체한다
- 서버는 퀴즈 파일에 쓰지 않는다. 쓰기는 Airflow가 빌드할 때 한 번만 한다
- 그래서 동시 쓰기, 잠금, 롤백을 신경 쓰지 않는 설정을 쓴다

## 파일을 만들 때 (Airflow)

```sql
PRAGMA journal_mode = OFF;
PRAGMA synchronous = OFF;

CREATE TABLE scores (
    word  TEXT PRIMARY KEY CHECK (word NOT GLOB '*[^가-힣]*'),
    score REAL NOT NULL,       -- rounded to 2 decimals, shown as is
    rank  INTEGER            -- 1..max_rank, NULL beyond
) WITHOUT ROWID;
CREATE TABLE quiz (
    date        TEXT PRIMARY KEY,  -- same date as the file name
    answer      TEXT NOT NULL CHECK (answer NOT GLOB '*[^가-힣]*'),
    tag         TEXT NOT NULL,
    description TEXT NOT NULL
);

-- insert every row inside a single transaction
CREATE UNIQUE INDEX scores_rank ON scores(rank) WHERE rank IS NOT NULL;  -- after the inserts

PRAGMA user_version = 1;
```

- `journal_mode = OFF`: 롤백 journal을 쓰지 않는다. 빌드는 임시 파일에 하고, 실패하면 파일을 지우고 처음부터 다시 만든다. 그래서 되돌릴 일이 없다
- `synchronous = OFF`: 빌드하는 동안 fsync를 하지 않는다. 마지막에 연결을 닫은 뒤 업로드한다
- **WAL 모드는 쓰지 않는다**
  - WAL 설정은 파일 헤더에 남아서, 받는 쪽도 WAL 모드로 열게 된다
  - 서버는 `immutable=1`로 열기 때문에 `-wal` 파일을 보지 않는다. checkpoint되지 않은 데이터는 보이지 않는다
  - `OFF`와 `DELETE`는 헤더를 rollback 모드로 두므로 괜찮다
- rank 인덱스는 insert를 마친 뒤 만든다. 행마다 인덱스를 고치는 것보다 빠르다
- score는 소수 둘째 자리로 반올림한 값을 넣는다. 반올림 전 점수로 순위를 정한 뒤 반올림하므로, 반올림은 순위를 정하는 Airflow가 맡는다. 서버는 읽은 값을 그대로 응답한다 (game Dec-34)
- 몇 위까지 순위를 공개할지(max_rank)는 퀴즈 설정이라 Airflow가 정한다. 1..max_rank만 rank를 넣고 나머지는 NULL로 둔다. 서버는 max_rank 설정 없이 NULL을 -1로 표시한다
- `scores`는 `WITHOUT ROWID`로 둔다. word 인덱스와 테이블 본체가 B-tree 하나로 합쳐져 파일과 캐시가 대략 절반이 된다. `quiz`는 한 행이라 일반 테이블로 둔다
- 한글 CHECK는 INSERT 때만 계산되므로 서버의 읽기에는 비용이 없다
- 스키마를 바꾸면 `user_version`을 올리고 서버와 함께 배포한다
- 업로드 전 검증(Airflow 쪽): 단어가 모두 한글인지, 정답이 `scores`에 없는지, 단어 수가 max_rank 이상인지, rank가 1..max_rank로 이어지고 나머지는 NULL인지, `journal_mode`가 WAL이 아닌지, quiz 행의 날짜가 파일 이름의 날짜와 같은지
  - 서버는 반영 전에 검사하지 않는다. 도착한 파일은 로컬 파일과 같으므로(크기 확인, SSH MAC) 로컬 검사로 충분하다

## 파일을 올릴 때 (Airflow, SFTP)
- 날짜: 과거 날짜는 올리지 않는다. 오늘 날짜는 핫픽스로만 올린다
- 같은 퀴즈 디렉터리에 요청마다 다른 이름(`YYYY-MM-DD.db.<uuid>.tmp`)으로 `put(confirm=True)` 한다. `confirm=True`가 원격 파일 크기를 로컬 파일과 비교한다
  - 같은 디렉터리에 둬야 rename이 원자적이다
- `posix_rename`으로 `YYYY-MM-DD.db`에 덮어쓴다
  - SFTP 기본 `rename`은 대상 파일이 있으면 실패한다. 같은 날짜를 다시 올릴 수 있게 OpenSSH 확장(`posix-rename@openssh.com`)을 쓴다
- 실패하면 임시 파일만 지우고 기존 파일은 그대로 둔다
- 올린 뒤 `GET /admin/quizzes`를 불러, 응답의 정답이 만든 정답과 같은지 비교한다. 이 API는 game과 같은 쿼리로 quiz 행만 읽는다. scores 테이블은 읽지 않으므로 scores 스키마는 올리기 전 검사가 책임진다
- 업로드는 앱을 거치지 않으므로 앱 로그(`app.log`)에는 등록 기록이 없다. 업로드 성공·실패와 비교 결과는 Airflow task 로그가 기준이다. 서버에는 uvicorn access log에 `GET /admin/quizzes` 한 줄만 남는다 (Dec-41)
- 이미 열린 연결은 교체 전의 파일을 계속 읽는다. 오늘 파일을 교체했다면 사람이 서버에서 `docker compose restart fastapi`를 실행한다. Airflow는 재시작하지 않고 로그로 알리기만 한다 (Dec-30)
  - rename은 경로가 가리키는 inode만 바꾼다. 열린 연결(mmap 포함)이 옛 inode를 붙잡고 있어서, 이름은 사라졌지만 내용은 그대로 남는다(`lsof`에서 `(deleted)`). 오류 없이 옛 정답을 계속 쓴다
  - worker마다 열린 시점이 달라서, 재시작 전에는 worker끼리 옛 정답과 새 정답이 섞일 수 있다
  - 깨진 파일을 한 번 연 worker도 그 연결을 계속 쓴다. 고친 파일로 교체한 뒤에도 그 날짜 요청이 500이면 재시작을 빠뜨린 것이다
  - admin API로 연결만 다시 여는 방법은 쓰지 않는다. `--workers 2`에서 요청은 worker 하나에만 가서 다른 worker는 그대로 남는다
  - 옛 파일의 디스크 공간은 연결이 닫혀야 반환된다
- 퀴즈 디렉터리(`<repo>/sqlite/data`)는 저장소의 `.gitkeep`으로 git이 만든다. 저장소를 SSH 사용자로 clone·pull하므로 그 사용자 소유가 되고, fastapi 컨테이너에는 `:ro`로 mount된다
  - 디렉터리가 없을 때 docker가 만들면 root 소유가 되어 SFTP로 쓸 수 없다. `.gitkeep`이 있으면 git이 compose보다 먼저 만든다

## 파일을 읽을 때 (서버 game)

```python
conn = sqlite3.connect(f"file:{path}?mode=ro&immutable=1", uri=True)
conn.execute("PRAGMA mmap_size = 67108864")  # 64MB
```

`app/cores/sqlite.py`의 `connect_readonly`가 이 설정으로 연다. 파일을 열 때는 이 함수를 쓴다. game은 worker마다 열어 둔 연결(`QuizConnections`)로, admin은 요청마다 열고 닫는 `open_readonly`로 쓴다.

- `mode=ro`: 읽기 전용으로 연다
- `immutable=1`: 파일이 바뀌지 않는다고 가정한다. 잠금, journal 확인, 변경 감지를 모두 건너뛴다
  - 그래서 파일 내용을 그 자리에서 고치면 안 된다. 교체는 항상 임시 이름으로 올린 새 파일을 `posix_rename`으로 덮어쓴다
- worker마다 날짜별 연결(`QuizConnections`, `{date: conn}`)을 둔다. 앱이 시작할 때 만들고 종료할 때 닫는다. repo는 요청마다 여기서 연결을 받아 쿼리만 한다
  - 그 날짜의 첫 요청에서 연다. 파일이 없으면 기억하지 않아서, 나중에 올라온 파일은 다음 요청에서 열린다
  - 새 날짜를 열 때 플레이 기간(오늘·어제) 밖의 연결은 닫는다. 열린 연결이 남아 있으면 파일을 지워도 디스크 공간이 반환되지 않는다
  - 정답 행은 앱에서 캐시하지 않는다. 한 행짜리 테이블을 PK로 찾는 쿼리라 매번 읽어도 수 μs다
- 요청 처리 중에 동기로 직접 호출한다. 연결을 다른 스레드에 넘기지 않는다
- `mmap_size = 64MB`: 파일을 OS page cache에서 바로 읽는다. 기본값은 0이라 꺼져 있다
  - 할당량이 아니라 상한이다. SQLite는 파일 크기만큼만 매핑하고, 매핑된 페이지는 page cache를 공유하므로 힙이 늘지 않는다
  - 끄면 SQLite cache에 없는 페이지를 page cache에서 한 장씩 복사한다. 켜면 이 복사가 없어져 조회가 약 0.8μs 빨라진다(로컬 측정)
  - 64MB는 단어 풀이 3배(파일 약 30MB)로 커져도 전부 매핑된다. 넘는 부분은 원래대로 읽혀 동작은 같다
  - 매핑된 파일을 그 자리에서 자르면 worker가 `SIGBUS`로 죽는다. 최종 이름에 직접 `put`하면 같은 inode를 비운 뒤 다시 쓰므로 여기에 해당한다. 그래서 항상 임시 이름으로 올린 뒤 rename한다
  - rename 교체는 `SIGBUS`를 일으키지 않는다. 옛 inode가 살아 있어서 열린 연결은 옛 내용을 계속 읽는다(위 "파일을 올릴 때" 참고). mmap 여부와 관계없이 같다
- `cache_size`는 기본값(연결당 약 2MB)을 쓴다
  - 키우면 page cache에 이미 있는 페이지를 연결마다 힙에 한 벌 더 복사한다. mmap과 속도는 같고 메모리만 더 든다(3배 풀이면 연결당 약 34MB)

## 파일 삭제
- SSH 사용자의 cron이 업로드 후 30일이 지난 파일을 지운다: `find <repo>/sqlite/data -type f ! -name .gitkeep -mtime +30 -delete`. 실패한 업로드의 `.tmp`도 함께 지워진다. `.gitkeep`은 지우지 않는다
- 수동 삭제는 SFTP `remove`로 미래 날짜만 지운다. 오늘·어제 파일은 worker가 열어 두고 있을 수 있다
