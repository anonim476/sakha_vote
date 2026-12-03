"""Демо-инициативы и опрос для пустой базы."""
from datetime import datetime, timedelta
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import add_event, District, Initiative, Support, Survey, SurveyOption, SurveyStatus, User, Vote

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "demo_Yakutsk.json"


def seed_demo(db: Session) -> None:
    if db.scalar(select(Initiative.id).limit(1)) is not None:
        return
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    districts = {row.name: row.id for row in db.scalars(select(District))}
    # Вымышленные жители с номерами +7000…: нужны только как авторы поддержки и голосов.
    residents = []
    for number in range(data["residents"]):
        phone = f"+7000000{number:04d}"
        user = db.scalar(select(User).where(User.phone == phone))
        if not user:
            user = User(phone=phone)
            db.add(user)
        residents.append(user)
    db.flush()
    for item in data["initiatives"]:
        idea = Initiative(
            author_id=residents[0].id, title=item["title"], description=item["description"],
            district_id=districts[item["district"]], status=item["status"], topic=item["topic"],
            created_at=datetime.fromisoformat(item["created_at"]),
            result_comment=item.get("result_comment"), lat=item.get("lat"), lon=item.get("lon"),
        )
        db.add(idea)
        db.flush()
        # история для показа: этапы, через которые идея уже прошла
        chain = ["created", "approved", "support_reached", "voting_started", "voting_closed", "in_progress", "completed"]
        reached = {"moderation": 1, "support": 2, "ready_for_survey": 3, "voting": 4, "in_progress": 6, "completed": 7}.get(item["status"], 1)
        if item["status"] == "in_progress" and not item.get("survey"):
            chain = ["created", "approved", "support_reached", "in_progress"]
            reached = 4
        for step, kind in enumerate(chain[:reached]):
            add_event(db, idea.id, kind, at=idea.created_at + timedelta(days=step * 3))
        db.add_all([Support(user_id=user.id, idea_id=idea.id) for user in residents[: item.get("supports", 0)]])
        poll = item.get("survey")
        if not poll:
            continue
        survey = Survey(
            idea_id=idea.id, title=poll["title"], district_id=idea.district_id,
            starts_at=datetime.fromisoformat(poll["starts_at"]), ends_at=datetime.fromisoformat(poll["ends_at"]),
            status=poll.get("status", SurveyStatus.ACTIVE.value), created_by=residents[0].id,
        )
        if survey.status == SurveyStatus.CLOSED.value:
            survey.closed_at = survey.ends_at
        survey.options = [SurveyOption(text=option["text"]) for option in poll["options"]]
        db.add(survey)
        db.flush()
        voters = iter(residents)
        for option, spec in zip(survey.options, poll["options"]):
            for _ in range(spec["votes"]):
                db.add(Vote(user_id=next(voters).id, survey_id=survey.id, option_id=option.id))
        if survey.status == SurveyStatus.CLOSED.value:
            survey.winning_option_id = max(zip(poll["options"], survey.options), key=lambda pair: pair[0]["votes"])[1].id
    db.commit()
