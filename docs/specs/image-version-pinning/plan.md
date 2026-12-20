# Image version pinning

## 1. Context
- fastapi 이미지가 `python:slim`과 버전 없는 `requirements.txt`로 빌드되어, 다시 빌드할 때마다 Python과 라이브러리 버전이 달라질 수 있었다. compose v2 전환 때 이 문제 때문에 서버 빌드를 피해야 했다(docker-compose-v2 Dec-3)
- 외부 제약
  - 서버는 2 vCPU / 1GB RAM. 서버에서 빌드하면 `pip install`이 돈다
  - 운영 이미지와 다른 버전이 설치되면 안 된다. 이번 작업으로 운영 동작이 바뀌면 안 된다
- 운영 이미지의 버전 (2026-12-21 서버에서 확인)
  - Python 3.13.7, Debian 13.0 (trixie)
  - `pip freeze` 26개 패키지. `requirements.txt`에 그대로 옮겼다

## 2. Scope
- In
  - fastapi 베이스 이미지를 `python:3.13.7-slim-trixie`로 고정 (Dec-1)
  - `requirements.txt`의 직접 의존성과 간접 의존성을 운영 `pip freeze` 버전으로 고정 (Dec-1, Dec-2)
- Out
  - 버전 업그레이드. 고정 뒤 별도 작업으로 한다 (Dec-1)
  - `requirements-test.txt` 고정. 운영 이미지에 들어가지 않는다
  - nginx(`nginx:latest`), certbot(`certbot/certbot`) 이미지 고정. 나중에 한다 (Dec-4)
  - 베이스 이미지 digest 고정 (Dec-3)

## 3. Plan
### Phase 1. 로컬에서 고정
- 진행: [x] 완료 (2026-12-21)
- 할 일
  - [x] `Dockerfile`: `FROM python:3.13.7-slim-trixie AS base`
  - [x] `requirements.txt`: 운영 `pip freeze` 26개를 `==`로 고정. 직접 의존성은 extras(`uvicorn[standard]`, `sqlalchemy[asyncio]`)를 유지했다
- 완료 기준: 로컬 prod 이미지의 `pip freeze`가 운영과 같고, 전체 테스트가 통과한다

### Phase 2. 서버 반영
- 진행: [x] 완료 (2026-12-21. PR #10 merge 뒤 `up -d --build`. `restart nginx` 없이도 서비스가 동작했다)
- 할 일 (트래픽이 적은 시간, 17:00~17:30 KST 피함)
  - 서버에 변경을 가져온다
  - `sudo docker compose up -d --build`. 고정된 버전으로 빌드하므로 서버 빌드가 안전하다
  - `sudo docker compose restart nginx`
- 완료 기준: 서버 fastapi 컨테이너의 `pip freeze`와 `python --version`이 1. Context의 값과 같고, 서비스가 200을 응답한다

## 4. Verification
- 로컬 (2026-12-21)
  - [x] prod 타깃 이미지의 `pip freeze`를 운영 값과 비교: 26개 모두 같음
  - [x] `docker compose -f docker-compose.test.yml run --rm fastapi-test`: 219 passed
- 서버
  - [x] (2026-12-21) `sudo docker compose exec fastapi python --version` → 3.13.7
  - [x] (2026-12-21) `sudo docker compose exec fastapi pip freeze`가 배포 전 운영 값과 26개 모두 같다
  - [x] (2026-12-21) 서비스 동작 확인

## 5. Prerequisites
- 서버에서 `pip freeze`, `python --version`을 실행할 수 있어야 한다 (완료)
- 서버가 Docker Hub와 PyPI에 접근할 수 있어야 한다 (`--build` 때 받는다)

## 6. Glossary
- 직접 의존성: 코드가 import하는 패키지(fastapi, redis 등)
- 간접 의존성: 직접 의존성이 설치하면서 따라오는 패키지(starlette, pydantic_core 등)

## 7. Backlog
- 버전 업그레이드: 로컬에서 버전을 올리고 전체 테스트를 통과한 뒤 배포한다
- `requirements-test.txt` 고정
- nginx, certbot 이미지를 마이너 버전까지 고정(예: `nginx:1.28`, `certbot/certbot:v4.2`). 서버에서 `nginx -v`, `certbot --version`으로 지금 버전을 확인해 그 줄에 맞춘다. 새 인스턴스 복구 연습 때 같이 해도 된다 (Dec-4)
- 로컬 이미지의 Debian은 13.1, 운영은 13.0이다. 같은 `3.13.7-slim-trixie` 태그가 OS 보안 패치로 다시 빌드됐기 때문이다. Python과 pip 패키지는 같다
