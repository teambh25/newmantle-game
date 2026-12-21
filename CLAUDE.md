# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Korean word guessing game API (similar to Semantle).

- **Quiz SQLite files** hold the quiz data: one read-only `YYYY-MM-DD.db` per date, built and uploaded over SFTP by Airflow. The server only reads them. See `docs/rules/quiz-sqlite.md`.
- **Redis** holds play records and caches. Data auto-expires via TTL, so preserve the established key patterns and TTL behavior when changing persistence.
- **PostgreSQL (Supabase)** persists user stats and also handles auth. It is external and not part of Docker Compose (the `postgres-test` container is for tests only).

## Operating Context

- **Server**: Oracle Cloud free tier, 2 vCPU / 1 GB RAM. Keep memory use and per-request work low.
- **Instance may be terminated without warning** (free tier risk). That is why durable data (user stats, auth) lives in Supabase rather than on the server.
- **Traffic**: ~2,000 DAU on weekdays, ~1,000 DAU on weekends.
- **Scheduled jobs run in a local Airflow** on a personal desktop, not in this app:
  - Stats flush (Redis -> Supabase): daily at 17:30 KST, through the admin API
  - Quiz upload: Wed/Fri/Sun at 17:00 KST, SFTP into the quiz directory, then a check with `GET /admin/quizzes`
- **Scheduled runs can be missed** when the desktop is off. Jobs must be safe to re-run later for a past date.

## Commands

Tests need the Redis/Postgres test containers, so run them through Docker Compose rather than plain `pytest`.

```bash
# Run tests
docker compose -f docker-compose.test.yml run --rm fastapi-test

# Run a single test
docker compose -f docker-compose.test.yml run --rm fastapi-test tests/unit/game/test_game_service_v2.py -v

# Lint & format
cd fastapi && ruff check --fix && ruff format
```

## Conventions

- **Errors**: Services raise domain exceptions from the `BaseAppException` hierarchy (`app/exceptions`), not `HTTPException`. Routers catch them and translate them into `HTTPException` with the appropriate status code. Add a new exception type only when a caller needs to handle it differently.
- **Directories** (`fastapi/app`): decide where code goes by what it knows, not by who shares it.
  - `cores/`: infrastructure that knows nothing about quizzes or games: config, logging, auth, and how to create or open storage clients (Redis pool, DB engine, read-only SQLite). Test: would it work unchanged in an unrelated project? `cores/` never imports `features/`.
  - `features/<name>/`: one feature's routers, services and repositories, plus its storage mapping (Redis key patterns, file names, schema, queries). Storage mapping is not a domain rule: it changes when the storage changes, not when the game changes. Only repositories use it.
  - `features/common/`: storage mapping and repositories used by more than one feature. Code used by a single feature stays in that feature, even if it touches Redis.
  - `utils/`: pure helpers with no I/O and no game rules (parsing, formatting, today's date).
  - `lifespan.py` and `dependencies/`: wiring only. They create long-lived resources and per-request objects, so they are the only places that import both `cores/` and `features/`.
  - `schemas/`: request and response models. `models/`: SQLAlchemy models. `exceptions/`: domain exceptions and their handlers.
- **Layers**: Repositories only access storage (DB, Redis, quiz files) and return what they read; they may translate driver errors into domain exceptions. Filtering, validation, and consistency checks belong in services. Domain rules (e.g. which dates are playable) belong with the service that enforces them, not in `utils/`.
- **Config**: Use env vars only for values that differ per environment, or secrets. Fixed paths tied to a docker-compose mount are code constants (e.g. log paths in `app/cores/logging.py`).
- **Tests**: Use TDD: write a failing test first, make it pass, then refactor. Code that the testing rules exempt from unit tests (simple delegation or mapping) is also exempt from this step. Follow the testing rules in [fastapi/tests/README.md](fastapi/tests/README.md).
- **Commits**: Conventional Commits with a scope, e.g. `feat(game): ...`, `fix(admin): ...`, `test(stats): ...`, `docs: ...`. Keep commits focused and imperative.
- **PRs**: Explain the behavior change, list affected endpoints or Redis keys, and include test results.

## Rules

- Write all comments in **English instead of Korean**.
- Do not point to docs from code comments (e.g. "see docs/..."). Write a brief explanation in the comment itself so the code is understandable on its own, without having to update the code whenever docs change.
- Always end every response with a summary of: changes made, items needing review, and verification & follow-up tasks.
