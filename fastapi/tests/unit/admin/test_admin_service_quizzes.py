"""Unit tests for AdminService.read_quizzes with a stubbed quiz file repo."""

import datetime

import pytest

import app.exceptions as exc
import app.schemas as schemas
from app.features.admin.quiz_file_repo import QuizFileContent
from app.features.admin.service import AdminService
from app.features.common.quiz_db import QuizRow


def _quiz(date: datetime.date) -> QuizRow:
    return QuizRow(
        date=date.isoformat(), word=f"정답{date.day}", tag="랜덤", description="설명"
    )


def _readable(date: datetime.date) -> QuizFileContent:
    return QuizFileContent(quiz=_quiz(date), rank_one=("사과", 90.0))


@pytest.fixture
def make_service(mocker, today):
    def _make(contents: dict[datetime.date, QuizFileContent]) -> AdminService:
        quiz_file_repo = mocker.Mock()
        quiz_file_repo.list_dates.return_value = list(contents)
        quiz_file_repo.read_quiz = mocker.AsyncMock(side_effect=contents.__getitem__)
        return AdminService(
            admin_repo=mocker.Mock(),
            outage_repo=mocker.Mock(),
            quiz_builder=mocker.Mock(),
            validator=mocker.Mock(),
            quiz_file_repo=quiz_file_repo,
            today=today,
        )

    return _make


@pytest.mark.asyncio
async def test_lists_quizzes_from_yesterday_onward(make_service, today, yesterday):
    day_before = yesterday - datetime.timedelta(days=1)
    service = make_service({d: _readable(d) for d in [day_before, yesterday, today]})

    result = await service.read_quizzes()

    assert result == {
        d: schemas.Answer(word=f"정답{d.day}", tag="랜덤", description="설명")
        for d in [yesterday, today]
    }


@pytest.mark.parametrize(
    "make_content",
    [
        lambda d: QuizFileContent(quiz=None, rank_one=("사과", 90.0)),
        lambda d: QuizFileContent(quiz=_quiz(d), rank_one=None),
    ],
    ids=["missing_quiz_row", "missing_rank_one"],
)
@pytest.mark.asyncio
async def test_incomplete_file_raises_with_its_date(make_service, today, make_content):
    service = make_service({today: make_content(today)})

    with pytest.raises(exc.QuizInconsistentError, match=today.isoformat()):
        await service.read_quizzes()
