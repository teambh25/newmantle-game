# TODO: DB 연결 풀 설정 조정

- 배경: 프론트 db-perf 작업(2026-11-30)에서 Supabase Nano 메모리 부족을 조사하다 나온 정리 항목.
- 우선순위: 급하지 않음. 다음 백엔드 배포 때 같이 넣는다.

## 1. 연결 수 줄이기 (환경변수만 변경)

- 현재
  - `uvicorn --workers 2`, 워커마다 풀 하나. 운영은 `DB_POOL_SIZE=5`, `DB_MAX_OVERFLOW=5`라 워커당 최대 10개, 합계 최대 20개(2026-12-04 사용자 확인). 유휴로 남는 연결은 최대 워커당 5개, 합계 10개(로컬 dev는 3+2).
  - Supavisor session 모드(5432)라 백엔드 연결 하나가 풀러의 DB 연결 하나를 잡는다.
  - 실제 DB 사용은 stats overview, 하루 1회 flush, admin뿐(게임 요청은 Redis만). 운영 DB에서 본 풀러 경유 연결은 2개뿐이었다.
- 이유
  - 상한이 풀러 Pool size를 넘으면 요청이 몰릴 때 한도 오류가 날 수 있다. Pool size는 Nano 기본 약 15로 추정(미확인).
  - Postgres 연결마다 메모리를 수 MB 쓰므로 Nano에서 불리하다.
- 할 일
  - [x] 운영 .env의 DB_POOL_SIZE·DB_MAX_OVERFLOW 현재값 확인 (5+5, 2026-12-04)
  - [ ] 대시보드 Database → Connection pooling에서 Pool size 확인
  - [ ] 운영 `DB_POOL_SIZE=2`, `DB_MAX_OVERFLOW=2`로 변경 (워커 2 × 4 = 최대 8). Pool size보다 작게 유지.

## 2. `pool_recycle` 늘리기 (코드 수정·배포 필요)

- 현재: `fastapi/app/cores/database.py`의 `pool_recycle=300`(5분). 드문드문 오는 stats 조회는 대부분 새 연결(TLS+인증)을 맺는다.
- 할 일
  - [ ] `pool_recycle=1800`(30분)으로 변경. `pool_pre_ping=True`가 있어 풀러가 먼저 끊어도 다시 맺는다.

## 3. 배포 후 확인

- [ ] stats overview 응답 정상
- [ ] daily flush 정상
- 참고: `pgbouncer.get_auth` 하루 약 5,300회는 Supavisor 내부 주기 동작(정확히 15초마다)으로 백엔드와 무관하다. 이 변경의 효과 지표로 쓰지 않는다.
