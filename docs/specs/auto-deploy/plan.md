# Auto deploy

## 1. Context
- 지금은 main에 머지한 뒤 서버에 SSH로 들어가 `git pull`과 `docker compose` 명령을 직접 실행한다. 대부분의 배포는 fastapi 코드만 바뀌어 매번 같은 명령을 반복한다
- 서버 구성: Oracle Cloud 무료 인스턴스 1대(2 vCPU / 1GB RAM)에 redis, nginx, fastapi, certbot이 함께 있다. 저장소 위치는 `/home/ubuntu/newmantle-game`, 배포 브랜치는 `main`
- 외부 제약
  - fastapi 코드는 이미지에 넣지 않고 `./fastapi:/src`로 서버 폴더를 연결한다. 코드만 바뀌면 `git pull`과 `docker compose restart fastapi`로 반영된다. `restart`는 컨테이너를 새로 만들지 않아 IP가 그대로라서 nginx 재시작이 필요 없다
  - `requirements*.txt`, `Dockerfile`이 바뀌면 이미지를 다시 빌드해야 하고(`up -d --build`), 컨테이너를 새로 만들므로 `restart nginx`도 필요하다
  - nginx 설정(`nginx/*.conf`)은 서버 폴더를 그대로 연결하고, nginx가 12시간마다 `nginx -s reload`를 한다. 그래서 pull만 해도 최대 12시간 안에 반영된다. redis 설정과 compose 파일은 다음에 컨테이너가 재시작될 때 반영된다
  - Airflow 작업 시간(퀴즈 등록 수·금·일 17:00 KST, 통계 flush 매일 17:30 KST)에는 배포하지 않는다
  - 서버의 `ubuntu` 사용자는 docker 그룹에 없어 `sudo docker`로 실행한다
  - 인스턴스가 하나라 무중단 배포는 안 된다. `restart fastapi` 동안 몇 초간 502가 날 수 있다. 직접 배포할 때와 같은 수준이다
- Oracle 보안 목록에서 SSH(TCP 22)가 `0.0.0.0/0`에 열려 있다 (2026-12-21 확인). GitHub Actions 실행 서버에서 접속할 수 있다
- 저장소에는 아직 `.github/workflows`가 없다. 테스트는 `docker-compose.test.yml`로 돌리고 `.env`를 마운트한다

## 2. Scope
- In
  - GitHub Actions에서 테스트를 돌린 뒤 SSH로 서버에 배포하는 워크플로 (Dec-1)
  - 자동 배포는 `fastapi/` 코드 변경만 대상으로 한다. `fastapi/requirements*.txt`, `fastapi/Dockerfile`은 제외한다 (Dec-2, Dec-3)
  - 서버 커밋과 새 커밋 사이에 대상 밖 파일이 바뀌었으면 pull하기 전에 멈추고 직접 배포를 안내한다 (Dec-4)
  - Airflow 시간대에는 배포하지 않고 멈춘다 (Dec-5)
  - 배포 뒤 공개 주소로 응답을 확인한다 (Dec-7)
- Out
  - 인프라 변경 자동 배포: compose, nginx, redis 설정, 이미지 빌드. 직접 배포한다 (Dec-4)
  - `.env` 변경, 퀴즈 데이터(`sqlite/data`), 서버 디렉터리 준비
  - 무중단 배포, 롤백 자동화
  - health 전용 엔드포인트 추가 (Dec-7)
  - 서버에 GitHub runner 설치, cron pull 방식 (Dec-1)

