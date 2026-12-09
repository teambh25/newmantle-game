# TODO: 코드 정리

- 배경: 이전 코드 리뷰에서 나온 항목 중 아직 고치지 않은 것. 2026-12-09에 코드에서 남아 있는지 다시 확인했다.
- 우선순위: 낮음. 동작 문제는 없고, 해당 코드를 고칠 일이 생길 때 같이 넣는다.
- v1(`app/features/game/v1`)은 고정이라 대상에서 뺀다.

## Admin
- [ ] 라우터마다 `BaseAppException`을 직접 잡아 `HTTPException`으로 바꾼다(`admin/routers.py`). 예외 클래스에 상태 코드를 두고 전역 exception handler 하나로 처리하면 라우터가 얇아진다. game 라우터도 같은 패턴이다
- [ ] `Validator`가 `today`를 생성할 때 받는다. 지금은 요청마다 새로 만들어서 문제없지만, 싱글턴이 되면 날짜가 고정된다. `validate_quiz(quiz, today)`처럼 호출할 때 받는 게 안전하다
- [ ] `fetch_all_answers`가 `(answer_keys, answers)` tuple을 돌려주고 service가 `zip`으로 짝을 맞춘다. DTO 목록으로 돌려주면 둘 사이의 암묵적 약속이 사라진다
- [ ] `read_all_answers`에 `response_model`이 없다. API 문서와 응답 검증에서 빠진다
- [ ] 성공 응답 모양이 제각각이다. `upsert_quiz`는 `{date: answer}`, `delete_answer`는 본문 없음

## Game v2
- [ ] `give_up`이 `GiveUpResp`가 아니라 `Answer`를 돌려준다. `GiveUpResp`가 `Answer`를 상속해서 동작은 한다
- [ ] 정답일 때 정답을 가져오려고 Redis를 한 번 더 부른다. 현재 규모에서는 무시할 만하다
- [ ] 라우터가 `configs.max_rank`를 직접 참조한다(`Path(le=configs.max_rank)`). service·builder는 주입받는다

## Stats
- [ ] `StatDailyResp.status`가 `str`이다. `UserQuizStatus` enum을 쓰면 API 문서에 허용 값이 나온다. `QuizResultEntry.status`도 같다
- [ ] flush가 Redis 키에서 user_id를 `key.split(":")[1]`로 뽑는다. `RedisStatKeys`에 파싱 메서드를 두면 키 형식이 한 곳에 모인다
- [ ] 기록용 Lua 스크립트가 처리 여부(0/1)를 돌려주지만 호출하는 쪽에서 쓰지 않는다. 이미 끝난 날에 기록을 시도한 횟수를 로그로 남길 수 있다

## 결정 필요
- [ ] `POST /v2/stats/link`가 Redis 장애로 실패했을 때의 재시도 전략. 클라이언트 지수 백오프와 서버 내부 재시도 중 정한다. 연동 로직은 멱등이라 재시도해도 안전하다
