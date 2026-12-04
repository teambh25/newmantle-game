# 회원탈퇴

## 나중에 검토할 것

### flush 시 지워진 사용자로 인한 FK 오류

- `user_quiz_results.user_id`는 `auth.users(id)`를 참조한다 (`ON DELETE CASCADE`, 2026-12-04 DB에서 확인).
- 사용자가 탈퇴 등으로 지워져도 Redis에는 그 사용자의 최근 7일 기록(`user:{id}:quiz:{date}:stat`)이 남아 있어, flush가 그 행을 INSERT하면 FK 오류가 날 수 있다.
- 오류 처리 방식에 따라 최대 1,000행짜리 배치(청크)가 통째로 실패할 수 있다.
- 과거 `pg_stat_statements`에 `auth.users` DELETE가 3회 있어 실제로 생길 수 있는 상황이다.
- 탈퇴를 구현할 때 아래 중 하나를 같이 정한다.
  - 탈퇴 시 Redis 기록 삭제
  - flush에서 지워진 사용자 건너뛰기
