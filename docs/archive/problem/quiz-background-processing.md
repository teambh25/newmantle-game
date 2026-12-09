# 퀴즈 등록 백그라운드 처리

## 배경

현재 Airflow DAG는 `PUT /admin/quizzes`를 호출하고, FastAPI는 요청 안에서 퀴즈 빌드와 Redis 저장을 모두 완료한 뒤 응답한다. Redis 쓰기는 청킹되어 긴 단일 명령의 점유 문제는 완화됐지만, 약 38만 개 단어를 처리하는 동안 HTTP 연결과 FastAPI worker가 계속 사용된다. 여러 날짜를 연속 등록하면 API timeout과 일반 게임 요청 지연 가능성도 남는다.

백그라운드 처리의 목적은 전체 연산량을 없애는 것이 아니라 무거운 작업을 사용자 요청 경로와 분리하고, 실패한 작업을 안전하게 재시도하는 것이다. Redis 부하는 그대로 발생하므로 현재의 청킹 저장은 유지한다.

## 권장 처리 흐름

내일 퀴즈를 사용할 시각에 등록을 시작하지 않고, 충분히 일찍 저장과 검증까지 완료한다.

1. Airflow DAG가 내일 퀴즈 파일을 영속적인 저장소에 업로드한다.
2. 등록 요청은 파일 위치, 대상 날짜와 작업 식별자를 전달하고 `202 Accepted`를 반환한다.
3. scheduler가 정해진 시각에 단발 동기화 명령을 실행해 파일 검증, `build_redis_quiz()`, Redis 청킹 저장을 수행한다.
4. 저장된 필드 수와 정답 데이터를 검증한 뒤 작업을 `READY`로 변경한다.
5. 게임 API가 날짜 기반 Redis key를 조회한다면 KST 날짜 변경 후 미리 저장된 퀴즈가 자동으로 사용된다. 별도 활성화가 필요하다면 스케줄러는 검증된 key를 가리키는 포인터만 변경한다.

```text
Airflow -> 파일 업로드 -> 작업 생성(202, PENDING)
                                        |
                                        v
                             scheduler의 quiz-sync 실행
                                        |
                               Redis 청킹 저장/검증
                                        |
                                      READY
```

## 작업 상태와 재시도

작업 상태는 최소한 `PENDING`, `PROCESSING`, `READY`, `FAILED`로 관리한다. 수정된 퀴즈는 다시 `PENDING`으로 전환한다. `job_id` 또는 대상 날짜로 상태를 조회할 수 있어야 하며, scheduler 실행 실패는 제한된 횟수와 backoff로 재시도한다.

동일 날짜의 재실행은 같은 결과를 만들어야 한다. 저장 도중 실패하면 최종 key는 유지하고 임시 key는 TTL로 정리한다. 재시도는 기존 임시 key를 초기화한 뒤 처음부터 실행하며, 검증이 완료된 데이터만 최종 key로 교체한다. `READY`가 아닌 내일 퀴즈는 알림 대상이며 자동 활성화하지 않는다.

## scheduler를 선택하는 이유

Redis와 FastAPI가 1 GB / 2 vCPU 인스턴스를 공유하고, 퀴즈 동기화는 하루 한 번이면 충분하다. Airflow도 상시 실행되지 않아 여러 날짜의 퀴즈를 미리 등록하는 역할에 가깝다. 따라서 상주 worker가 큐를 주기적으로 확인하는 비용과 운영 복잡도보다, 매일 저트래픽 시간에 단발 `quiz-sync` 명령을 실행하는 scheduler가 적합하다.

정기 실행 뒤 등록하거나 수정한 퀴즈는 다음 scheduler 실행까지 반영되지 않는다. 등록 또는 수정 시 해당 날짜를 `PENDING`으로 표시하고, 임박한 날짜의 긴급 수정에는 관리자용 `quiz-sync --date YYYY-MM-DD`를 수동 실행해 보완한다.

## scheduler 구현 선택

### 옵션 A: Supercronic 컨테이너 (권장)

Docker Compose에 `quiz-scheduler` 서비스를 추가하고, 컨테이너용 cron인 Supercronic이 매일 `python -m app.jobs.quiz_sync`를 실행하게 한다. 호스트 서버 설정 없이 Compose 안에서 관리할 수 있고, cron 설정이 단순하며 실행 로그가 컨테이너 표준 출력에 남는다. 다만 scheduler 컨테이너 하나가 상주하고, 서버 또는 컨테이너가 실행 시각에 꺼져 있으면 다음 실행 전까지 작업이 지연된다. `TZ=Asia/Seoul`을 명시하고, 동기화 명령은 재실행해도 안전하게 구현한다.

### 옵션 B: APScheduler 독립 컨테이너

FastAPI와 분리된 Python 컨테이너에서 APScheduler가 `quiz_sync` 함수를 매일 호출한다. 일정, 실행 중복 방지, 재시도 정책을 Python 코드로 세밀하게 제어할 수 있다. 반면 scheduler 코드와 라이브러리 의존성이 추가되고, 재시작 후 놓친 실행을 처리하려면 영속 job store 또는 시작 시 `PENDING` 작업을 검사하는 보완 로직이 필요하다. APScheduler를 FastAPI 프로세스 안에 넣으면 Uvicorn worker 재시작 및 다중 worker 문제로 중복 실행될 수 있으므로 사용하지 않는다.

### 옵션 C: systemd timer

호스트 OS의 systemd timer가 매일 `docker compose run --rm --no-deps quiz-sync`를 실행한다. `Persistent=true` 설정으로 서버 중단 중 놓친 실행을 부팅 후 보완할 수 있고, scheduler 컨테이너도 필요 없다. 다만 `/etc/systemd/system/` 설정과 서비스 활성화가 필요해 Compose만으로 운영할 수는 없다. 서버 호스트 설정을 관리할 수 있을 때 가장 견고한 선택이다.

현재는 호스트 설정 없이 Docker Compose로 운영하는 것을 우선하므로 옵션 A를 선택한다. scheduler는 1개만 실행하며, 동기화 명령은 `PENDING` 또는 `FAILED` 상태의 미래 날짜 퀴즈를 직렬 처리한다.

Airflow는 파일 위치와 대상 날짜를 등록하고 해당 날짜를 `PENDING`으로 표시한다. scheduler는 매일 저트래픽 시간에 동기화를 실행하고, 필요한 경우 관리자 명령으로 특정 날짜만 즉시 동기화한다.

파일은 컨테이너 로컬 경로가 아니라 Airflow와 scheduler가 실행하는 동기화 명령이 함께 접근할 수 있고 재시작 후에도 보존되는 저장소에 둔다.

초기 적용은 다음 순서로 진행한다.

1. Airflow가 실행될 때 필요한 날짜의 퀴즈 파일과 작업을 미리 등록한다.
2. 등록 작업 상태와 조회 API를 추가한다.
3. `quiz-sync` 동기화 명령과 scheduler 컨테이너를 추가한다.
4. 처리 시간, 실패율, Redis timeout과 게임 API 지연을 모니터링한다.
