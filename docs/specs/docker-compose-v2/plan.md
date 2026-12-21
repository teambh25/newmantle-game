# 서버의 docker compose를 v1에서 v2로 바꾼다
> apt로 설치된 v1(`docker-compose`)을 지우고 Ubuntu 패키지 `docker-compose-v2`를 설치한다. 지금 돌고 있는 fastapi 이미지를 그대로 다시 쓰고(빌드 없음), 같은 인스턴스에서 바꾼다 (Dec-1, Dec-3, Dec-4, Dec-5)

## 1. Context
- 배경
  - 서버는 v1(Python으로 만든 `docker-compose`)으로 컨테이너를 띄우고 있다. v1은 2023년에 지원이 끝나 보안·호환성 수정이 없다. Docker 엔진 25 이상에서 컨테이너를 다시 만들 때 `KeyError: 'ContainerConfig'`로 실패하는 문제가 알려져 있다
  - 로컬 dev는 이미 v2를 쓴다. 테스트 명령도 `docker compose -f docker-compose.test.yml`이다
  - 인스턴스를 새로 만들면 v2가 기본으로 깔린다. 지금 바꿔 두면 복구 때 처음으로 v2를 쓰는 일이 없다
- 서버 상태 (2026-12-21 확인)
  - `dpkg -S /usr/bin/docker-compose` → `docker-compose` 패키지(apt로 설치한 v1)
  - `dpkg -S /usr/bin/docker` → `docker.io` 패키지(Ubuntu 기본 Docker 엔진)
  - `docker compose` → unknown command(v2 플러그인 없음)
  - v1: `docker-compose` 1.29.2 (docker-py 5.0.3, CPython 3.10.12). OS는 Ubuntu 22.04
  - 엔진: `docker.io` 29.1.3 (`29.1.3-0ubuntu3~22.04.2`, 2026-04 빌드). v1이 나올 때보다 훨씬 새 엔진이다. v1은 엔진 25 이상에서 컨테이너를 다시 만들 때 `KeyError: 'ContainerConfig'`로 실패하는 문제가 알려져 있다. 엔진 29는 지원하는 최소 API 버전도 올렸다. 그래서 지금 v1으로 `up`이나 `restart`를 하면 실패할 수 있다
  - (2026-12-21 확인) 실제로 v1의 `docker-compose restart`가 실패한다. `docker-compose ps`는 된다. 핫픽스 뒤 재시작을 지금은 v1으로 할 수 없다
  - fastapi 이미지: `newmantle-game_fastapi:latest` (`3c5296a063a2`, 228MB). 프로젝트 이름은 `newmantle-game`이다
  - 네트워크: `newmantle-game_default`. 라벨이 `com.docker.compose.network=default`, `com.docker.compose.project=newmantle-game`이라 v2가 같은 네트워크로 알아본다
- v1과 v2의 차이 중 이 작업에 닿는 것
  - 컨테이너 이름: `newmantle-game_fastapi_1` → `newmantle-game-fastapi-1`. v2가 v1 컨테이너를 같은 서비스로 알아보지만 config hash가 달라 컨테이너를 다시 만든다. 몇 초간 요청이 실패한다
  - 빌드한 이미지 이름: `newmantle-game_fastapi` → `newmantle-game-fastapi`. 그대로 `up`하면 v2가 이미지를 못 찾고 서버에서 새로 빌드한다(Dec-3)
  - 네트워크 이름은 같다(`newmantle-game_default`). 로컬 dev에서 v2가 만든 네트워크도 `newmantle-game_default`다
  - 최상위 `version: '3'`은 무시되고 경고만 낸다. `docker compose config -q`는 로컬에서 통과했다
- 외부 제약
  - 서버 한 대(2 vCPU / 1GB RAM)에 fastapi(worker 2개), redis, nginx, certbot이 함께 돈다. 서버에서 이미지를 빌드하지 않는다(Dec-3)
  - 데이터는 모두 바인드 마운트다: `./redis/data`(AOF, `appendfsync everysec`), `./sqlite/data`, `./certbot/conf`. 네임드 볼륨이 없다
  - 컨테이너끼리는 서비스 이름으로 통신한다: nginx → `fastapi:5000`, fastapi → `redis`
  - Airflow는 서버에서 `docker-compose`를 실행하지 않는다. 핫픽스 뒤 재시작도 사람이 한다(quiz-sqlite-store Dec-30). 서버의 compose 명령은 사람이 문서를 보고 실행하는 것뿐이다
  - Airflow 일정을 피한다: 퀴즈 등록 수·금·일 17:00 KST, stats flush 매일 17:30 KST
  - Docker 엔진(`docker.io`)은 이 작업에서 업그레이드하지 않는다. 데몬이 재시작되면 모든 컨테이너가 재시작된다(Dec-5)

## 2. Scope
- In
  - 서버에서 v1 제거(`apt remove docker-compose`), v2 설치(`docker-compose-v2`) (Dec-4, Dec-5)
  - 기존 fastapi 이미지에 v2 이름 태그를 붙이고 `--no-build`로 전환 (Dec-3)
  - 전환 직후 nginx 재시작 (Dec-6)
  - 지금 쓰는 문서와 스크립트의 `docker-compose` 명령을 `docker compose`로 바꾸기: `README.md`, `init_cerbot.sh`, `docs/rules/` (Dec-7)
