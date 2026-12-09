# upsert_quiz 병목 분석

## 문제 상황
- 서버: 2 vCPU / 1GB RAM
- 기술 스택: FastAPI (asyncio, 2 Uvicorn worker) + Redis (single-threaded) + Nginx
- 현재 사용 패턴
  - 퀴즈 등록 API(`PUT /admin/quizzes`)는 Airflow Dag에 의해 주기적(월/금/일)으로 호출되어서 퀴즈가 등록됨
  - 한번 Dag에서 7번씩 API를 호출해 7일치 퀴즈를 한번에 등록함
- 문제 : 퀴즈 등록 API 호출 초반 1~2회에서 500이 발생하고, 약 1분 뒤 재시도하면 성공하는 패턴이 관찰됨

## 문제 A: Redis 응답 timeout
- 문제 발생 시점의 서버 로그에서는 **Redis 응답 대기 timeout**이 반복해서 확인됐다. 다만 기존 로그만으로는 이 예외를 실패한 퀴즈 등록 요청과 직접 연결할 수 없다. 해당 요청에서 발생한 예외가 맞다면, Redis 클라이언트가 `socket_timeout=2` 안에 응답을 받지 못해 500으로 이어진 것이다. 이 timeout은 원인이 아니라 관찰된 결과다.
- 퀴즈 하나의 vocabulary는 약 **38만 개 단어**다. 등록 API는 이를 하나의 대형 Redis hash로 저장하며, 이때 실행하는 대형 `HSET`이 Redis 응답 지연의 가장 유력한 원인 후보다.

### 대형 Redis 명령과 응답 지연

생성된 `scores_map`은 38만 개 필드를 가진 big key다. 이를 하나의 `HSET`으로 전송하면 Redis가 명령을 처리하는 동안 다른 클라이언트의 `HGET`, `EXISTS` 같은 명령도 대기할 수 있다. `await pipe.execute()` 자체는 FastAPI 이벤트 루프를 양보하지만, Redis의 명령 처리 여유를 만들어 주지는 않는다. 이 때문에 퀴즈 등록 요청 자체 또는 같은 Redis를 사용하는 다른 API가 2초 안에 응답을 받지 못할 가능성이 있다.

측정된 `redis_pipeline_execute=5.680s`는 Redis 서버의 `HSET` 실행 시간만 뜻하지 않는다. Redis 클라이언트의 명령 직렬화, 네트워크 전송, 서버 처리, 응답 대기를 모두 포함한 시간이다.

### 측정 결과와 확인되지 않은 범위

| 구간 | 시간 |
|---|---:|
| body_read (Nginx → FastAPI) | 0.014s |
| pydantic_parse | 1.048s |
| build_redis_quiz | 2.395s |
| redis_pipeline_execute | 5.680s |
| **합계** | **약 9.1s** |

현재 로그만으로는 다음 두 상황 중 어느 것이 실제 500을 발생시켰는지 확정할 수 없다.

1. 퀴즈 등록 API의 대형 Redis 작업 자체가 2초를 초과한 경우
2. 동시에 실행된 등록 또는 일반 API가 Redis를 공유하면서 경합한 경우

이를 구분하려면 요청 ID와 API 경로, Redis 명령·키·소요 시간을 함께 기록하고 Redis `SLOWLOG`를 확인해야 한다. 다만 두 상황은 모두 38만 개 데이터를 한 요청과 한 Redis 명령에 집중시키는 구조에서 시작하므로, 요청 경로 분리와 Redis 명령 청킹은 원인 확정 전에도 유효한 개선책이다.

```python
# repository.py
async with self.rd.pipeline(transaction=True) as pipe:
    pipe.unlink(tmp_scores_key, tmp_ranking_key)
    pipe.hset(tmp_scores_key, mapping=quiz.scores_map)
    pipe.hset(tmp_ranking_key, mapping=quiz.ranking_map)
    pipe.expireat(tmp_scores_key, quiz.expire_at)
    pipe.expireat(tmp_ranking_key, quiz.expire_at)
    pipe.rename(tmp_scores_key, quiz.keys.scores_key)
    pipe.rename(tmp_ranking_key, quiz.keys.ranking_key)
    pipe.set(quiz.keys.answers_key, quiz.answer, exat=quiz.expire_at)
    pipe.sadd("quiz:index", quiz.keys.answers_key)
    await pipe.execute()
```

