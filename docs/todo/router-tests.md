# TODO: 라우터 수준 테스트

- 배경: 퀴즈 SQLite 전환(`docs/specs/quiz-sqlite-store`) 코드 리뷰(2026-12-23)에서 나왔다. 지금 테스트는 서비스가 도메인 예외를 내는 것까지만 확인하고, 라우터가 그 예외를 HTTP 상태 코드로 바꾸는 부분과 lifespan이 만드는 자원은 확인하지 않는다. 프로젝트에 TestClient 테스트가 아직 없다.
- 위험: 라우터의 `except` 분기를 지우거나 예외 타입을 바꿔도(예: `RankNotFound`가 422가 아니라 500으로 나감) 테스트가 모두 통과한다. lifespan에서 `app.state.quiz_connections`를 만들지 않아도 테스트가 잡지 못한다.
- 우선순위: 낮음. 정합성 비교(2026-12-21)에서 실제 응답의 상태 코드를 확인했다.

## 할 일
- [ ] TestClient로 앱을 띄우는 테스트 fixture를 만든다. 인증과 stat service는 `app.dependency_overrides`로 stub하고, 퀴즈 디렉터리는 tmp 경로로 바꾼다
- [ ] game v2의 대표 상태 코드를 확인한다: hint 범위 밖 rank 422, 파일 없는 날짜 500, guess 없는 단어 404
- [ ] 같은 fixture로 admin 라우터의 상태 코드도 확인할지 정한다
