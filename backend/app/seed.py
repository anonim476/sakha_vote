"""Тестовые данные (B.3): пример инициативы и активный опрос из задания, тестовые пользователи."""
from datetime import datetime
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import Initiative, InitiativeStatus, Survey, SurveyOption, SurveyStatus, User

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
TEST_USERS = ("+79141110001", "+79141110002", "+79141110003")


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def seed_demo(db: Session) -> None:
    if db.scalar(select(Initiative.id).limit(1)) is not None:
        return
    users = []
    for phone in TEST_USERS:
        user = db.scalar(select(User).where(User.phone == phone))
        if not user:
            user = User(phone=phone, district_id=1)
            db.add(user)
        users.append(user)
    db.flush()

    example = load("example_init_Yakutsk.json")
    idea = Initiative(
        author_id=users[0].id,
        title=example["title"],
        description=example["description"],
        district_id=example["district_id"],
        status=InitiativeStatus.VOTING.value,
        created_at=datetime.fromisoformat(example["created_at"]),
    )
    db.add(idea)
    db.flush()

    poll = load("example_survey_Yakutsk.json")
    survey = Survey(
        idea_id=idea.id,
        title=poll["question"],
        district_id=idea.district_id,
        starts_at=datetime.fromisoformat(poll["starts_at"]),
        ends_at=datetime.fromisoformat(poll["ends_at"]),
        status=SurveyStatus.ACTIVE.value,
        created_by=users[0].id,
    )
    survey.options = [SurveyOption(text=item["text"]) for item in poll["options"]]
    db.add(survey)
    db.commit()