### 해결책 A-0: Redis client timeout 증가 (단기 완화)

Redis client의 `socket_timeout`을 늘리면 응답이 2초를 초과하더라도 퀴즈 등록 API가 바로 500을 반환하지 않게 할 수 있다. 변경이 작고 빠르게 적용할 수 있으며, 불필요한 Airflow 재시도도 줄일 수 있다.

다만 처리 시간을 줄이는 것이 아니라 기다리는 시간을 늘리는 방법이다. 대형 `HSET`의 Redis 점유와 다른 API의 대기는 그대로 남고, 전역 timeout을 늘리면 게임 API의 실패 응답까지 늦어질 수 있다. 따라서 적용한다면 일반 게임 API와 분리된 퀴즈 등록용 Redis client에만 제한적으로 설정한다.

이 방법은 긴급한 500 완화를 위한 임시 대응이며, 다른 API까지 보호하려면 A-1 청킹을 적용해야 한다.

### 해결책 A-1: Redis HSET 청킹 (적용 완료)

현재의 퀴즈 생성 및 게임 조회 구조는 유지하고 Redis 쓰기 단위만 줄였다. 약 38만 개 필드를 단일 `HSET`으로 보내지 않고 여러 청크로 나눠, 명령 사이에 게임 API의 Redis 요청이 처리될 기회를 제공한다.

청크는 임시 key에 누적하고, 전체 필드 수 검증이 끝난 데이터만 최종 key로 교체하도록 구현했다. 저장이나 검증이 실패한 임시 데이터는 TTL로 정리되며, 다음 재시도는 기존 임시 key를 초기화한 뒤 처음부터 실행한다. API는 기존과 동일하게 최종 저장이 완료된 후 성공을 반환한다.

청크 크기가 너무 작으면 왕복 횟수와 전체 등록 시간이 늘어나므로 다음 지표를 기준으로 조정한다.

- 청크별 Redis 실행 시간이 `socket_timeout=2`보다 충분히 짧은지
- 게임 API의 Redis timeout이 사라지는지
- 퀴즈 전체 등록 시간이 얼마나 변하는지
- 기존 key와 임시 key가 함께 존재할 때 메모리가 충분한지

이 방법은 Redis의 긴 단일 명령 점유를 완화하지만 `build_redis_quiz()`의 CPU 병목은 해결하지 않는다.

### 해결책 A-2: Vocabulary 볼륨 축소 (장기 검토)

- 38만 단어 중 일부만 미리 저장하고 나머지를 요청 시 계산하면 Redis 명령 크기와 build 비용을 근본적으로 줄일 수 있다.
- 다만 현재 구조는 퀴즈 생성 로직과 게임 로직을 분리하기 위해 모든 결과를 미리 계산해 저장하도록 설계됐다. A-2를 적용하면 게임 조회 시 계산 로직이 추가되어 이 설계 경계가 달라질 수 있다.
- 변경 범위와 제품 영향이 크므로 현재 timeout의 우선 해결책에서는 제외하고, A-1 적용 후에도 데이터 크기 자체가 문제가 될 때 재검토한다.

## 문제 B: 애플리케이션 CPU 병목

`build_redis_quiz()`는 38만 개 단어를 정렬하고 dict를 생성한다. O(N log N) 정렬과 O(N) map 생성이 `async` 요청 안에서 동기로 실행되므로, 측정상 약 2.4초 동안 해당 Uvicorn worker의 이벤트 루프를 점유한다.

이 작업은 Redis 명령을 실행하기 전에 끝나므로, 현재 분석에서 Redis timeout의 직접 원인으로 보기는 어렵다. 다만 여러 등록 요청이 겹치면 2개의 Uvicorn worker가 모두 CPU 작업에 묶여 일반 API의 처리량과 응답 시간이 나빠질 수 있다. 따라서 Redis timeout 해결과는 별도로 개선할 가치가 있다.

