# Auto deploy — Decisions

영향도: `foundation` 스펙 간 · `significant` 여러 부분 · `local` 단일 단위
출처: `user-suggested` 사람이 제안·선택 · `ai-suggested` AI가 제안, 사람이 선택 · `ai-selected` AI가 제안·선택

### Dec-1. 배포 방식은 GitHub Actions에서 SSH로 접속한다
영향도: significant · 출처: ai-selected

문제 — 무엇으로 서버에 배포를 실행하나?
옵션
  (A) GitHub Actions에서 SSH로 서버에 접속해 명령 실행
  (B) 서버에 GitHub self-hosted runner 설치
  (C) 서버 cron이 주기적으로 `git fetch`하고 바뀌었으면 pull
  (D) Oracle Cloud DevOps 파이프라인
선택 — A
근거 — 서버에 설치할 것이 없고, 테스트 통과 뒤에만 배포할 수 있고, 실행 기록이 GitHub에 남는다. SSH 22가 이미 `0.0.0.0/0`에 열려 있어 A의 유일한 조건을 만족한다. B는 runner가 1GB 서버에서 항상 메모리를 쓰고 업데이트도 관리해야 한다. C는 테스트 결과를 확인하기 어렵고 배포가 몇 분씩 늦으며 실패를 서버 로그에서만 볼 수 있다. D는 이 규모에 설정이 과하고 빌드 실행 비용이 무료 범위 밖일 수 있다
영향 — Phase 1, Phase 3, Dec-6
상태 — active

### Dec-2. 자동 배포는 fastapi 폴더 변경만 대상으로 한다
영향도: significant · 출처: user-suggested

문제 — 어떤 변경을 자동으로 배포하나?
옵션
  (A) 코드 변경만 자동, 인프라 변경은 직접
  (B) 인프라 변경까지 모두 자동
선택 — A
근거 — 코드 배포는 대부분이고 명령이 항상 같다(`pull`, `restart fastapi`). 인프라 배포는 드물고 매번 명령이 다르며, nginx나 redis가 멈추면 서비스 전체가 멈춘다. 서버에서 따로 할 일(백업, `.env` 수정)이 있는 경우도 많다. 2026-12-21 compose 전환 때도 nginx가 멈춰 있거나 재부팅 뒤 컨테이너가 올라오지 않는 등 예상 밖의 일이 있었다
영향 — Scope, Dec-3, Dec-4
상태 — active

### Dec-3. fastapi 폴더 안에서도 requirements와 Dockerfile은 자동 배포에서 뺀다
영향도: local · 출처: ai-selected

문제 — `fastapi/requirements*.txt`, `fastapi/Dockerfile` 변경도 자동 배포하나?
옵션
  (A) 빼고, 바뀌었으면 자동 배포를 멈춘다
  (B) 바뀌었으면 `up -d --build`와 `restart nginx`를 자동으로 실행
선택 — A
근거 — 이 파일들은 이미지 빌드가 필요해 `restart fastapi`로 반영되지 않는다. B는 명령이 정해져 있어 자동화할 수 있지만 1GB 서버에서 빌드가 돌고, 컨테이너를 새로 만들어 nginx 재시작이 필요하며, 자주 있는 일이 아니다. 익숙해지면 B로 넘긴다(Backlog)
- 배포 워크플로의 실행 조건에서도 이 파일들을 뺀다. 이 파일만 바뀐 push로는 워크플로가 실행되지 않아, 변경 없는 fastapi 재시작이나 불필요한 실패가 생기지 않는다. 직접 배포를 잊으면 다음 코드 배포가 Dec-4에 걸려 멈추므로 누락도 드러난다
영향 — Dec-4
상태 — active

### Dec-4. 대상 밖 파일이 섞이면 pull하기 전에 멈춘다
영향도: significant · 출처: ai-suggested

문제 — 서버 HEAD와 새 커밋 사이에 대상 밖 변경이 있으면 어떻게 하나?
옵션
  (A) pull하기 전에 멈추고 직접 배포를 안내한다
  (B) pull은 하고 재시작 명령만 건너뛴다
