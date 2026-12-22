import datetime

import pytest

import app.exceptions as exc
import app.schemas as schemas
from app.features.common.quiz_db import QuizRow
from app.features.game.repository import GameRepo
from app.features.game.v2.service import GameServiceV2

TODAY = datetime.date(2025, 8, 29)
QUIZ = QuizRow(answer="정답", tag="정답 태그", description="정답 설명입니다.")


@pytest.fixture
def stub_repo(mocker):
    repo = mocker.MagicMock(spec=GameRepo)
    repo.get_quiz.return_value = QUIZ
    # The answer is never in the scores table, and neither are unknown words.
    repo.get_score.return_value = None
    return repo


@pytest.fixture
def game_service(stub_repo):
    return GameServiceV2(stub_repo, TODAY)


def days(n: int) -> datetime.timedelta:
    return datetime.timedelta(days=n)


NOT_ALLOWED_DATES = pytest.mark.parametrize(
    "date",
    [TODAY + days(1), TODAY + days(3), TODAY - days(2), TODAY - days(5)],
    ids=["tomorrow", "future", "day_before_yesterday", "old"],
)
ALLOWED_DATES = pytest.mark.parametrize(
    "date", [TODAY, TODAY - days(1)], ids=["today", "yesterday"]
)


class TestGuess:
    def test_answer_word_returns_answer(self, game_service):
        result = game_service.guess(TODAY, "정답")

        assert result == (
            True,
            None,
            None,
            schemas.Answer(
                word="정답", tag="정답 태그", description="정답 설명입니다."
            ),
        )

    def test_ranked_word_returns_score_and_rank(self, game_service, stub_repo):
        stub_repo.get_score.return_value = (95.46, 120)

        assert game_service.guess(TODAY, "단어") == (False, 95.46, 120, None)

    def test_word_beyond_revealed_ranks_returns_rank_minus_one(
        self, game_service, stub_repo
    ):
        stub_repo.get_score.return_value = (10.0, None)

        assert game_service.guess(TODAY, "단어") == (False, 10.0, -1, None)

    def test_unknown_word_raises(self, game_service, stub_repo):
        stub_repo.get_score.return_value = None

        with pytest.raises(exc.WordNotFound):
            game_service.guess(TODAY, "없는단어")

    @ALLOWED_DATES
    def test_allowed_dates_are_served(self, game_service, stub_repo, date):
        stub_repo.get_score.return_value = (50.0, 3)

        assert game_service.guess(date, "단어") == (False, 50.0, 3, None)

    @NOT_ALLOWED_DATES
    def test_raises_when_date_not_allowed(self, game_service, date):
        with pytest.raises(exc.DateNotAllowed):
            game_service.guess(date, "단어")


class TestHint:
    def test_rank_zero_returns_initial_consonants_of_answer(self, game_service):
        assert game_service.hint(TODAY, 0) == ("ㅈㄷ", None)

    def test_rank_returns_word_and_score(self, game_service, stub_repo):
        stub_repo.get_word_by_rank.return_value = ("사과", 98.7)

        assert game_service.hint(TODAY, 10) == ("사과", 98.7)

    def test_rank_missing_from_file_raises(self, game_service, stub_repo):
        # Ranks beyond what the file reveals have no row.
        stub_repo.get_word_by_rank.return_value = None

        with pytest.raises(exc.RankNotFound):
            game_service.hint(TODAY, 1000)

    @NOT_ALLOWED_DATES
    def test_raises_when_date_not_allowed(self, game_service, date):
        with pytest.raises(exc.DateNotAllowed):
            game_service.hint(date, 1)


class TestGiveUp:
    def test_returns_answer(self, game_service):
        assert game_service.give_up(TODAY) == schemas.Answer(
            word="정답", tag="정답 태그", description="정답 설명입니다."
        )

    @NOT_ALLOWED_DATES
    def test_raises_when_date_not_allowed(self, game_service, date):
        with pytest.raises(exc.DateNotAllowed):
            game_service.give_up(date)


@pytest.mark.parametrize(
    "call",
    [
        lambda service: service.guess(TODAY, "정답"),
        lambda service: service.hint(TODAY, 0),
        lambda service: service.give_up(TODAY),
    ],
    ids=["guess", "hint_zero", "give_up"],
)
def test_file_without_quiz_row_raises(game_service, stub_repo, call):
    stub_repo.get_quiz.return_value = None

    with pytest.raises(exc.QuizInconsistentError):
        call(game_service)