```python
# service.py
rd_quiz = self.quiz_builder.build_redis_quiz(quiz)  # CPU-bound, blocks event loop
```

### 해결책 B-1: 클라이언트에서 퀴즈 생성

- 현재는 약 38만 개의 score를 받아 정렬 후 Top N개를 뽑아 랭킹을 만들고, 각각을 Redis에 넣기 위해 serialize 하는데 둘 모두를 클라이언트로 빼면 서버 연산이 가벼워짐.
- **장점**: build 2.4초를 서버에서 완전히 제거.
- **단점**:
  - 정렬/랭킹 로직이 클라이언트로 이동 → 스코어링 알고리즘 변경 시 클라이언트 재배포 필요. API-클라이언트 커플링이 커짐.
  - 요청 바디가 훨씬 커짐. 지금도 `pydantic_parse`가 1초인데 직렬화된 scores/ranking을 통째로 받으면 body_read + parse 시간이 오히려 증가할 수 있음. build 2.4초를 parse 3~4초로 옮기는 결과가 될 위험.
  - 관리자 API라 신뢰 문제는 작지만, 잘못된 포맷 업로드가 그대로 Redis에 박히므로 서버 측 검증이 필수이며 검증 비용이 build 비용에 근접할 수 있음.

### 해결책 B-2: `asyncio.to_thread` / `ProcessPoolExecutor`로 build 격리

- `build_redis_quiz()`를 별도 스레드/프로세스에서 실행해 이벤트 루프를 양보.
  ```python
  rd_quiz = await asyncio.to_thread(self.quiz_builder.build_redis_quiz, quiz)
  ```
- **장점**: 코드 변경이 극히 작음. 해결책 B-1과 달리 API 계약 변경 없음.
- **단점**:
  - 순수 파이썬 CPU 작업은 GIL 때문에 thread로는 동시성 이득이 제한적 → `ProcessPoolExecutor`가 더 확실.
  - 2 vCPU / 1GB 환경에서 워커 프로세스를 추가로 띄우는 메모리 부담 검토 필요.

## 공통 해결책: 요청 경로 분리와 전체 부하 감축

### C-1) 백그라운드 처리 / 중복 제거
- 현재는 퀴즈를 upsert로 3일에 한 번 일주일치씩 저장해 최신성을 보장하는 구조 (중복으로 날짜에 대한 업데이트 존재).
- 7일치 퀴즈 등록을 미리 해둘 필요가 없어지면 메모리 절약과 중복된 연산 제거 효과.
- **효과**: 주 3회 × 7일 = 21회 중복 → "하루 한 번 내일치만 생성" 시 주 7회로 약 1/3 감소. 호출당 대용량 작업은 남지만, 총 부하와 게임 API 영향 시간을 줄임.
- **확장**: upsert를 별도 워커/큐로 빼고 API는 즉시 202를 반환하면 CPU build와 대기 시간이 FastAPI 요청 처리를 점유하지 않는다. 단 워커도 같은 Redis를 사용하므로 Redis 장시간 점유는 해결되지 않으며 반드시 청킹과 병행해야 한다.
- **주의**: 스케줄 자동화로 바꾸면 실패 시 재시도/알림 장치 필요 (현재는 사람이 수동 배치하므로 실패를 즉시 인지).

### 조합 추천

- 즉각적인 500 완화가 필요하면 퀴즈 등록용 Redis client에만 timeout 증가를 적용한다.
- **A-1 청킹 적용 완료**: 현재 퀴즈 및 게임 구조를 유지하면서 Redis의 긴 단일 명령을 분할했다.
- 요청 로그와 Redis `SLOWLOG`를 확인해 timeout 해소 여부를 검증한다.
- timeout이 해소되더라도 요청 worker 점유나 전체 부하가 문제라면 **별도 워커/큐 처리**와 **C-1 등록 횟수 축소**를 추가한다.
- **A-2**는 퀴즈 생성과 게임 로직의 경계를 변경할 수 있으므로 장기 개선안으로 보류한다.
- **B-1**은 얻는 이득 대비 API 계약 변경과 parse 비용 증가 리스크가 있어 우선순위가 낮음.