선택 — A
근거 — 파일을 받아 오는 것만으로 반영되는 설정이 있다. nginx 설정은 12시간마다 reload되어 아무도 보지 않는 시점에 반영되고, redis 설정과 compose 파일은 다음 재시작 때 반영된다. B는 이 변경을 의도하지 않은 시점에 반영되게 만든다
- 통과시키는 파일: `fastapi/**`(Dec-3 제외), `docs/**`, `*.md`, `.github/**`. 서버에서 실행 중인 것에 영향이 없거나 `restart fastapi`로 반영되는 파일이다
- 비교 기준은 직전 커밋이 아니라 서버 HEAD다. 인프라만 바뀐 push는 배포 워크플로가 실행되지 않으므로, 다음 코드 배포 때 그 변경이 비교 범위에 들어가 멈춘다
영향 — Phase 3, Verification
상태 — active

### Dec-5. Airflow 시간대에는 배포하지 않는다
영향도: local · 출처: ai-selected

문제 — 머지 시각이 Airflow 작업 시간과 겹치면 어떻게 하나?
옵션
  (A) 16:50~17:40 KST에는 배포하지 않고 실패한다. 나중에 수동 실행으로 다시 배포한다
  (B) 시간과 상관없이 배포한다
  (C) 자동 실행 없이 수동 실행만 둔다
선택 — A
근거 — 퀴즈 등록(17:00)과 통계 flush(17:30) 중에 fastapi가 재시작되면 Airflow 요청이 실패한다. 작업은 다시 실행해도 안전하지만 사람이 확인해야 한다. 앞뒤로 10분 여유를 뒀다. C는 사용자가 원한 자동 배포가 아니다
영향 — Phase 3
상태 — active

### Dec-6. 배포 전용 SSH 키를 쓰고 서버 host key를 고정한다
영향도: local · 출처: ai-selected

문제 — GitHub Actions가 어떤 키로 서버에 접속하나?
옵션
  (A) 배포 전용 키를 새로 만들어 Secrets에 저장, 서버 host key는 `known_hosts`로 고정
  (B) 지금 쓰는 개인 키를 Secrets에 저장
  (C) host key 확인을 끈다(`StrictHostKeyChecking=no`)
선택 — A
근거 — 전용 키는 새어도 서버의 `authorized_keys`에서 그 줄만 지우면 된다. B는 키가 새면 개인 접속까지 바꿔야 한다. C는 중간에서 서버를 가장한 접속을 막지 못한다
영향 — Phase 1
상태 — active

### Dec-7. 배포 뒤 공개 주소의 `/openapi.json`으로 응답을 확인한다
영향도: local · 출처: ai-selected

문제 — 배포가 성공했는지 무엇으로 확인하나?
옵션
  (A) `https://api.newmantle.kr/openapi.json`이 200을 응답하는지 확인
  (B) health 전용 엔드포인트를 새로 만든다
  (C) 게임 API를 호출한다
선택 — A
근거 — Redis나 DB를 건드리지 않고 fastapi 프로세스가 떠 있는지 확인할 수 있고, nginx를 거친 실제 경로를 본다. 재시작 직후 502가 날 수 있어 몇 번 다시 시도한다. B는 코드 변경이 필요해 이 작업 범위 밖이다(Backlog). C는 Redis와 퀴즈 데이터에 따라 결과가 달라진다
영향 — Phase 3
상태 — active

### Dec-8. CI 테스트는 테스트용 값으로 만든 .env를 쓴다
영향도: local · 출처: ai-selected

문제 — CI에서 `docker-compose.test.yml`이 마운트하는 `.env`를 어떻게 준비하나?
옵션
  (A) 워크플로에서 비밀이 아닌 테스트용 값으로 `.env`를 만든다
  (B) 운영 `.env`를 Secrets에 넣고 복원한다
선택 — A
근거 — 테스트는 `redis-test`, `postgres-test` 컨테이너만 쓰고 운영 값이 필요 없다. B는 운영 비밀을 GitHub에 하나 더 두게 된다
영향 — Phase 2
상태 — active