- Out
  - 이미지 버전 고정(`python:slim`, `requirements.txt`). 이미지를 다시 빌드할 때마다 생기는 문제라 compose 버전과 별개다 (Dec-2)
  - 새 인스턴스로 옮기기, 복구 절차(`instance-recovery.md`)의 `TODO` 채우기 (Dec-1)
  - Docker 엔진 업그레이드 (Dec-5)
  - nginx가 upstream IP를 다시 조회하게 하는 설정(`resolver`) (Dec-6)
  - compose 파일의 `version:` 키 삭제
  - `docs/specs/`, `docs/archive/`의 옛 명령 고치기. 당시 기록이다 (Dec-7)

## 3. Plan

### Phase 0. 설계 결정
- 진행: [x] 완료 (2026-12-21)
- 완료 기준: 전환 방식·이미지 재사용·v1 처리·v2 설치 방법이 Dec-1~Dec-7로 기록되어 있다

### Phase 1. 사전 확인과 백업
- 진행: [x] 완료 (2026-12-21)
- 할 일
  - [x] (2026-12-21) v1 설치 방법: apt 패키지 `docker-compose`
  - [x] (2026-12-21) 엔진 출처: `docker.io`
  - [x] (2026-12-21) v2 플러그인: 없음
  - [x] (2026-12-21) 버전 기록: v1 1.29.2, 엔진 29.1.3 (1. Context)
  - [x] (2026-12-21) fastapi 이미지 이름: `newmantle-game_fastapi:latest`
  - [x] (2026-12-21) 네트워크 라벨: `com.docker.compose.network=default` 있음
  - [x] (2026-12-21) 백업: `redis/data`, `.env`
- 완료 기준: 위 값이 모두 이 문서에 적혀 있고 `redis/data` 백업이 있다

### Phase 2. v1 제거와 v2 설치
- 진행: [x] 완료 (2026-12-21. apt `docker-compose-v2`로 설치. `apt remove` 때 v1의 Python 의존성(`python3-docker` 등)은 autoremove 대상으로만 남았다. `needrestart`의 서비스 재시작 화면은 Esc로 넘겨 Docker를 재시작하지 않았다)
- 할 일
  - `sudo apt remove docker-compose`(`-y` 없이). 지울 목록에 `docker-compose`만 있는지 본다. `docker.io`가 있으면 멈춘다
  - `sudo apt install docker-compose-v2`(`-y` 없이). 설치 목록에 `docker.io` 업그레이드가 있거나 패키지를 찾지 못하면(Ubuntu 버전에 따라 없을 수 있다) 멈추고, 정적 바이너리를 `/usr/local/lib/docker/cli-plugins/docker-compose`에 둔다 (Dec-5)
  - 실행 중인 컨테이너는 이 단계에서 영향을 받지 않는다. compose는 엔진에 명령을 보내는 클라이언트일 뿐이다
- 완료 기준: `which docker-compose`가 비어 있고, `docker compose version`이 v2.x를 출력하고, `sudo docker ps`의 컨테이너가 그대로 떠 있다

### Phase 3. 전환
- 진행: [x] 완료 (2026-12-21. `Building` 없이 fastapi를 기존 이미지로 다시 만들었다. 서비스에서 퀴즈 동작 확인)
- 실제로 일어난 일
  - `redis:8.2-alpine` 이미지가 서버에 없어서 v2가 새로 받았다. 기존 redis 컨테이너는 다른 태그의 이미지로 돌고 있었고, 버전이 바뀌었을 수 있다. 전환 뒤 데이터가 그대로인 것을 확인했다
  - nginx는 멈춰 있다가 `up` 때 `Started`로 켜졌다. v1의 `restart`가 실패할 때 멈춘 것으로 보인다. 새로 켜지면서 새 fastapi 주소를 읽었기 때문에 `restart nginx`는 하지 않았다
  - 핫픽스 뒤 재시작 절차를 v2로 확인했다. `sudo docker compose restart fastapi` 뒤 nginx를 재시작하지 않아도 200 응답이 왔다. v1에서는 이 명령이 실패했다
- 할 일 (트래픽이 적은 시간, 17:00~17:30 KST 피함)
  - `sudo docker tag newmantle-game_fastapi newmantle-game-fastapi` (Dec-3)
  - `sudo docker compose up -d --no-build`. 이미지를 못 찾으면 빌드하지 않고 에러로 멈춘다
  - `sudo docker compose restart nginx` (Dec-6)
  - 네트워크 라벨 오류가 나면 `sudo docker compose down` 뒤 `up -d --no-build`로 네트워크를 새로 만든다. 이때는 수십 초간 끊긴다
- 완료 기준: `up` 출력에 `Building`이 없고, 4. Verification의 서버 항목을 모두 통과한다