## 3. Plan
### Phase 1. 사전 준비 (서버, GitHub 설정)
- 진행: [x] 완료 (2026-12-21)
- 할 일
  - [x] (2026-12-21) 배포 전용 SSH 키를 새로 만들고, 공개키를 서버 `~/.ssh/authorized_keys`에 추가 (Dec-6)
  - [x] (2026-12-21) GitHub 저장소 Secrets 등록: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`
    - `DEPLOY_HOST`는 도메인이 아니라 IP를 쓴다. 새 인스턴스로 옮기면 host key가 바뀌어 `DEPLOY_KNOWN_HOSTS`를 어차피 다시 등록해야 하므로 도메인의 이점이 없고, 나중에 도메인 앞에 프록시를 붙여도 SSH가 영향을 받지 않는다. 2026-12-21 `api.newmantle.kr`이 서버 IP를 바로 가리키는 것을 확인했다
    - `DEPLOY_KNOWN_HOSTS`는 `ssh-keyscan -t ed25519 <서버IP>` 출력이다. 서버의 `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` 지문과 비교해 확인한다
  - [x] (2026-12-21) 서버에서 비밀번호 없이 `sudo docker`가 되는지 확인. 로컬에서 배포 키로 접속해 `sudo docker`로 서버 컨테이너 목록이 보이는 것을 확인했다
  - [x] (2026-12-21) GitHub 알림 설정 확인: Settings → Notifications → Actions에서 실패한 워크플로 알림(이메일, 모바일)이 켜져 있는지. 따로 알림을 만들지 않고 GitHub 기본 알림을 쓴다
- 완료 기준: 로컬에서 배포 전용 키로 `ssh -i <키> ubuntu@<서버> sudo docker compose ps`가 비밀번호 없이 실행된다

### Phase 2. 테스트 워크플로
- 진행: [x] 완료 (2026-12-21)
- 할 일
  - [x] (2026-12-21) `.github/workflows/test.yml` 작성. PR(`fastapi/**`, `docker-compose.test.yml`, 워크플로 파일이 바뀐 경우), 배포 워크플로의 호출(`workflow_call`), 수동 실행에서 돈다 (Dec-9). GitHub 실행 서버에서 `docker-compose.test.yml`로 `redis-test`, `postgres-test` 컨테이너를 띄운다. `.env`는 테스트용 값으로 만들어 쓴다 (Dec-8)
  - [x] (2026-12-21) 테스트 전에 postgres와 redis가 접속을 받을 때까지 기다린다. `docker-compose.test.yml`에 healthcheck를 넣고 `depends_on`을 `service_healthy` 조건으로 바꿨다 (Dec-10)
  - [x] (2026-12-21) 로컬에서 워크플로와 같은 테스트용 `.env`로 새 컨테이너를 띄워 219개 통과를 확인했다
  - [x] (2026-12-21) PR #11에서 워크플로가 돌아 219개 통과를 확인했다
- 완료 기준: PR에서 워크플로가 돌고 로컬과 같은 수(219개)의 테스트가 통과한다

### Phase 3. 배포 워크플로
- 진행: [~] 진행 중 (2026-12-21)
- 할 일
  - [x] (2026-12-21) `.github/workflows/deploy.yml` 작성. main push 중 `fastapi/**`가 바뀐 경우 실행. `fastapi/requirements*.txt`, `fastapi/Dockerfile`만 바뀐 push는 실행하지 않는다. 수동 실행(`workflow_dispatch`)도 허용하되 main에서만 배포한다 (Dec-3)
  - [x] (2026-12-21) 서버 HEAD가 이미 새 커밋이거나 그보다 앞서 있으면 재시작하지 않고 성공으로 끝낸다. 직접 배포한 뒤 다시 실행하거나, 늦게 실행된 이전 커밋의 배포가 새 배포를 되돌리지 않게 한다
  - [x] (2026-12-21) 테스트 통과 뒤에만 배포. 테스트 워크플로를 `workflow_call`로 불러 `needs`로 잇는다 (Dec-9)
  - [x] (2026-12-21) Airflow 시간대 확인 (Dec-5)
  - [x] (2026-12-21) 서버에서 `git fetch` 뒤 서버 HEAD와 새 커밋 사이의 변경 파일 확인. 대상 밖 파일이 있으면 pull 전에 실패 (Dec-4, Dec-11). `docker-compose.test.yml`, `.env.example`, `postgres/create_tables.sql`은 통과시킨다. 서버 checkout이 main이 아니거나 추적 파일에 로컬 변경이 있어도 실패한다
  - [x] (2026-12-21) `git merge --ff-only`, `sudo -n docker compose restart fastapi`. `fastapi/` 변경이 없으면 재시작하지 않는다. 서버에서 도는 명령은 `.github/scripts/deploy-fastapi.sh`에 두고 SSH 표준 입력으로 보낸다 (Dec-12)
  - [x] (2026-12-21) 공개 주소 응답 확인 (Dec-7). 3초 간격으로 10번까지 시도
  - [x] (2026-12-21) 배포가 겹치지 않게 한 번에 하나만 실행 (`concurrency: deploy`, 실행 중인 배포는 취소하지 않는다)
  - [x] (2026-12-21) 서버 스크립트를 로컬의 가짜 저장소로 검증: 이미 배포됨, 코드만, 문서만, 코드와 compose(멈춤), 코드와 requirements(멈춤), 코드와 테스트 compose와 `.github`, 이전 커밋 재실행, 서버 로컬 변경(멈춤), origin/main에 없는 커밋(멈춤), sudo 실패. Airflow 시간 경계(16:49 통과, 16:50 차단, 17:40 차단, 17:41 통과)
  - [x] (2026-12-21) PR #12 머지 후 17:41 KST 이후 수동 실행으로 서버 확인. 서버를 `93c100b`에서 `e82d22a`로 fast-forward했고, `fastapi/` 변경이 없어 재시작을 건너뛰었으며, 공개 주소가 첫 시도에 200을 응답했다. 배포 키 SSH, known_hosts 확인, 대상 밖 파일 판단(`docs/`, `.github/`, `docker-compose.test.yml`만 있어 통과)이 운영 서버에서 동작한다
  - [ ] 실제 코드 변경 머지 때 자동 배포와 재시작 확인 (4. Verification)
- 완료 기준: 아래 4. Verification의 서버 확인 항목이 모두 통과한다

## 4. Verification
- [ ] 코드만 바뀐 커밋: 자동 배포되고 서버 HEAD가 새 커밋이며 응답 확인이 통과한다
- [x] (2026-12-23) 대상 밖 파일(예: `docker-compose.yml`)이 섞인 커밋: pull 전에 실패하고 서버 HEAD가 그대로다. PR #13 머지(`8d93d67`)의 자동 배포가 `nginx/newmantle.conf`를 알리고 pull 전에 실패했고, 서버는 `e82d22a`에 머물러 직접 배포했다
- [ ] 문서만 바뀐 커밋: 배포 워크플로가 실행되지 않는다
- [ ] `requirements.txt`만 바뀐 커밋: 배포 워크플로가 실행되지 않는다. 직접 배포하지 않고 다음 코드 커밋을 머지하면 pull 전에 멈춘다
- [ ] 이미 배포된 커밋으로 수동 실행: 재시작 없이 성공으로 끝난다
- [ ] 테스트가 실패하는 커밋: 배포 단계까지 가지 않는다
- [x] (2026-12-21) Airflow 시간대에 실행: 배포하지 않고 실패한다. 17:29 KST 수동 실행에서 테스트 통과 뒤 `Avoid the Airflow window` 단계가 실패해 서버에 접속하지 않았다

## 5. Prerequisites
- 서버 저장소가 `main`에 있고 작업 트리에 변경이 없다
- 서버 SSH가 키 로그인만 허용한다(`PasswordAuthentication no`)
- GitHub 저장소 Secrets를 등록할 권한

## 6. Glossary
- 대상 밖 파일: 자동 배포 범위(Dec-2, Dec-3, Dec-4)에 들지 않는 파일. 하나라도 바뀌었으면 자동 배포를 멈춘다
- 서버 HEAD: 서버 저장소가 지금 가리키는 커밋. 마지막으로 배포된 커밋이다

## 7. Backlog
- `requirements*.txt`, `Dockerfile` 변경도 자동 배포(`up -d --build`, `restart nginx`)로 넘기기 (Dec-3)
- nginx `resolver 127.0.0.11` 적용 뒤 이미지 빌드 배포에서 `restart nginx` 빼기 (docker-compose-v2 Dec-6)
- health 전용 엔드포인트 (Dec-7)
