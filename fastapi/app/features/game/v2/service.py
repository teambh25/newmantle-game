import datetime

import app.exceptions as exc
import app.schemas as schemas
import app.utils as utils
from app.features.common.quiz_db import QuizRow
from app.features.game.repository import GameRepo

# Rank shown for words beyond the ranks the quiz file reveals.
UNREVEALED_RANK = -1


class GameServiceV2:
    """Game rules on top of the quiz files.

    Methods are plain `def` on purpose: they only do quick synchronous SQLite
    reads and never wait on I/O, so making them `async` would suggest awaiting
    that does not happen.
    """

    def __init__(self, game_repo: GameRepo, today: datetime.date):
        self.repo = game_repo
        self.today = today

    def guess(self, date: datetime.date, word: str):
        self._validate_date(date)
        # Most guesses are ranked words, so look in scores first. The answer is
        # never stored there, so the quiz row is read only when it misses.
        score_rank = self.repo.get_score(date, word)
        if score_rank is not None:
            score, rank = score_rank
            return False, score, _display_rank(rank), None
        quiz = self._get_quiz(date)
        if word == quiz.answer:
            return True, None, None, _to_answer(quiz)
        raise exc.WordNotFound(f"date={date}, word={word}")

    def hint(self, date: datetime.date, rank: int):
        self._validate_date(date)
        if rank == 0:
            quiz = self._get_quiz(date)
            return utils.extract_initial_consonant(quiz.answer), None
        word_score = self.repo.get_word_by_rank(date, rank)
        if word_score is None:
            # The quiz file decides how many ranks are revealed.
            raise exc.RankNotFound(f"date={date}, rank={rank}")
        return word_score

    def give_up(self, date: datetime.date):
        self._validate_date(date)
        return _to_answer(self._get_quiz(date))

    def _get_quiz(self, date: datetime.date) -> QuizRow:
        quiz = self.repo.get_quiz(date)
        if quiz is None:
            raise exc.QuizInconsistentError(f"Quiz file {date} has no quiz row")
        return quiz

    def _validate_date(self, date: datetime.date):
        if not utils.is_playable(date, self.today):
            raise exc.DateNotAllowed(f"date={date}")


def _to_answer(quiz: QuizRow) -> schemas.Answer:
    return schemas.Answer(word=quiz.answer, tag=quiz.tag, description=quiz.description)


def _display_rank(rank: int | None) -> int:
    return UNREVEALED_RANK if rank is None else rank
