# Redis 설정 규칙

Redis에 무엇이 들어 있고, 서버와 클라이언트가 어떻게 설정되어 있는지 정리한다. 설정 파일은 `redis/conf/redis.conf`다.

## 무엇이 들어 있나
| 키 | 내용 | 수명 |
|---|---|---|
| `user:{id}:quiz:{date}:stat` | 로그인 사용자의 날짜별 기록 | 첫 추측·힌트 시점부터 7일 + 1시간. 정답·포기 시점에 다시 7일 + 1시간 |
| `guest:{id}:quiz:{date}:stat` | 게스트의 날짜별 기록 | 로그인 사용자 기록과 같다 |
| `daily-counts:{date}` | 그 퀴즈를 끝낸 사람 수(회원·게스트 합계) hash. 시도 횟수별 정답 인원(`87` → 2명), `solved`(전체 정답자, 맞힌 순번을 매기는 값), `giveup`(포기). 사용자 ID는 없다 | 그날 첫 사람이 끝낸 시점부터 2일 + 1시간. 다시 늘리지 않는다 |
| `outage:dates` | Supabase `outage_dates`의 캐시(JSON 문자열 하나) | 6시간 |
| `quiz:{date}:scores`, `:ranking`, `:answers` | 옛 퀴즈 데이터. 2단계 배포부터 쓰지도 읽지도 않는다(퀴즈는 SQLite 파일, `quiz-sqlite.md`) | 퀴즈 날짜 + 2일. 남은 key는 TTL로 사라진다 |
| `quiz:index` | 옛 answers 키 목록(set). 2단계 배포부터 쓰지 않는다 | TTL 없음. 퀴즈 key가 사라진 뒤 수동으로 `DEL`한다 |

- 로그인 사용자 기록은 Supabase로 flush되기 전까지 **Redis에만 있다**. flush 규칙은 `rules/stat-flush.md`에 있다
- 게스트 기록은 flush하지 않는다
- 퀴즈 키는 SQLite 전환 2단계 배포 뒤에 없어진다. 그 뒤로는 기록과 outage 캐시만 남는다(`rules/quiz-sqlite.md`)

## 서버 설정 (`redis.conf`)

```conf
save ""
maxmemory 256mb

appendonly yes
appendfsync everysec

auto-aof-rewrite-percentage 100
auto-aof-rewrite-min-size 32mb
aof-use-rdb-preamble yes

lazyfree-lazy-expire yes
lazyfree-lazy-server-del yes
```

### 영속성
- `appendonly yes`, `appendfsync everysec`: 쓰기를 AOF에 남기고 1초마다 디스크에 fsync한다
  - flush 전의 기록을 Redis 재시작에서 지키기 위해서다. 끄면 Redis만 재시작해도 마지막 flush 뒤의 기록을 잃는다
  - Redis 프로세스가 죽으면 최대 1초 치를 잃을 수 있다. 인스턴스 자체가 사라지면 AOF도 함께 사라진다(`rules/instance-recovery.md`)
- `save ""`: RDB 스냅샷은 쓰지 않는다. AOF 하나로 복구한다
- `aof-use-rdb-preamble yes`: AOF를 rewrite할 때 앞부분을 RDB 형식으로 써서 파일과 재시작 시간을 줄인다
- `auto-aof-rewrite-percentage 100`, `auto-aof-rewrite-min-size 32mb`: AOF가 직전 rewrite 크기의 두 배가 되고 32MB 이상이면 백그라운드에서 rewrite한다
  - rewrite는 fork로 하므로 그동안 메모리와 디스크 IO를 더 쓴다. 퀴즈 데이터가 빠지면 AOF가 작아져 rewrite도 거의 일어나지 않는다

### 메모리
- `maxmemory 256mb`: 상한이다. 미리 잡아두는 메모리가 아니다
- `maxmemory-policy`는 설정하지 않아 기본값 `noeviction`이다. 상한에 닿으면 키를 지우지 않고 쓰기 명령이 에러를 낸다
  - 기록이 조용히 지워지는 것보다 쓰기 실패가 드러나는 편이 낫다
- `lazyfree-lazy-expire`, `lazyfree-lazy-server-del`: 만료와 서버 내부 삭제(rename으로 덮어쓰기 등)를 백그라운드 스레드에서 처리한다. 큰 키를 지울 때 Redis가 멈추지 않게 한다

### 컨테이너 (`docker-compose.yml`)
- 이미지 `redis:8.2-alpine`, `restart: always`. 테스트(`docker-compose.test.yml`)도 같은 태그를 쓴다
- 데이터는 bind mount `./redis/data:/data`에 남는다. 컨테이너를 지워도 AOF는 호스트에 있다
- 설정 파일은 읽기 전용으로 마운트한다
- `6379:6379`로 호스트에 포트를 연다. 호스트에서 `redis-cli`로 바로 붙기 위해서다. 외부 접근은 클라우드 방화벽에서 막고 있고, `requirepass`는 없다
  - Docker가 연 포트는 iptables에 직접 규칙을 넣어서 호스트의 `ufw`를 거치지 않는다. 외부 차단은 클라우드 쪽 방화벽(Oracle security list)에 의존한다

## 클라이언트 설정 (`app/cores/redis.py`)
- worker마다 커넥션 풀 하나를 둔다. 크기는 `REDIS_MAX_CONN`(기본 예시 5)이다
- `socket_connect_timeout=2`, `socket_timeout=2`: 2초 안에 연결하거나 응답을 받지 못하면 `TimeoutError`를 낸다
  - 2026-12-17 퀴즈 등록 중에 난 `Timeout reading from redis:6379`가 이 값에 걸린 것이다
- `decode_responses=True`: 값을 문자열로 받는다

## 버전 정책
- 마이너 버전까지 고정한다(`8.2-alpine`). 패치 버전은 pull할 때 8.2의 최신을 받는다
  - 메이저·마이너가 바뀌지 않아 AOF 호환 걱정 없이 보안 패치를 따라갈 수 있다
  - 태그를 고정하지 않으면(`redis:alpine`) 인스턴스를 새로 만들 때 그 시점의 최신 메이저가 깔린다
- `docker compose up -d`는 로컬에 이미지가 있으면 다시 받지 않는다. 패치를 반영하려면 직접 pull한다. 트래픽이 적은 시간에 하고, 재시작하는 몇 초 동안 요청이 실패할 수 있다

```bash
sudo docker compose pull redis
sudo docker compose up -d redis
sudo docker compose exec redis redis-server --version
```

- 마이너 이상을 올릴 때는 태그를 바꾸고, 릴리스 노트에서 AOF·설정 호환성을 확인한 뒤 테스트를 돌린다
- 2026-12-18 기준 운영은 8.2.1이었다. 8.2.2 이후 패치에서 Lua, `XACKDEL`, `RESTORE`, TLS 관련 보안 수정이 있어 패치 버전을 올린다. Redis를 외부에 열지 않고 앱이 고정된 명령과 Lua 스크립트만 보내서 당장의 위험은 낮다

## 바꿀 때 주의할 것
- 영속성 설정(`appendonly`, `appendfsync`)을 끄거나 약하게 바꾸지 않는다. flush 전 기록의 유일한 사본이다
- `maxmemory-policy`를 eviction 계열로 바꾸지 않는다. flush 전 기록이 지워질 수 있다
- `maxmemory`를 낮추려면 2단계 배포 뒤 `INFO memory`의 `used_memory`를 재 본 뒤에 정한다
