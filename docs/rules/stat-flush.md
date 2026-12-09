# 통계 flush 운영 규칙

로그인 사용자의 게임 기록은 Redis에 먼저 쌓이고, 매일 한 번 Supabase(`user_quiz_results`)로 옮겨진다(flush). flush가 빠졌을 때 무엇을 해야 하는지 정리한다.

## 평소 동작
- Airflow `flush_stat` DAG가 매일 17:30 KST에 실행된다
- 한 번 실행할 때 최근 7일 치를 날짜별로 `POST /admin/stats/flush`에 보낸다. 어제 퀴즈도 플레이할 수 있어서 지난 날짜의 기록도 바뀔 수 있기 때문이다
- 같은 날짜를 여러 번 flush해도 결과가 같다. DB에 upsert하고, 값이 같은 행은 다시 쓰지 않는다
- 게스트 기록은 flush하지 않는다. 게스트 기록은 Redis에만 있다가 사라진다

## Redis 기록의 수명
- 날짜별 기록 키(`user:{id}:quiz:{date}:stat`)는 그날 처음 추측·힌트를 한 시점부터 7일 + 1시간 뒤에 만료된다. 정답이나 포기를 하면 그 시점부터 다시 7일 + 1시간이다
- 그래서 D일 기록은 빠르면 D+7일 01시(KST)부터 사라지기 시작한다
- 만료되기 전에 한 번도 flush되지 않은 기록은 **영구히 사라진다**

## flush가 빠졌을 때
데스크톱이 꺼져 있었거나 DAG가 실패해서 flush가 빠진 경우다.

- 빠진 날짜를 **D+6일 안에** 다시 flush하면 잃는 것이 없다
- DAG를 다시 돌리면 최근 7일 치를 옮기므로, 6일 이내로 빠졌다면 DAG를 한 번 실행하는 것으로 충분하다
- 직접 호출할 때는 날짜마다 한 번씩 부른다. 순서는 상관없고, 실패한 날짜는 그대로 다시 부르면 된다

```bash
for date in 2026-03-13 2026-03-14 2026-03-15; do
  curl -X POST https://api.newmantle.com/admin/stats/flush \
    -H "Authorization: Basic $AUTH" \
    -H "Content-Type: application/json" \
    -d "{\"date\": \"$date\"}"
done
```

- 응답의 `flushed_count`가 0이면 그날 Redis에 기록이 없다는 뜻이다. 아무도 플레이하지 않았거나 이미 만료된 경우다
- 7일 넘게 빠져서 기록을 잃었다면, 잃은 날짜를 outage로 등록해 사용자의 streak과 통계가 끊기지 않게 한다. 등록 방법은 `rules/instance-recovery.md`의 outage 날짜 등록 단계와 같다

## 하지 않는 것
- flush가 빠졌다고 Redis 키의 TTL을 늘리지 않는다. 최근 기록을 읽는 코드가 "7일 안에 키가 없으면 안 푼 날"로 보기 때문에, TTL은 이 7일과 함께 바꿔야 한다
