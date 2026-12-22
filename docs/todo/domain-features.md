# TODO: features를 도메인 기준으로 재구성

- 배경: 퀴즈 SQLite 전환(`docs/specs/quiz-sqlite-store`, Dec-39) 중 `features/common`이 잡동사니가 되는 원인을 찾다 나온 항목. 2026-12-22 정리.
- 우선순위: 낮음. 동작 문제는 없다. 별도 스펙(`docs/specs/<작업명>/`)으로 진행한다.
- 기준: CLAUDE.md Conventions의 Directories. 지금 코드는 아래 두 곳이 이 기준과 어긋난다.

## 원인
- features가 도메인이 아니라 API 사용자 기준으로 나뉘어 있다. `admin`은 도메인이 아니라 관리자 API 묶음이라, admin이 다른 도메인의 데이터를 만질 때마다 그 지식이 `features/common`으로 올라간다
  - `quiz_db.py`: admin(퀴즈 목록)과 game이 함께 씀
  - `repository.py`(`OutageDateRepository`)와 `RedisOutageKeys`: admin(갱신)과 stats가 함께 씀
- 공유되지 않는 것도 common에 있다. `redis_keys.py`의 `RedisStatKeys`와 `redis_scripts.py`는 stats만 쓴다

## 할 일
- [ ] features를 `quiz/`, `game/`, `stats/`, `outage/`로 나누고 `admin/`은 라우터만 둔다. admin 라우터는 각 도메인의 service를 부른다
  - `quiz/`: `quiz_db.py`(파일 이름 규칙·스키마·쿼리·`QuizConnections`), 퀴즈 파일 repo(`admin/quiz_file_repo.py`)
  - `outage/`: `OutageDateRepository`, `RedisOutageKeys`
- [ ] stats 전용인 `RedisStatKeys`와 `redis_scripts.py`를 `stats/`로 옮긴다
- [ ] 플레이 기간 규칙(`PLAYABLE_DAYS`, `is_playable`, `dates_to_close`)을 `utils`에서 `game/`으로 옮긴다. 도메인 규칙은 utils가 아니라 그 규칙을 지키는 service 곁에 둔다. `quiz_db.QuizConnections`가 `dates_to_close`를 쓰므로 옮길 위치와 의존 방향을 함께 정한다
- [ ] 옮긴 뒤 `features/common`에 남는 것이 있는지 보고, 없으면 지운다