### Phase 4. 문서 명령 갱신
- 진행: [x] 완료 (2026-12-21)
- 할 일
  - `README.md`, `init_cerbot.sh`, `docs/rules/instance-recovery.md`, `docs/rules/redis.md`, `docs/rules/quiz-sqlite.md`의 `docker-compose`를 `docker compose`로 바꾼다 (Dec-7)
- 완료 기준: `grep -rn "docker-compose " README.md init_cerbot.sh docs/rules`가 비어 있다(파일 이름 `docker-compose.yml`은 남는다)

## 4. Verification
- 로컬(완료, 2026-12-21): `docker compose config -q`가 `docker-compose.yml`을 통과한다(경고는 `version` obsolete뿐)
- 서버, Phase 3 직후
  - `sudo docker compose ps`: fastapi, redis, nginx, certbot이 모두 Up
  - `up` 출력에 `Building`이 없다. `sudo docker images`에 새로 빌드된 이미지가 없다
  - `sudo docker compose exec redis redis-cli ping` → `PONG`, `DBSIZE`가 전환 전과 비슷하다
  - 도메인으로 요청: 오늘 퀴즈 guess가 된다(nginx → fastapi → redis 경로), 로그인 사용자 통계 조회가 된다(Supabase 경로)
  - 502가 나면 nginx가 옛 fastapi IP를 쥐고 있는 것이다. nginx를 다시 재시작한다
- 다음 날: 17:30 stats flush가 Airflow에서 성공했다

## 5. Prerequisites
- 서버 SSH 접속과 sudo 권한
- 트래픽이 적고 Airflow 일정(17:00, 17:30 KST)과 겹치지 않는 시간
- `redis/data`를 복사할 디스크 여유
- 롤백: v2에서 고칠 수 없으면 `sudo apt install docker-compose`로 v1을 다시 설치할 수 있다. 다만 v2가 다시 만든 컨테이너를 v1이 제대로 다루는지는 확인하지 않았다

## 6. Glossary
- v1: Python으로 만든 단독 명령 `docker-compose`. 지원 종료
- v2: Go로 만든 Docker CLI 플러그인 `docker compose`. Ubuntu에서는 `docker-compose-v2` 패키지, Docker 공식 저장소에서는 `docker-compose-plugin` 패키지
- `docker.io`: Ubuntu가 배포하는 Docker 엔진 패키지. Docker 공식 저장소의 `docker-ce`와 함께 깔 수 없다
- `--no-build`: 이미지가 없을 때 빌드하지 않고 실패하게 하는 `up` 옵션
- config hash: compose가 컨테이너에 붙이는 설정 요약값. 달라지면 컨테이너를 다시 만든다

## 7. Backlog
- [x] (2026-12-21) 이미지 버전 고정: `docs/specs/image-version-pinning/`으로 옮겼다. 최신이 아니라 운영 버전 그대로 고정한다 (Dec-2)
- nginx `resolver 127.0.0.11`로 fastapi IP를 다시 조회하게 하기. 배포로 fastapi를 다시 만들 때도 같은 502 위험이 있다 (Dec-6)
- 새 인스턴스에서 복구 절차를 한 번 실행해 `instance-recovery.md`의 `TODO`를 채우기 (Dec-1)
- `docker-compose.yml`, `docker-compose.test.yml`의 `version: '3'` 삭제
- [x] (2026-12-21) 커널 재부팅: 자동 업데이트로 설치된 `6.8.0-1071-oracle`을 적용하려고 공지 뒤 `sudo reboot`했다. 부팅 뒤 redis, nginx만 올라오고 fastapi, certbot은 멈춰 있어서 `sudo docker compose up -d --no-build`와 `restart nginx`로 올렸다. `uname -r`이 `6.8.0-1071-oracle`이고 서비스 동작 확인
- [x] (2026-12-21) fastapi, certbot에 `restart: unless-stopped` 붙이기. 2026-12-21 재부팅에서 실제로 두 서비스가 올라오지 않았다. 메모리 부족, `docker.io` 자동 업그레이드, 예고 없는 재부팅 때 누가 직접 올릴 때까지 서비스가 끊긴다. `always`가 아니라 `unless-stopped`인 이유는 점검 때 직접 멈춘 상태를 재부팅 뒤에도 지키기 위해서다. PR #10으로 서버에 반영했고 `docker inspect`에서 두 컨테이너가 `unless-stopped`로 나온다
- redis `6379:6379`, fastapi `8080:5000` 포트 공개가 필요한지 검토. 컨테이너끼리는 Docker 네트워크로 통신하므로 호스트에 열 필요가 없다. Oracle 보안 목록에서 막혀 있는지 먼저 확인
- Docker 로그 크기 제한. nginx 접속 로그와 uvicorn 출력이 stdout으로 나가 Docker 로그(`json-file`)에 쌓이는데 기본값은 크기 제한이 없다. 후보는 `docker-compose.yml`에 서비스별 `logging:`(`max-size: 10m`, `max-file: 3`)을 넣는 것. 2026-12-21에 컨테이너를 새로 만들어 하루치를 잴 수 없었으므로, 다음 날 `docker inspect`의 `Created`와 `LogPath` 크기를 보고 한도를 정한다
