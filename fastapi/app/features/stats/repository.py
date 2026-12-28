import datetime

import redis.asyncio as redis
from sqlalchemy import select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

import app.exceptions as exc
from app.features.common.redis_keys import RedisDailyCountKeys, RedisStatKeys
from app.features.common.redis_scripts import (
    LINK_GUEST_STAT_SCRIPT,
    RECORD_GIVEUP_SCRIPT,
    RECORD_GUESS_SCRIPT,
    RECORD_HINT_SCRIPT,
)
from app.features.stats.dto import (
    DailyCounts,
    FlushResult,
    QuizResultEntry,
    RecentResults,
    ResultMap,
)
from app.models import UserQuizResult


class StatRepository:
    def __init__(self, session: AsyncSession, redis_client: redis.Redis):
        self.session = session
        self.redis = redis_client
        self._guess_script = self.redis.register_script(RECORD_GUESS_SCRIPT)
        self._hint_script = self.redis.register_script(RECORD_HINT_SCRIPT)
        self._giveup_script = self.redis.register_script(RECORD_GIVEUP_SCRIPT)
        self._link_guest_stat_script = self.redis.register_script(
            LINK_GUEST_STAT_SCRIPT
        )

    def _resolve_keys(
        self, subject_id: str, is_guest: bool, date: datetime.date
    ) -> RedisStatKeys:
        if is_guest:
            return RedisStatKeys.from_guest_and_date(subject_id, date)
        return RedisStatKeys.from_user_and_date(subject_id, date)

    # --- Redis: recording ---

    async def record_guess(
        self,
        subject_id: str,
        is_guest: bool,
        quiz_date: datetime.date,
        is_correct: bool,
    ) -> None:
        try:
            keys = self._resolve_keys(subject_id, is_guest, quiz_date)
            counts = RedisDailyCountKeys.from_date(quiz_date)
            result = "SUCCESS" if is_correct else "WRONG"
            await self._guess_script(
                keys=[keys.key, counts.key], args=[result, keys.ttl, counts.ttl]
            )
        except redis.RedisError as e:
            raise exc.StatRecordError(f"record_guess failed for {subject_id}") from e

    async def record_hint(
        self, subject_id: str, is_guest: bool, quiz_date: datetime.date
    ) -> None:
        try:
            keys = self._resolve_keys(subject_id, is_guest, quiz_date)
            await self._hint_script(keys=[keys.key], args=[keys.ttl])
        except redis.RedisError as e:
            raise exc.StatRecordError(f"record_hint failed for {subject_id}") from e

    async def record_giveup(
        self, subject_id: str, is_guest: bool, quiz_date: datetime.date
    ) -> None:
        try:
            keys = self._resolve_keys(subject_id, is_guest, quiz_date)
            counts = RedisDailyCountKeys.from_date(quiz_date)
            await self._giveup_script(
                keys=[keys.key, counts.key], args=[keys.ttl, counts.ttl]
            )
        except redis.RedisError as e:
            raise exc.StatRecordError(f"record_giveup failed for {subject_id}") from e

    # --- Redis: query ---

    async def fetch_stat(
        self, subject_id: str, is_guest: bool, quiz_date: datetime.date
    ) -> QuizResultEntry | None:
        """Get a single date's stat from Redis Hash. Returns None if no data."""
        keys = self._resolve_keys(subject_id, is_guest, quiz_date)
        data = await self.redis.hgetall(keys.key)
        if not data:
            return None
        return QuizResultEntry(
            status=data["status"],
            guess_count=int(data.get("guesses", 0)),
            hint_count=int(data.get("hints", 0)),
            solve_order=int(data["order"]) if "order" in data else None,
        )

    async def fetch_daily_counts(self, quiz_date: datetime.date) -> DailyCounts | None:
        """Return None if nobody has finished that date or the counts expired."""
        data = await self.redis.hgetall(RedisDailyCountKeys.from_date(quiz_date).key)
        if not data:
            return None
        solved = int(data.pop(RedisDailyCountKeys.SOLVED_FIELD, 0))
        giveups = int(data.pop(RedisDailyCountKeys.GIVEUP_FIELD, 0))
        # Every other field is a guess count
        return DailyCounts(
            guess_counts={int(guesses): int(n) for guesses, n in data.items()},
            solved=solved,
            giveups=giveups,
        )

    async def fetch_recent_results(
        self, subject_id: str, is_guest: bool, end_date: datetime.date
    ) -> RecentResults:
        """Fetch the recent window from Redis via pipeline.

        Keys outlive the window, so a missing key inside it means "not played".
        """
        days = RedisStatKeys.RECENT_DAYS
        dates = [end_date - datetime.timedelta(days=i) for i in range(days)]
        async with self.redis.pipeline(transaction=False) as pipe:
            for d in dates:
                keys = self._resolve_keys(subject_id, is_guest, d)
                pipe.hgetall(keys.key)
            responses = await pipe.execute()

        results: dict[datetime.date, QuizResultEntry] = {}
        for d, data in zip(dates, responses):
            if not data:
                continue
            results[d] = QuizResultEntry(
                status=data["status"],
                guess_count=int(data.get("guesses", 0)),
                hint_count=int(data.get("hints", 0)),
            )
        return RecentResults(results=results, start_date=dates[-1])

    # --- DB: query ---

    async def fetch_all_results(
        self, user_id: str, end_date: datetime.date
    ) -> ResultMap:
        """Fetch all records from DB + Redis merged. Redis takes priority for same date."""
        recent = await self.fetch_recent_results(user_id, False, end_date)
        return await self.fetch_full_results(user_id, recent)

    async def fetch_full_results(
        self, user_id: str, recent: RecentResults
    ) -> ResultMap:
        """Complete already-read recent records with the full DB history.

        The DB lags behind Redis until the next flush, so recent records take
        priority for the same date.
        """
        stmt = (
            select(UserQuizResult)
            .where(UserQuizResult.user_id == user_id)
            .order_by(UserQuizResult.quiz_date)
        )
        db_result = await self.session.execute(stmt)
        result_map: ResultMap = {}
        for r in db_result.scalars().all():
            result_map[r.quiz_date] = QuizResultEntry(
                status=r.status.value,
                guess_count=r.guess_count,
                hint_count=r.hint_count,
            )

        result_map.update(recent.results)
        return result_map

    # --- Batch: Redis → DB flush ---

    async def flush_stats(self, quiz_date: datetime.date) -> FlushResult:
        """Scan Redis stats for a date and flush to DB in streaming chunks.

        Processes keys in CHUNK_SIZE batches during SCAN iteration
        to avoid loading all keys into memory at once.
        """
        pattern = f"user:*:quiz:{quiz_date}:stat"

        CHUNK_SIZE = 1000
        keys_chunk: list[str] = []

        total_flushed = 0
        total_written = 0
        total_skipped = 0

        async for key in self.redis.scan_iter(match=pattern, count=CHUNK_SIZE):
            keys_chunk.append(key)

            if len(keys_chunk) >= CHUNK_SIZE:
                flushed, written, skipped = await self._process_and_upsert_chunk(
                    quiz_date, keys_chunk
                )
                total_flushed += flushed
                total_written += written
                total_skipped += skipped
                keys_chunk.clear()

        # Flush remaining keys
        if keys_chunk:
            flushed, written, skipped = await self._process_and_upsert_chunk(
                quiz_date, keys_chunk
            )
            total_flushed += flushed
            total_written += written
            total_skipped += skipped

        return FlushResult(
            flushed=total_flushed, written=total_written, skipped=total_skipped
        )

    async def _process_and_upsert_chunk(
        self, quiz_date: datetime.date, keys: list[str]
    ) -> tuple[int, int, int]:
        """Fetch hash data for keys via pipeline, parse into DB rows, and upsert.

        Returns (flushed, written, skipped).
        """
        async with self.redis.pipeline(transaction=False) as pipe:
            for key in keys:
                pipe.hgetall(key)
            responses = await pipe.execute()

        rows: list[dict] = []
        skipped = 0

        for key, data in zip(keys, responses):
            if not data:
                continue

            status = data.get("status")
            if status is None:
                skipped += 1
                continue

            user_id = key.split(":")[1]
            rows.append(
                {
                    "user_id": user_id,
                    "quiz_date": quiz_date,
                    "status": status,
                    "guess_count": int(data.get("guesses", 0)),
                    "hint_count": int(data.get("hints", 0)),
                }
            )

        written = await self._upsert_results(rows) if rows else 0

        return len(rows), written, skipped

    async def _upsert_results(self, results: list[dict]) -> int:
        """Batch upsert quiz results, skipping rows whose values are unchanged.

        Each dict: {user_id, quiz_date, status, guess_count, hint_count}

        Returns the number of rows actually inserted or updated.
        """
        if not results:
            return 0
        stmt = insert(UserQuizResult).values(results)
        stmt = stmt.on_conflict_do_update(
            index_elements=["user_id", "quiz_date"],
            set_={
                "status": stmt.excluded.status,
                "guess_count": stmt.excluded.guess_count,
                "hint_count": stmt.excluded.hint_count,
            },
            # Rewriting identical values only creates dead tuples and WAL
            where=tuple_(
                UserQuizResult.status,
                UserQuizResult.guess_count,
                UserQuizResult.hint_count,
            ).is_distinct_from(
                tuple_(
                    stmt.excluded.status,
                    stmt.excluded.guess_count,
                    stmt.excluded.hint_count,
                )
            ),
        )
        result = await self.session.execute(stmt)
        await self.session.commit()
        return result.rowcount

    # --- Guest: stat migration ---

    async def link_guest_stats(
        self, user_id: str, guest_id: str, today: datetime.date
    ) -> None:
        """Migrate guest stat keys to user keys for the recent window.

        For each date in the recent window:
        - If guest key absent: skip.
        - If user key already exists: delete guest key to prevent future conflicts,
          unless the guest solved it and the user record is still in progress.
        - Otherwise: rename guest key to user key.

        The daily counts are left alone: they hold no ids, and the game was
        already counted when the guest finished it.

        Each per-date migration is atomic via a Lua script to avoid TOCTOU races.
        """
        for i in range(RedisStatKeys.RECENT_DAYS):
            date = today - datetime.timedelta(days=i)
            guest_key = RedisStatKeys.from_guest_and_date(guest_id, date).key
            user_key = RedisStatKeys.from_user_and_date(user_id, date).key
            await self._link_guest_stat_script(keys=[guest_key, user_key])
