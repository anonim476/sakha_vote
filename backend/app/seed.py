"""Тестовые данные: инициатива и активный опрос из задания, идеи на сборе поддержки, тестовые пользователи."""
from datetime import datetime
import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import District, Initiative, InitiativeStatus, Support, Survey, SurveyOption, SurveyStatus, User, Vote

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures"
TEST_USERS = ("+79141110001", "+79141110002", "+79141110003")


def load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def get_user(db: Session, phone: str, district_id: int | None = None) -> User:
    user = db.scalar(select(User).where(User.phone == phone))
    if not user:
        user = User(phone=phone, district_id=district_id)
        db.add(user)
    return user


def seed_demo(db: Session) -> None:
    if db.scalar(select(Initiative.id).limit(1)) is not None:
        return
    data = load("test_data_Yakutsk.json")
    users = [get_user(db, phone, district_id=1) for phone in TEST_USERS]
    # Вымышленные жители с номерами +7000…: только авторы поддержки и голосов.
    residents = [get_user(db, f"+7000000{number:04d}") for number in range(data["residents"])]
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
    db.flush()
    voters = iter(residents)
    for option, votes in zip(survey.options, data["example_votes"]):
        for _ in range(votes):
            db.add(Vote(user_id=next(voters).id, survey_id=survey.id, option_id=option.id))

    districts = {row.name: row.id for row in db.scalars(select(District))}
    for item in data["initiatives"]:
        extra = Initiative(
            author_id=residents[0].id,
            title=item["title"],
            description=item["description"],
            district_id=districts[item["district"]],
            status=InitiativeStatus.SUPPORT.value,
            created_at=datetime.fromisoformat(item["created_at"]),
        )
        db.add(extra)
        db.flush()
        db.add_all([Support(user_id=user.id, idea_id=extra.id) for user in residents[: item["supports"]]])
    db.commit()
