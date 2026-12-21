import datetime

import app.exceptions as exc
import app.schemas as schemas
from app.features.admin.quiz_file_repo import QuizFileRepo
from app.features.common.repository import OutageDateRepository


class AdminService:
    def __init__(
        self,
        outage_repo: OutageDateRepository,
        quiz_file_repo: QuizFileRepo,
        today: datetime.date,
    ):
        self.quiz_file_repo = quiz_file_repo
        self.today = today
        self.outage_repo = outage_repo

    async def read_quizzes(self) -> dict[datetime.date, schemas.Answer]:
        """List the stored quizzes from yesterday onward.

        Raises QuizInconsistentError naming the first file that lacks a quiz
        row or a rank 1 word, since the game cannot serve such a file.
        """
        # Files are kept for 30 days, but the game only serves today and
        # yesterday, so older files are left out of the list.
        since = self.today - datetime.timedelta(days=1)
        answers = {}
        for date in sorted(self.quiz_file_repo.list_dates()):
            if date < since:
                continue
            content = await self.quiz_file_repo.read_quiz(date)
            if content.quiz is None:
                raise exc.QuizInconsistentError(f"Quiz file {date} has no quiz row")
            if content.rank_one is None:
                raise exc.QuizInconsistentError(f"Quiz file {date} has no rank 1 word")
            answers[date] = schemas.Answer(
                word=content.quiz.answer,
                tag=content.quiz.tag,
                description=content.quiz.description,
            )
        return answers

    # --- Outage Dates ---

    async def refresh_outage_dates(self) -> list[datetime.date]:
        # Outage dates are edited directly in the DB, so the cache is reloaded
        # on demand to make an edit visible before the cache TTL runs out.
        return await self.outage_repo.refresh()
