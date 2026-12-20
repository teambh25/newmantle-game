# 서버 인스턴스 복구 절차

Oracle Cloud 인스턴스가 사라졌을 때(무료 플랜이라 예고 없이 회수될 수 있다) 게임 서버를 새 인스턴스에 다시 띄우는 순서다. Redis 데이터만 잃은 경우는 맨 아래를 본다.

## 무엇을 잃고 무엇이 남나
- 남는 것 (Supabase): 로그인·닉네임, 마지막 flush까지의 사용자 통계(`user_quiz_results`), outage 날짜
- 잃는 것 (서버 안 Redis)
  - 등록해 둔 퀴즈 전부(오늘, 어제, 미리 등록한 날짜)
  - 마지막 flush 뒤에 쌓인 사용자 통계. flush는 매일 17:30 KST에 최근 7일 치를 옮기므로, 보통 마지막 17:30부터 유실 시점까지다. flush가 며칠 빠졌다면 그만큼 더 잃는다
  - 게스트 통계 전부(DB에 옮기지 않는다)
- 손실은 감수하기로 했다. 잃은 날은 outage로 처리해 streak이 끊기지 않게 한다

## 순서
서비스를 다시 열기 전에 4~6을 마친다. 그 전에 열면 사용자가 퀴즈 없음, 끊긴 streak을 본다.

1. 손실 범위 확인
   - Airflow에서 `flush_stat` DAG의 마지막 성공 실행 시각을 본다. 그 뒤부터 유실 시점까지가 잃은 기록이다
   - 서비스가 멈춘 날짜들을 적어 둔다
2. 새 인스턴스 준비
   - 저장소를 받고 `.env.example`로 `.env`를 만든다. TODO: 운영 비밀값을 가져오는 곳
   - TODO: 새 공인 IP로 DNS A 레코드를 바꾸는 곳과 방법
   - TODO: Airflow의 `game_server` 연결이 IP를 쓴다면 새 주소로 바꾼다
3. 인증서와 컨테이너
   - DNS가 반영된 뒤 `sh init_cerbot.sh`로 인증서를 받는다. `.env`의 `SERVER_URL`, `EMAIL`을 읽으며, nginx가 떠 있으면 80 포트를 쓰지 못하므로 먼저 내린다. 스크립트는 현재 구조에 맞게 고친 뒤 아직 실행해 보지 않았다
   - `sudo docker-compose up -d`
4. 퀴즈 다시 등록
   - 오늘, 어제(어제 퀴즈도 플레이할 수 있다), 이미 등록돼 있던 앞으로의 날짜를 다시 등록한다
   - TODO: Airflow 퀴즈 등록 DAG를 특정 날짜로 다시 실행하는 방법
5. outage 날짜 등록
   - 기록을 잃었거나 서비스가 멈춘 날짜를 Supabase UI에서 `outage_dates` 테이블에 넣는다
   - admin outage 캐시 갱신 API(`POST /admin/outage-dates/refresh`)를 한 번 불러 캐시를 다시 채운다. 응답 목록에 넣은 날짜가 있는지 확인한다
6. 사용자 통계 되돌려 넣기
   - DB의 최근 7일 기록을 Redis로 되돌려 넣는 스크립트를 서버에서 실행한다. Redis 우선 streak 계산이 DB에 남은 기록을 "안 푼 날"로 보지 않게 하기 위해서다. 이미 Redis에 있는 키는 바꾸지 않으므로 여러 번 실행해도 된다
   - `sudo docker-compose exec fastapi python -m scripts.restore_recent_stats`
   - 마지막 줄 `in Redis after restore: N / M`의 두 숫자가 같으면 정상이다. 다르면 다시 실행하고, 그래도 다르면 서비스를 열지 말고 원인을 본다
7. 확인
   - 오늘 퀴즈 추측·힌트·포기가 된다
   - 로그인 사용자로 통계 페이지와 결과 페이지 streak이 유실 전과 맞는지 본다(잃은 날은 outage로 건너뛴다)
   - 다음 17:30 flush가 성공했는지 Airflow에서 본다

## Redis 데이터만 잃었을 때
인스턴스는 살아 있는데 Redis 데이터만 사라진 경우다(AOF 파일 손상, `redis/data` 삭제, 호환되지 않는 Redis 이미지로 바뀜 등). Redis가 잠깐 죽었다 다시 뜬 것은 AOF로 데이터가 돌아오므로 해당하지 않는다.

- 잃는 것은 위와 같다(퀴즈 전부, 마지막 flush 뒤 사용자 통계, 게스트 통계)
- 1(손실 범위 확인)을 한 뒤 2~3은 건너뛰고, Redis가 떠 있는 것을 확인하고 4~7을 그대로 한다
