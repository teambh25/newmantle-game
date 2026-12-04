# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Korean word guessing game API (similar to Semantle). FastAPI backend fronted by Nginx with SSL.

- **Redis** is the primary store (AOF persistence). Data auto-expires via TTL, so preserve the established key patterns and TTL behavior when changing persistence.
- **PostgreSQL (Supabase)** persists user stats and also handles auth. It is external and not part of Docker Compose.

## Operating Context

- **Server**: Oracle Cloud free tier, 2 vCPU / 1 GB RAM. Keep memory use and per-request work low.
- **Instance may be terminated without warning** (free tier risk). That is why durable data (user stats, auth) lives in Supabase rather than on the server.
- **Traffic**: ~2,000 DAU on weekdays, ~1,000 DAU on weekends.
- **Scheduled jobs run in a local Airflow** on a personal desktop, not in this app. Airflow calls the admin API:
  - Stats flush (Redis -> Supabase): daily at 17:30 KST
  - Quiz registration: Wed/Fri/Sun at 17:00 KST
- **Scheduled runs can be missed** when the desktop is off. Jobs must be safe to re-run later for a past date.

## Commands

```bash
# Run all containers
sudo docker-compose up -d

# Run tests
docker compose -f docker-compose.test.yml run --rm fastapi-test

# Run a single test
docker compose -f docker-compose.test.yml run --rm fastapi-test tests/unit/game/test_service.py -v

# Lint & format (from fastapi/ directory)
cd fastapi && ruff check --fix && ruff format
```

## Conventions

- **Layering**: Routers -> Services -> Repositories. Keep routers thin, put business rules in services, and isolate Redis/DB access in repositories.
- **Timezone**: Dates follow Seoul time (KST, UTC+9).
- **Errors & responses**: Use the custom `BaseAppException` hierarchy and existing `app.schemas` models rather than raw HTTP errors or ad-hoc response shapes.
- **Secrets**: Create local config from `.env.example`; never commit secrets.
- **Tests**: Follow the rules in [fastapi/tests/README.md](fastapi/tests/README.md).
- **Commits**: Conventional Commits with a scope, e.g. `feat(game): ...`, `fix(admin): ...`, `test(stats): ...`, `docs: ...`. Keep commits focused and imperative.
- **PRs**: Explain the behavior change, list affected endpoints or Redis keys, and include test results.

## Rules

- **v1 is finalized and currently in production. Do not modify `app/features/game/v1`.**
- Write all comments in **English instead of Korean**.
- Do not point to docs from code comments (e.g. "see docs/..."). Write a brief explanation in the comment itself so the code is understandable on its own, without having to update the code whenever docs change.
- Always end every response with a summary of: changes made, items needing review, and verification & follow-up tasks.
