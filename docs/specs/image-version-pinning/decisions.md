# Image version pinning — decisions

출처 범례: `user-suggested` 사람이 제안하고 선택 · `ai-suggested` AI가 제안하고 사람이 선택 · `ai-selected` AI가 제안하고 선택

### Dec-1. 운영 버전 그대로 고정하고 업그레이드는 따로 한다
영향도: significant · 출처: ai-suggested

문제 — 무엇에 맞춰 고정할 것인가?
옵션
  (A) 최신 버전으로 빌드해 테스트한 뒤 그 버전으로 고정
  (B) 운영 이미지의 `pip freeze`, Python 버전을 그대로 고정
선택 — B
근거 — B는 다시 빌드해도 운영과 같은 이미지가 나와 서버 반영으로 바뀌는 것이 없다. 같은 날 compose 전환, 재부팅, 재시작 정책 변경을 했으므로 바뀌는 것이 없는 쪽이 안전하다. A는 고정과 업그레이드가 한 번에 일어나, 문제가 생기면 원인을 가리기 어렵고 테스트가 깨지면 작업 시간을 예측할 수 없다. 사용자가 "지금 해버릴까?"라고 물었고, B로 진행하는 데 서버 값을 넘겨주어 동의했다
영향 — Phase 1, 2. 업그레이드는 Backlog
상태 — active

### Dec-2. 간접 의존성까지 `requirements.txt`에 고정한다
영향도: local · 출처: ai-selected

문제 — 직접 의존성만 고정할 것인가, 간접 의존성까지 고정할 것인가?
옵션
  (A) 직접 의존성만 `==`로 고정
  (B) `pip freeze` 전체를 `requirements.txt`에 고정
  (C) `pip-tools` 등으로 `requirements.in`과 lock 파일을 나눈다
선택 — B
근거 — A는 starlette, pydantic_core 같은 간접 의존성이 빌드마다 바뀔 수 있어 고정의 목적을 다 채우지 못한다. C가 관리에는 낫지만 도구가 하나 늘어난다. 패키지가 26개라 B로 충분하다. 직접과 간접을 주석으로 구분해 업그레이드 때 무엇을 올릴지 알 수 있게 했다
영향 — Phase 1
상태 — active

### Dec-3. 베이스 이미지는 태그로 고정하고 digest는 쓰지 않는다
영향도: local · 출처: ai-selected

문제 — `python:3.13.7-slim-trixie` 태그로 충분한가, digest(`@sha256:...`)까지 고정할 것인가?
옵션
  (A) 태그로 고정
  (B) digest로 고정
선택 — A
근거 — 태그가 Python 패치 버전과 Debian 버전까지 정하므로 Python과 라이브러리는 바뀌지 않는다. 같은 태그가 OS 보안 패치로 다시 빌드될 수는 있는데(로컬 13.1, 운영 13.0), 이는 받아들일 만하고 오히려 보안 패치를 받는다. B는 완전히 같은 이미지를 보장하지만 운영 베이스의 digest는 남아 있지 않아 운영과 맞출 수 없고, 보안 패치도 받지 못한다
영향 — Phase 1
상태 — active

### Dec-4. nginx, certbot 이미지 고정은 나중에 한다
영향도: local · 출처: ai-suggested

문제 — `nginx:latest`, `certbot/certbot`(latest)도 이번에 고정할 것인가?
옵션
  (A) 이번에 정확한 버전으로 고정
  (B) 이번에 마이너 버전까지 고정(redis `8.2-alpine`과 같은 방식)
  (C) 나중에 마이너 버전까지 고정
선택 — C
근거 — 둘 다 저장소 코드가 들어가지 않고, 쓰는 기능(nginx의 `proxy_pass`와 SSL, `certbot renew --webroot`)이 버전에 덜 민감하다. `latest`는 직접 `pull`하거나, `prune`으로 이미지가 지워지거나, 새 인스턴스로 복구할 때만 바뀌므로 급하지 않다. 고정할 때는 A보다 B 방식이 낫다. nginx는 인터넷에 노출되어 있어 같은 마이너 버전 안의 보안 패치는 받는 편이 좋다. 사용자가 "나중에 할게"로 C를 골랐다
영향 — 2. Scope Out, 7. Backlog
상태 — active
