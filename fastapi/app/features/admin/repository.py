from itertools import islice

import redis.asyncio as redis
from loguru import logger

from app.exceptions.exceptions import QuizInconsistentError
from app.features.common.redis_keys import RedisQuizData, RedisQuizKeys


class AdminRepo:
    HASH_CHUNK_SIZE = 10_000
    TEMP_KEY_TTL_SECONDS = 60 * 60

    def __init__(self, rd: redis.Redis, hash_chunk_size: int = HASH_CHUNK_SIZE):
        if hash_chunk_size < 1:
            raise ValueError("hash_chunk_size must be greater than zero")
        self.rd = rd
        self.hash_chunk_size = hash_chunk_size

    async def upsert_quiz(self, quiz: RedisQuizData):
        tmp_scores_key = f"{quiz.keys.scores_key}:tmp"
        tmp_ranking_key = f"{quiz.keys.ranking_key}:tmp"

        await self.rd.unlink(tmp_scores_key, tmp_ranking_key)
        logger.debug(
            "Quiz temp keys cleared | scores_key={} ranking_key={}",
            tmp_scores_key,
            tmp_ranking_key,
        )

        await self._write_hash_in_chunks(tmp_scores_key, quiz.scores_map)
        logger.debug(
            "Quiz scores stored | key={} fields={}",
            tmp_scores_key,
            len(quiz.scores_map),
        )

        await self._write_hash_in_chunks(tmp_ranking_key, quiz.ranking_map)
        logger.debug(
            "Quiz ranking stored | key={} fields={}",
            tmp_ranking_key,
            len(quiz.ranking_map),
        )

        await self._validate_hash_size(tmp_scores_key, len(quiz.scores_map))
        await self._validate_hash_size(tmp_ranking_key, len(quiz.ranking_map))
        logger.debug(
            "Quiz temp hashes validated | scores_key={} ranking_key={}",
            tmp_scores_key,
            tmp_ranking_key,
        )

        # Publish both completed hashes together so readers never see partial data.
        async with self.rd.pipeline(transaction=True) as pipe:
            pipe.rename(tmp_scores_key, quiz.keys.scores_key)
            pipe.rename(tmp_ranking_key, quiz.keys.ranking_key)
            pipe.expireat(quiz.keys.scores_key, quiz.expire_at)
            pipe.expireat(quiz.keys.ranking_key, quiz.expire_at)
            pipe.set(quiz.keys.answers_key, quiz.answer, exat=quiz.expire_at)
            pipe.sadd("quiz:index", quiz.keys.answers_key)
            await pipe.execute()
        logger.debug(
            "Quiz Redis data published | scores_key={} ranking_key={}",
            quiz.keys.scores_key,
            quiz.keys.ranking_key,
        )

    async def _write_hash_in_chunks(self, key: str, mapping: dict):
        items = iter(mapping.items())
        first_chunk = dict(islice(items, self.hash_chunk_size))
        if not first_chunk:
            return

        # Set a cleanup TTL when the temporary hash is first created.
        async with self.rd.pipeline(transaction=True) as pipe:
            pipe.hset(key, mapping=first_chunk)
            pipe.expire(key, self.TEMP_KEY_TTL_SECONDS)
            await pipe.execute()

        while chunk := dict(islice(items, self.hash_chunk_size)):
            await self.rd.hset(key, mapping=chunk)

    async def _validate_hash_size(self, key: str, expected_size: int):
        actual_size = await self.rd.hlen(key)
        if actual_size != expected_size:
            raise QuizInconsistentError(
                f"Incomplete Redis hash: key={key}, "
                f"expected={expected_size}, actual={actual_size}"
            )

    async def fetch_all_answers(self):
        answer_keys = list(await self.rd.smembers("quiz:index"))
        if not answer_keys:
            return [], []
        answers = await self.rd.mget(answer_keys)

        # Lazy cleanup: remove stale keys where TTL has expired
        live_keys, live_answers = [], []
        stale_keys = []
        for key, ans in zip(answer_keys, answers):
            if ans is not None:
                live_keys.append(key)
                live_answers.append(ans)
            else:
                stale_keys.append(key)
        if stale_keys:
            await self.rd.srem("quiz:index", *stale_keys)

        return live_keys, live_answers

    async def delete_quiz(self, keys: RedisQuizKeys):
        async with self.rd.pipeline(transaction=True) as pipe:
            pipe.unlink(keys.answers_key, keys.scores_key, keys.ranking_key)
            pipe.srem("quiz:index", keys.answers_key)
            results = await pipe.execute()
        return results[0]
