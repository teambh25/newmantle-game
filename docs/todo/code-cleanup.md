# TODO: 코드 정리

- 배경: 이전 코드 리뷰에서 나온 항목 중 아직 고치지 않은 것. 2026-12-23에 퀴즈 SQLite 전환으로 대상 코드가 사라진 항목을 지웠다.
- 우선순위: 낮음. 동작 문제는 없고, 해당 코드를 고칠 일이 생길 때 같이 넣는다.

## Admin
- [ ] 라우터마다 `BaseAppException`을 직접 잡아 `HTTPException`으로 바꾼다(`admin/routers.py`). 예외 클래스에 상태 코드를 두고 전역 exception handler 하나로 처리하면 라우터가 얇아진다. game 라우터도 같은 패턴이다

## Game v2
- [ ] `give_up`이 `GiveUpResp`가 아니라 `Answer`를 돌려준다. `GiveUpResp`가 `Answer`를 상속해서 동작은 한다

## Stats
- [ ] `StatDailyResp.status`가 `str`이다. `UserQuizStatus` enum을 쓰면 API 문서에 허용 값이 나온다. `QuizResultEntry.status`도 같다
- [ ] flush가 Redis 키에서 user_id를 `key.split(":")[1]`로 뽑는다. `RedisStatKeys`에 파싱 메서드를 두면 키 형식이 한 곳에 모인다
- [ ] 기록용 Lua 스크립트가 처리 여부(0/1)를 돌려주지만 호출하는 쪽에서 쓰지 않는다. 이미 끝난 날에 기록을 시도한 횟수를 로그로 남길 수 있다

## 결정 필요
- [ ] `POST /v2/stats/link`가 Redis 장애로 실패했을 때의 재시도 전략. 클라이언트 지수 백오프와 서버 내부 재시도 중 정한다. 연동 로직은 멱등이라 재시도해도 안전하다
