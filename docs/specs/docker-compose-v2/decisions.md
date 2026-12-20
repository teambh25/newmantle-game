# Decisions — docker-compose-v2

영향도: `foundation` 스펙 간 · `significant` 여러 부분 · `local` 단일 단위
출처: `user-suggested` 사람이 제안·선택 · `ai-suggested` AI가 제안, 사람이 선택 · `ai-selected` AI가 제안·선택

### Dec-1. 같은 인스턴스에서 바꾼다
영향도: significant · 출처: user-suggested

문제: v2 전환을 지금 서버에서 할 것인가, 새 인스턴스를 만들어 옮길 것인가
옵션
  (A) 지금 서버에서 v1을 v2로 바꾼다
  (B) 새 인스턴스에 v2와 최신 Docker로 새로 세팅하고 DNS를 옮긴다
선택: A
근거: 목적은 compose 버전을 올리는 것뿐이다. A는 몇 분짜리 작업이고 요청이 몇 초 실패하는 정도다. B는 복구 절차를 연습할 수 있지만 Redis 데이터 이전, 인증서, DNS 전환 중 쓰기 분기, Airflow 연결 변경이 따라와 몇 시간짜리 작업이 된다. Claude가 B를 복구 훈련으로 권했으나 2026-12-21 사용자가 범위가 너무 커진다고 보고 A로 정했다
영향: Phase 2, Phase 3. B는 Backlog
상태: active

### Dec-2. 이미지 버전 고정은 이 작업에서 하지 않는다
영향도: local · 출처: ai-suggested

문제: `python:slim`과 버전 없는 `requirements.txt`를 전환 전에 고정할 것인가
옵션
  (A) 고정한 뒤 전환한다
  (B) 전환은 기존 이미지를 그대로 쓰고, 고정은 별도 작업으로 둔다
선택: B
근거: 기존 이미지를 다시 쓰면(Dec-3) 전환 중에 빌드가 없어 버전이 바뀌지 않는다. 고정하지 않은 버전의 위험은 배포나 인스턴스 재생성으로 이미지를 다시 빌드할 때 생기며 compose 버전과 관계없다. Claude가 처음에 A를 권했다가 두 문제를 섞었다고 정정했다(2026-12-21). 고정할 때는 오래된 버전에 머무르는 것이 아니라 최신으로 테스트한 버전을 적는다. 같은 배포에 묶으면 문제가 났을 때 compose·Python·라이브러리 중 무엇 때문인지 가리기 어렵다. 2026-12-21 사용자가 B를 확인하고 고정은 나중에 하기로 했다
영향: Scope Out, Backlog
상태: active

### Dec-3. 기존 fastapi 이미지에 v2 이름을 붙이고 `--no-build`로 띄운다
영향도: local · 출처: ai-selected

문제: v2가 v1과 다른 이미지 이름(`<project>-fastapi`)을 찾을 때 서버에서 새로 빌드하지 않게 하려면 어떻게 하나
옵션
  (A) 그대로 `docker compose up -d` (v2가 서버에서 빌드)
  (B) `docker tag <project>_fastapi <project>-fastapi` 뒤 `up -d --no-build`
  (C) compose 파일 fastapi에 `image:` 이름을 적는다
선택: B
근거: A는 버전이 고정되지 않은 베이스와 패키지로 빌드해 운영 중인 것과 다른 Python·라이브러리가 들어오고, 1GB 서버에서 `pip install`을 돌린다. B는 지금 돌고 있는 이미지를 그대로 쓰고, `--no-build`로 태그를 빠뜨려도 빌드 대신 에러로 멈춘다. C는 compose 파일과 로컬 환경까지 바꾸는데 이번 전환에 필요한 것이 아니다
영향: Phase 3
상태: active

### Dec-4. v1은 남기지 않고 지운다
영향도: local · 출처: user-suggested

문제: v2를 설치한 뒤 v1을 롤백용으로 남겨 둘 것인가
옵션
  (A) 남겨 둔다
  (B) 지운다
  (C) 지우고 v2 바이너리를 `docker-compose` 이름으로도 실행되게 둔다
선택: B
근거: 사용자가 2026-12-21 v1 삭제 권장을 찾아 제안했다. 두 도구가 이름 규칙이 달라 같은 프로젝트를 섞어 다루면 상태가 어긋난다. v2가 다시 만든 컨테이너를 v1이 제대로 다룬다는 보장이 없어 롤백 가치도 작다. C는 Airflow가 `docker-compose`를 부른다고 잘못 알았을 때 낸 안이다. 실제로 Airflow는 compose를 부르지 않으니(quiz-sqlite-store Dec-30) 문서만 고치면 된다. apt 패키지로 설치되어 있어 `rm`이 아니라 `apt remove`로 지운다(`rm`은 패키지 DB와 어긋나고 업그레이드 때 다시 생길 수 있다)
영향: Phase 2, Dec-7
상태: active

### Dec-5. v2는 Ubuntu 패키지 `docker-compose-v2`로 설치한다
영향도: local · 출처: ai-selected

문제: 엔진이 `docker.io`인 서버에 v2를 어떻게 설치하나
옵션
  (A) Ubuntu `docker-compose-v2` 패키지
  (B) Docker 공식 저장소 `docker-compose-plugin`
  (C) 정적 바이너리를 `/usr/local/lib/docker/cli-plugins/`에 둔다
선택: A (설치 목록에 `docker.io` 업그레이드가 있거나 패키지가 없으면 C)
근거: A는 `docker.io`와 같은 저장소라 apt로 관리되고 업데이트도 받는다. B는 공식 저장소를 추가해야 하고 `docker-ce`와 `docker.io`가 충돌한다. C는 엔진을 전혀 건드리지 않지만 업데이트를 손으로 해야 한다. 엔진이 업그레이드되면 데몬 재시작으로 모든 컨테이너가 재시작되므로 그 경우만 C로 간다
영향: Phase 2
상태: active

### Dec-6. 전환 직후 nginx를 재시작한다
영향도: local · 출처: ai-selected

문제: fastapi 컨테이너를 다시 만들면 IP가 바뀔 수 있는데, 시작할 때 IP를 한 번만 조회하는 nginx가 옛 IP로 보내는 것을 어떻게 막나
옵션
  (A) `up` 뒤 `docker compose restart nginx`
  (B) nginx에 `resolver 127.0.0.11`과 변수 `proxy_pass`를 넣어 IP를 다시 조회하게 한다
  (C) 아무것도 하지 않는다(12시간마다 하는 reload를 기다린다)
선택: A
근거: 이번 전환은 한 번이고 A는 명령 하나다. B는 nginx 설정을 바꾸는 별도 작업이고, 배포 때도 같은 문제가 있어 따로 다룰 가치가 있다. C는 최악의 경우 12시간 동안 502가 난다
영향: Phase 3, Backlog
상태: active

### Dec-7. 지금 쓰는 문서만 `docker compose`로 고친다
영향도: local · 출처: ai-selected

문제: 저장소 곳곳의 `docker-compose` 명령을 어디까지 고칠 것인가
옵션
  (A) `README.md`, `init_cerbot.sh`, `docs/rules/`만
  (B) `docs/specs/`, `docs/archive/`까지 모두
선택: A
근거: 사람이 서버에서 보고 실행하는 것은 README, 스크립트, rules다. specs와 archive는 당시 결정과 절차의 기록이라 고치면 이력이 흐려진다. Phase 3 뒤에 고친다. 먼저 고치면 v1 서버와 문서가 어긋난다
영향: Phase 4
상태: active
