# Stats API

Base URL: `/v2/stats`

인증 방식은 엔드포인트별로 다릅니다. 각 섹션의 요청 예시를 참고하세요.

## 기록 보관 기간

| 대상 | 보관 기간 | 비고 |
|------|----------|------|
| 게스트 (`X-Guest-Id`) | **7일** | 이후 자동 삭제. DB에 영구 저장되지 않음 |
| 회원 (`Authorization`) | 일별 상세: **7일** / Overview: 영구 | 매일 DB에 저장되어 Overview(캘린더·요약)에 계속 반영됨 |

- 7일은 해당 날짜에 **처음 추측한 시점**부터 계산하며, 정답(`SUCCESS`) 또는 포기(`GIVEUP`) 시 다시 7일로 갱신됩니다. 이후의 오답·힌트 사용으로는 연장되지 않습니다.
- 저장되는 내용은 날짜별 요약(상태, 추측 횟수, 힌트 횟수)이며, 추측한 단어 목록은 저장하지 않습니다.
- 게스트 기록을 회원 계정으로 옮기려면 7일 이내에 [`POST /v2/stats/link`](#3-post-v2statslink---게스트-스탯-연동)를 호출해야 합니다.

---

## 1. GET `/v2/stats` - 통계 Overview (캘린더 + 요약)

회원의 `start_date`부터 오늘까지의 캘린더 항목과 요약 통계를 반환합니다. (게스트는 사용 불가)

조회 범위의 끝은 항상 **서버 기준 오늘(KST)** 입니다. 클라이언트가 끝 날짜를 정하지 않습니다.

### 요청

| 파라미터     | 타입   | 위치  | 필수 | 설명                                  |
|-------------|--------|-------|------|---------------------------------------|
| `start_date` | `date` | query | O    | 조회 시작일 (ISO 8601, 예: `2026-03-01`) |

```
GET /v2/stats?start_date=2026-03-01
Authorization: Bearer <token>
```

> **변경**: `end_date` 파라미터는 더 이상 받지 않습니다. 보내도 오류 없이 무시되므로 기존 클라이언트는 그대로 동작하며, 아무 때나 빼면 됩니다.

### 응답 `200 OK`

```json
{
  "calendar": [
    {
      "date": "2026-03-01",
      "status": "SUCCESS_WITHOUT_HINT"
    },
    {
      "date": "2026-03-02",
      "status": "SUCCESS_WITH_HINT"
    },
    {
      "date": "2026-03-03",
      "status": "FAIL"
    },
    {
      "date": "2026-03-05",
      "status": "OUTAGE"
    }
  ],
  "summary": {
    "total_success_days": 10,
    "total_played_days": 15,
    "success_rate": 66.67,
    "current_streak": 3,
    "max_streak": 7,
    "avg_guess_when_correct": 42.5,
    "avg_hints_when_correct": 1.2
  }
}
```

### 응답 스키마

**`StatOverviewResp`**

| 필드       | 타입              | 설명                                  |
|-----------|-------------------|---------------------------------------|
| `calendar` | `CalendarEntry[]` | 날짜별 항목 (날짜 오름차순 정렬)          |
| `summary`  | `StatSummary`     | 전체 기간 요약 통계                      |

**`CalendarEntry`**

| 필드     | 타입     | 설명          |
|---------|----------|---------------|
| `date`   | `date`   | 퀴즈 날짜      |
| `status` | `string` | 아래 캘린더 상태 값 중 하나 |

**`CalendarStatus` 값**

| 값                       | 설명                          |
|-------------------------|-------------------------------|
| `SUCCESS_WITHOUT_HINT`   | 힌트 없이 정답을 맞춤            |
| `SUCCESS_WITH_HINT`      | 힌트를 사용하여 정답을 맞춤       |
| `FAIL`                   | 포기했거나 실패                  |
| `OUTAGE`                 | 서버 장애일 (퀴즈 없음)          |

**`StatSummary`**

| 필드                     | 타입    | 설명                              |
|-------------------------|---------|-----------------------------------|
| `total_success_days`     | `int`   | 총 정답 일수                       |
| `total_played_days`      | `int`   | 총 플레이 일수 (정답 + 실패 + 포기). 오늘 아직 풀고 있는 날은 제외 |
| `success_rate`           | `float` | 성공률 퍼센트 (0~100, 소수점 둘째 자리 반올림) |
| `current_streak`         | `int`   | 현재 연속 정답 일수. [`GET /v2/stats/streak`](#4-get-v2statsstreak---현재-연속-정답-일수)과 같은 값 |
| `max_streak`             | `int`   | 최대 연속 정답 일수                  |
| `avg_guess_when_correct` | `float` | 정답한 날의 평균 추측 횟수 (소수점 둘째 자리 반올림) |
| `avg_hints_when_correct` | `float` | 정답한 날의 평균 힌트 사용 횟수 (소수점 둘째 자리 반올림) |

> **참고**: 플레이 기록이 없고 장애일도 아닌 날짜는 캘린더 배열에서 **생략**됩니다.

### summary 계산 규칙

`summary`는 `start_date`와 상관없이 **전체 기간** 기록으로 계산합니다.

- 서버 장애일(`OUTAGE`)은 기록과 상관없이 **모든 값에서 제외**합니다. 장애일에 정답을 맞혔어도 정답 일수·평균·연속 기록에 들어가지 않습니다
- 오늘 아직 풀고 있는 날(오답·힌트만 사용)은 캘린더에 `FAIL`로 보이지만 `total_played_days`와 `success_rate`에는 **포함하지 않습니다**. 정답이나 포기로 끝나면 그때부터 포함됩니다
- 지난 날짜에 끝내지 않은 기록(오답·힌트만 사용)은 실패로 셉니다
- `success_rate` = `total_success_days / total_played_days × 100`. 플레이 일수가 0이면 `0.0`입니다
- `avg_guess_when_correct`, `avg_hints_when_correct`는 정답한 날만으로 계산합니다(실패·포기한 날의 횟수는 포함하지 않음). 정답 일수가 0이면 `0.0`입니다

예: 3/10 정답, 3/11 장애일에 정답, 3/12 포기, 3/13(오늘) 오답만 한 상태라면 `total_success_days=1`, `total_played_days=2`, `success_rate=50.0`입니다. 3/13에 정답을 맞히면 `2`, `3`, `66.67`이 됩니다.

> **변경**: 이전에는 장애일의 정답도 `total_success_days`와 두 평균에 포함했습니다. 이제 장애일은 제외하므로, 장애일에 정답을 맞힌 사용자는 이 값들이 이전보다 작거나 달라질 수 있습니다.

### 에러

| 상태 코드 | 발생 조건                                    | 응답 예시                                |
|----------|---------------------------------------------|------------------------------------------|
| `400`    | `start_date`가 서버 기준 오늘보다 이후일 때       | `{"detail": "InvalidDateRange: start_date must not be after today"}` |
| `401`    | `Authorization` 헤더가 없거나 토큰이 유효하지 않을 때 | `{"detail": "Authentication failed"}`    |
| `422`    | `start_date`가 누락되었거나 형식이 잘못되었을 때    | FastAPI 기본 validation error 형식 |

---

## 2. GET `/v2/stats/{user_type}/{subject_id}/{date}` - 일별 상세 통계

특정 유저(회원 또는 게스트)의 특정 날짜 상세 통계를 반환합니다. 인증 불필요 (공개 조회).

> **참고**: 회원·게스트 모두 **최근 7일 이내** 기록만 조회할 수 있습니다. 보관 기간이 지난 날짜는 `404`를 반환합니다.

### 요청

| 파라미터       | 타입     | 위치 | 필수 | 설명                                     |
|---------------|----------|------|------|------------------------------------------|
| `user_type`    | `string` | path | O    | `user` 또는 `guest`                       |
| `subject_id`   | `uuid`   | path | O    | 조회할 유저/게스트 ID (UUID 형식)            |
| `date`         | `date`   | path | O    | 퀴즈 날짜 (ISO 8601, 예: `2026-03-16`)     |

```
GET /v2/stats/user/550e8400-e29b-41d4-a716-446655440000/2026-03-16
GET /v2/stats/guest/a1b2c3d4-e5f6-7890-abcd-ef1234567890/2026-03-16
```

### 응답 `200 OK`

```json
{
  "date": "2026-03-16",
  "status": "SUCCESS",
  "guess_count": 35,
  "hint_count": 2
}
```

### 응답 스키마

**`StatDailyResp`**

| 필드          | 타입     | 설명                                        |
|--------------|----------|---------------------------------------------|
| `date`        | `date`   | 퀴즈 날짜                                    |
| `status`      | `string` | `"SUCCESS"`, `"FAIL"`, `"GIVEUP"` 중 하나 |
| `guess_count` | `int`    | 총 추측 횟수                                  |
| `hint_count`  | `int`    | 총 힌트 사용 횟수                              |

### 에러

| 상태 코드 | 발생 조건                                    | 응답 예시                                          |
|----------|---------------------------------------------|----------------------------------------------------|
| `404`    | 해당 날짜에 대한 통계 기록이 없거나 보관 기간(7일)이 지났을 때 | `{"detail": "No stat found for 2026-03-16"}`       |
| `422`    | `user_type`이 `user`/`guest`가 아니거나, `subject_id`가 UUID 형식이 아니거나, `date` 형식이 잘못되었을 때 | FastAPI 기본 validation error 형식                  |

---

## 3. POST `/v2/stats/link` - 게스트 스탯 연동

게스트 스탯을 회원 계정에 연동합니다. 로그인 후 1회 호출합니다. JWT 필수.

> **참고**: 최근 7일 이내의 게스트 기록만 연동됩니다. 같은 날짜에 회원 기록이 이미 있으면 회원 기록을 유지하고 해당 날짜의 게스트 기록은 삭제됩니다.

### 요청

| 파라미터     | 타입   | 위치 | 필수 | 설명                        |
|-------------|--------|------|------|-----------------------------|
| `guest_id`   | `uuid` | body | O    | 연동할 게스트 ID (UUID 형식)   |

```
POST /v2/stats/link
Authorization: Bearer <token>
Content-Type: application/json

{
  "guest_id": "a1b2c3d4-e5f6-7890-abcd-ef1234567890"
}
```

### 응답 `204 No Content`

본문 없음.

### 에러

| 상태 코드 | 발생 조건                                    | 응답 예시                                |
|----------|---------------------------------------------|------------------------------------------|
| `401`    | `Authorization` 헤더가 없거나 토큰이 유효하지 않을 때 | `{"detail": "Authentication failed"}`    |
| `422`    | `guest_id`가 누락되었거나 UUID 형식이 아닐 때       | FastAPI 기본 validation error 형식        |

---

## 4. GET `/v2/stats/streak` - 현재 연속 정답 일수

현재 연속 정답 일수(streak) 하나만 반환합니다. 결과 페이지처럼 streak만 필요한 곳에서 씁니다. `Authorization`과 `X-Guest-Id` 중 하나를 보냅니다.

- **게스트**: 남아 있는 최근 7일(오늘 포함) 기록 안에서만 세므로 최대 `7`입니다. 그보다 오래 이어졌어도 `7`입니다
- **회원**: 전체 기간을 셉니다

회원의 값은 [`GET /v2/stats`](#1-get-v2stats---통계-overview-캘린더--요약)의 `summary.current_streak`과 항상 같습니다. 대부분의 요청을 DB 없이 처리하므로 Overview보다 가볍습니다.

### 요청

파라미터 없음. 기준일은 **서버 기준 오늘(KST)** 입니다.

```
GET /v2/stats/streak
Authorization: Bearer <token>
```

```
GET /v2/stats/streak
X-Guest-Id: <uuid>
```

### 응답 `200 OK`

```json
{
  "current_streak": 3
}
```

### 응답 스키마

**`StatStreakResp`**

| 필드             | 타입  | 설명              |
|-----------------|-------|-------------------|
| `current_streak` | `int` | 현재 연속 정답 일수 |

### 계산 규칙

- 오늘 정답이면 오늘부터 거꾸로 셉니다
- 오늘 아직 풀고 있거나(오답·힌트만 사용) 시작하지 않았으면 **어제부터** 셉니다. 이것만으로 0이 되지 않습니다
- 오늘 포기했으면 **0**입니다
- 서버 장애일(`OUTAGE`)은 기록과 상관없이 건너뜁니다. 끊지도 않고 세지도 않습니다
- 그 밖에 정답이 아닌 날(실패·포기·기록 없음)을 만나면 멈춥니다

예: 3/11·3/12·3/13 정답인 사용자가 3/14에 조회하면, 3/14 기록이 없거나 오답만 했으면 `3`, 정답이면 `4`, 포기했으면 `0`입니다.

### 에러

| 상태 코드 | 발생 조건                                    | 응답 예시                                |
|----------|---------------------------------------------|------------------------------------------|
| `401`    | `Authorization`과 `X-Guest-Id`가 둘 다 없거나 둘 다 있을 때, 토큰이나 게스트 ID가 유효하지 않을 때 | `{"detail": "Authentication failed"}`    |
| `500`    | 서버 내부 저장소(Redis·DB) 오류              | `{"detail": "Server error"}`             |

> **참고**: `500`일 때는 streak을 숨기면 됩니다. 일부 기록만으로 센 값을 내려주지 않으므로, 응답이 `200`이면 값은 항상 정확합니다.

---

## 5. GET `/v2/stats/daily/{date}` - 결과창 통계

본인이 끝낸 게임을 그날 끝낸 사람 전체(회원·게스트)와 비교한 값입니다. `Authorization`과 `X-Guest-Id` 중 하나를 보냅니다.

`date`는 퀴즈 날짜입니다. 자정을 넘겨 끝낸 기록도 그 퀴즈 날짜에 들어갑니다. 다른 사람이 끝낼 때마다 값이 바뀝니다(`solve_order`는 고정).

### 요청

```
GET /v2/stats/daily/2026-03-16
Authorization: Bearer <token>
```

### 응답 `200 OK`

```json
{
  "solve_order": 57,
  "top_percent": 38,
  "success_rate": 64,
  "distribution": {
    "bars": [
      { "from": 1, "to": 10, "percent": 6 },
      { "from": 11, "to": 25, "percent": 16 },
      { "from": 26, "to": 50, "percent": 25 },
      { "from": 51, "to": 100, "percent": 27 },
      { "from": 101, "to": 150, "percent": 13 },
      { "from": 151, "to": 200, "percent": 7 },
      { "from": 201, "to": 300, "percent": 5 },
      { "from": 301, "to": null, "percent": 1 }
    ],
    "my_bar_index": 2
  }
}
```

### 응답 스키마

**`DailyResultResp`**

| 필드 | 타입 | 설명 | `null`인 경우 |
|------|------|------|--------------|
| `solve_order` | `int \| null` | 그날 몇 번째로 맞혔는지. 맞힌 순간에 정해지고 바뀌지 않음 | 100번째 이후, 포기, 집계를 시작하기 전에 맞힌 기록 |
| `top_percent` | `int \| null` | 시도 횟수가 적은 순서로 상위 몇 %인지. 같은 횟수는 같은 등수, 정수로 올림(최소 1) | 맞힌 사람이 100명 미만, 포기 |
| `success_rate` | `int \| null` | 정답 ÷ (정답 + 포기), 정수 % | 끝낸 사람이 100명 미만 |
| `distribution` | `GuessDistribution \| null` | 맞힌 사람들의 시도 횟수 분포 | 포기 |

**`GuessDistribution`**

| 필드 | 타입 | 설명 |
|------|------|------|
| `bars` | `DistributionBar[]` | 항상 위 예시와 같은 8개 구간. 빈 구간도 `percent: 0`으로 포함 |
| `my_bar_index` | `int` | 본인이 속한 막대의 위치(0부터) |

**`DistributionBar`**

| 필드 | 타입 | 설명 |
|------|------|------|
| `from`, `to` | `int`, `int \| null` | 시도 횟수 구간(양 끝 포함). 마지막 구간은 `to`가 `null` |
| `percent` | `int` | 맞힌 사람 중 이 구간의 비율. 한 명이라도 있으면 최소 1. 반올림 때문에 합이 100이 아닐 수 있음 |

> **참고**: 응답에는 인원수가 없습니다. 시도 횟수는 서버 기록 기준입니다.

### 에러

| 상태 코드 | 발생 조건 | 응답 예시 |
|----------|----------|----------|
| `401` | `Authorization`과 `X-Guest-Id`가 둘 다 없거나 둘 다 있을 때, 토큰이나 게스트 ID가 유효하지 않을 때 | `{"detail": "Authentication failed"}` |
| `404` | 그날 기록이 없거나 아직 끝내지 않았을 때, 집계 보관 기간(퀴즈를 풀 수 있는 이틀)이 지났을 때 | `{"detail": "StatNotFound: No finished game for 2026-03-16"}` |
| `422` | `date` 형식이 잘못되었을 때 | FastAPI 기본 validation error 형식 |
| `500` | 서버 내부 저장소(Redis) 오류 | `{"detail": "Server error"}` |

> **참고**: 로그인 직후에는 [`POST /v2/stats/link`](#3-post-v2statslink---게스트-스탯-연동)가 끝난 뒤에 호출합니다. 그 전에는 회원 기록이 없어 `404`가 될 수 있습니다. 같은 날 회원으로 풀던 중 게스트로 맞히고 로그인하면, 회원 기록(풀고 있는 상태)이 유지되므로 연동 뒤에도 `404`입니다.
