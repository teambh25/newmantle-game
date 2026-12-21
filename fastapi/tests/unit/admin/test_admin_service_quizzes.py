"""Unit tests for AdminService.read_quizzes with a stubbed quiz file repo."""

import datetime

import pytest

import app.exceptions as exc
import app.schemas as schemas
from app.features.admin.service import AdminService
from app.features.common.quiz_db import QuizRow


def _quiz(date: datetime.date) -> QuizRow:
    return QuizRow(answer=f"정답{date.day}", tag="랜덤", description="설명")


@pytest.fixture
def make_service(mocker, today):
    def _make(contents: dict[datetime.date, QuizRow | None]) -> AdminService:
        quiz_file_repo = mocker.Mock()
        quiz_file_repo.list_dates.return_value = list(contents)
        quiz_file_repo.read_quiz = mocker.AsyncMock(side_effect=contents.__getitem__)
        return AdminService(
            outage_repo=mocker.Mock(),
            quiz_file_repo=quiz_file_repo,
            today=today,
        )

    return _make


@pytest.mark.asyncio
async def test_lists_quizzes_from_yesterday_onward(make_service, today, yesterday):
    day_before = yesterday - datetime.timedelta(days=1)
    service = make_service({d: _quiz(d) for d in [day_before, yesterday, today]})

    result = await service.read_quizzes()

    assert result == {
        d: schemas.Answer(word=f"정답{d.day}", tag="랜덤", description="설명")
        for d in [yesterday, today]
    }


@pytest.mark.asyncio
async def test_file_without_quiz_row_raises_with_its_date(make_service, today):
    service = make_service({today: None})

    with pytest.raises(exc.QuizInconsistentError, match=today.isoformat()):
        await service.read_quizzes()
