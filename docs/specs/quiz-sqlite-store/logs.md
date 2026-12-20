 # ① 10:06 이전에 어떤 요청이 있었는지 (게임 guess는 빼고, traceback 줄도 빼고)
  grep -hE "^2026-12-17 (09:[3-5][0-9]|10:0[0-6])" fastapi/logs/app*.log \
    | grep -v "/guess/" | cut -c1-200

2026-12-17 10:05:30 | DEBUG | app.features.admin.routers:upsert_quiz:31 | body_read=0.788s, pydantic_parse=4.800s
2026-12-17 10:05:35 | DEBUG | app.features.admin.repository:upsert_quiz:25 | Quiz temp keys cleared | scores_key=quiz:2026-12-18:scores:tmp ranking_key=quiz:2026-12-18:ranking:tmp
2026-12-17 10:05:41 | DEBUG | app.features.admin.repository:upsert_quiz:32 | Quiz scores stored | key=quiz:2026-12-18:scores:tmp fields=384310
2026-12-17 10:05:41 | DEBUG | app.features.admin.repository:upsert_quiz:39 | Quiz ranking stored | key=quiz:2026-12-18:ranking:tmp fields=1000
2026-12-17 10:05:41 | DEBUG | app.features.admin.repository:upsert_quiz:47 | Quiz temp hashes validated | scores_key=quiz:2026-12-18:scores:tmp ranking_key=quiz:2026-12-18:ranking:tmp
2026-12-17 10:05:43 | ERROR | app.exceptions.handlers:global_exception_handler:9 | Unhandled exception | method=PUT path=/admin/quizzes exception=TimeoutError
2026-12-17 10:05:47 | DEBUG | app.features.admin.routers:upsert_quiz:31 | body_read=0.018s, pydantic_parse=0.906s
2026-12-17 10:05:53 | DEBUG | app.features.admin.repository:upsert_quiz:25 | Quiz temp keys cleared | scores_key=quiz:2026-12-19:scores:tmp ranking_key=quiz:2026-12-19:ranking:tmp
2026-12-17 10:06:10 | DEBUG | app.features.admin.repository:upsert_quiz:32 | Quiz scores stored | key=quiz:2026-12-19:scores:tmp fields=384310
2026-12-17 10:06:11 | DEBUG | app.features.admin.repository:upsert_quiz:39 | Quiz ranking stored | key=quiz:2026-12-19:ranking:tmp fields=1000
2026-12-17 10:06:11 | DEBUG | app.features.admin.repository:upsert_quiz:47 | Quiz temp hashes validated | scores_key=quiz:2026-12-19:scores:tmp ranking_key=quiz:2026-12-19:ranking:tmp
2026-12-17 10:06:13 | ERROR | app.exceptions.handlers:global_exception_handler:9 | Unhandled exception | method=PUT path=/admin/quizzes exception=TimeoutError
2026-12-17 10:06:23 | DEBUG | app.features.admin.routers:upsert_quiz:31 | body_read=2.200s, pydantic_parse=3.406s
2026-12-17 10:06:44 | ERROR | app.exceptions.handlers:global_exception_handler:9 | Unhandled exception | method=PUT path=/admin/quizzes exception=TimeoutError
2026-12-17 10:06:51 | DEBUG | app.features.admin.routers:upsert_quiz:31 | body_read=0.073s, pydantic_parse=1.709s
2026-12-17 10:06:59 | DEBUG | app.features.admin.repository:upsert_quiz:25 | Quiz temp keys cleared | scores_key=quiz:2026-12-18:scores:tmp ranking_key=quiz:2026-12-18:ranking:tmp


  # ② 같은 구간의 분당 에러 수 (언제부터 timeout이 시작됐는지)
  grep -hE "^2026-12-17 (09:[3-5][0-9]|10:[01][0-9]).*ERROR" fastapi/logs/app*.log \
    | cut -c1-16 | uniq -c

      2 2026-12-17 10:05
      4 2026-12-17 10:06
     15 2026-12-17 10:07
      3 2026-12-17 10:08
      2 2026-12-17 10:09
      9 2026-12-17 10:06
      2 2026-12-17 10:07
      9 2026-12-17 10:08
      2 2026-12-17 10:09
      2 2026-12-17 10:10



  # ③ worker 재시작/kill (uvicorn 메시지는 docker 로그에 있음)
  sudo docker logs -t --since 2026-12-17T09:30:00Z --until 2026-12-17T10:20:00Z \
    $(sudo docker-compose ps -q fastapi) 2>&1 \
    | grep -Ei "started server|child process|died|kill|shutting|waiting for"

오래걸려서 취소함. docker에 쌓인 로그가 너무 많아서 그런건가?

  # ④ Redis fsync 지연 경고와 rewrite 기록
  sudo docker logs $(sudo docker-compose ps -q redis) 2>&1 \
    | grep "17 Dec 2026" | grep -Ei "fsync|rewrit|oom"

1:M 17 Dec 2026 10:08:50.507 * Starting automatic rewriting of AOF on 100% growth
1:M 17 Dec 2026 10:08:50.590 * Creating AOF incr file appendonly.aof.293.incr.aof on background rewrite
1:M 17 Dec 2026 10:08:50.602 * Background append only file rewriting started by pid 255
255:C 17 Dec 2026 10:10:15.806 * Successfully created the temporary AOF base file temp-rewriteaof-bg-255.aof
255:C 17 Dec 2026 10:10:15.817 * Fork CoW for AOF rewrite: current 6 MB, peak 6 MB, average 5 MB
1:M 17 Dec 2026 10:10:16.112 * Background AOF rewrite terminated with success
1:M 17 Dec 2026 10:10:16.115 * Successfully renamed the temporary AOF base file temp-rewriteaof-bg-255.aof into appendonly.aof.293.base.rdb
1:M 17 Dec 2026 10:10:16.129 * Background AOF rewrite finished successfully


  # ⑤ Redis 재시작 이후 fsync가 지연된 누적 횟수 (로그가 없어도 남아 있음)
  sudo docker-compose exec redis redis-cli INFO persistence \
    | grep -E "aof_delayed_fsync|aof_last_bgrewrite_status|aof_last_rewrite_time_sec|latest_fork_usec"

aof_last_rewrite_time_sec:86
aof_last_bgrewrite_status:ok
aof_delayed_fsync:0


  # ⑥ 커널 OOM 기록
  sudo dmesg -T | grep -iE "oom|killed process" | tail -20

없음