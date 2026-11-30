from datetime import datetime, timezone
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_moderator
from ..models import District, Initiative, InitiativeStatus, ModerationAction, Survey, SurveyOption, SurveyStatus, User, UserRole, Vote
from ..schemas import ActionOut, CloseSurveyOut, InitiativeOut, ModerateIn, RoleUpdateIn, StatusUpdateIn, SurveyCreate, SurveyOut, UserOut, UserPage

router = APIRouter(prefix="/api/admin", tags=["moderation"])

@router.get("/users", response_model=UserPage)
def list_users(
    q: str = "", role: str = "", limit: int = Query(default=20, ge=1, le=100), offset: int = Query(default=0, ge=0),
    _: User = Depends(require_moderator), db: Session = Depends(get_db),
):
    # Жителей могут быть тысячи: поиск по цифрам номера, фильтр по роли и вывод страницами.
    query = select(User)
    digits = re.sub(r"\D", "", q)
    if len(digits) == 11 and digits.startswith("8"):
        digits = "7" + digits[1:]
    if digits:
        query = query.where(User.phone.contains(digits))
    if role == "staff":
        query = query.where(User.role != UserRole.USER.value)
    elif role in {item.value for item in UserRole}:
        query = query.where(User.role == role)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    items = list(db.scalars(query.order_by(User.id).offset(offset).limit(limit)))
    return UserPage(items=items, total=total)


@router.patch("/users/{user_id}/role", response_model=UserOut)
def update_user_role(user_id: int, payload: RoleUpdateIn, actor: User = Depends(require_moderator), db: Session = Depends(get_db)):
    if actor.role != "admin":
        raise HTTPException(status_code=403, detail="Only an admin can assign roles")
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    user.role = payload.role
    db.commit()
    db.refresh(user)
    return user


def log_action(db: Session, moderator: User, entity_type: str, entity_id: int, action: str, comment: str | None = None):
    db.add(ModerationAction(moderator_id=moderator.id, entity_type=entity_type, entity_id=entity_id, action=action, comment=comment))


@router.get("/actions", response_model=list[ActionOut])
def list_actions(limit: int = Query(default=30, ge=1, le=100), _: User = Depends(require_moderator), db: Session = Depends(get_db)):
    """Журнал: кто и что сделал с идеями и голосованиями, свежие записи первыми."""
    rows = db.execute(
        select(ModerationAction, User.phone).join(User, User.id == ModerationAction.moderator_id)
        .order_by(ModerationAction.id.desc()).limit(limit)
    ).all()
    result = []
    for entry, phone in rows:
        target = db.get(Survey if entry.entity_type == "survey" else Initiative, entry.entity_id)
        # у закрытия опроса в comment лежит служебная пометка о победившем варианте
        comment = None if entry.entity_type == "survey" else entry.comment
        result.append(ActionOut(
            id=entry.id, action=entry.action, entity_type=entry.entity_type, title=target.title if target else "",
            comment=comment, moderator_phone=phone, created_at=entry.created_at,
        ))
    return result


@router.get("/moderation/queue", response_model=list[InitiativeOut])
def moderation_queue(_: User = Depends(require_moderator), db: Session = Depends(get_db)):
    return list(db.scalars(select(Initiative).where(Initiative.status == InitiativeStatus.MODERATION.value).order_by(Initiative.created_at)))


@router.post("/ideas/{idea_id}/moderate", response_model=InitiativeOut)
def moderate_idea(idea_id: int, payload: ModerateIn, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    idea = db.get(Initiative, idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    if idea.status != InitiativeStatus.MODERATION.value:
        raise HTTPException(status_code=409, detail="Only initiatives in moderation can be decided")
    if payload.decision == "reject" and not payload.reason:
        raise HTTPException(status_code=422, detail="Rejection reason is required")
    idea.moderator_id = moderator.id
    idea.moderated_at = datetime.now(timezone.utc)
    idea.status = InitiativeStatus.SUPPORT.value if payload.decision == "approve" else InitiativeStatus.REJECTED.value
    idea.reject_reason = payload.reason if payload.decision == "reject" else None
    if payload.topic:
        idea.topic = payload.topic.value
    log_action(db, moderator, "initiative", idea.id, payload.decision, payload.reason)
    db.commit()
    db.refresh(idea)
    return idea


@router.post("/surveys", response_model=SurveyOut, status_code=201)
def create_survey(payload: SurveyCreate, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    idea = db.get(Initiative, payload.idea_id) if payload.idea_id else None
    if payload.idea_id and not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    if idea and idea.status != InitiativeStatus.READY_FOR_SURVEY.value:
        raise HTTPException(status_code=409, detail="Initiative is not ready for a survey")
    district_id = payload.district_id
    if payload.scope == "district" and not district_id:
        if not idea:
            raise HTTPException(status_code=422, detail="district_id is required for a district survey")
        district_id = idea.district_id
    if district_id and not db.get(District, district_id):
        raise HTTPException(status_code=404, detail="District not found")
    now = datetime.now(timezone.utc)
    starts_at = payload.starts_at or now
    if payload.ends_at:
        # дата без часового пояса считается UTC
        ends_at, begins = (d if d.tzinfo else d.replace(tzinfo=timezone.utc) for d in (payload.ends_at, starts_at))
        if ends_at <= begins or ends_at <= now:
            raise HTTPException(status_code=422, detail="ends_at must be in the future and after starts_at")
    survey = Survey(idea_id=payload.idea_id, title=payload.title, scope=payload.scope, district_id=district_id, starts_at=starts_at, ends_at=payload.ends_at, status=SurveyStatus.ACTIVE.value, created_by=moderator.id)
    survey.options = [SurveyOption(text=item.text) for item in payload.options]
    db.add(survey)
    if idea:
        idea.status = InitiativeStatus.VOTING.value
        log_action(db, moderator, "initiative", idea.id, "start_survey")
    db.commit()
    db.refresh(survey)
    return survey


@router.post("/surveys/{survey_id}/close", response_model=CloseSurveyOut)
def close_survey(survey_id: int, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    survey = db.get(Survey, survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Survey not found")
    if survey.status != SurveyStatus.ACTIVE.value:
        raise HTTPException(status_code=409, detail="Only active surveys can be closed")
    rows = db.execute(select(SurveyOption.id, func.count(Vote.id).label("votes")).outerjoin(Vote, Vote.option_id == SurveyOption.id).where(SurveyOption.survey_id == survey.id).group_by(SurveyOption.id).order_by(func.count(Vote.id).desc(), SurveyOption.id)).all()
    winner = rows[0][0] if rows and rows[0][1] > 0 else None
    survey.status = SurveyStatus.CLOSED.value
    survey.closed_at = datetime.now(timezone.utc)
    survey.winning_option_id = winner
    if survey.idea_id:
        idea = db.get(Initiative, survey.idea_id)
        if idea and idea.status == InitiativeStatus.VOTING.value:
            idea.status = InitiativeStatus.IN_PROGRESS.value
        log_action(db, moderator, "survey", survey.id, "close", f"winning_option_id={winner}")
    db.commit()
    return CloseSurveyOut(survey_id=survey.id, status=survey.status, winning_option_id=winner, message="Survey closed; initiative moved to in progress")


@router.patch("/ideas/{idea_id}/status", response_model=InitiativeOut)
def update_idea_status(idea_id: int, payload: StatusUpdateIn, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    idea = db.get(Initiative, idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    # Из модерации и сбора поддержки перескочить в работу нельзя; из voting выводит закрытие опроса.
    allowed = {
        InitiativeStatus.IN_PROGRESS.value: {InitiativeStatus.READY_FOR_SURVEY.value, InitiativeStatus.IN_PROGRESS.value},
        InitiativeStatus.COMPLETED.value: {InitiativeStatus.IN_PROGRESS.value},
    }
    if idea.status not in allowed[payload.status]:
        raise HTTPException(status_code=409, detail=f"Cannot move initiative from {idea.status} to {payload.status}")
    if payload.status == InitiativeStatus.COMPLETED.value and not payload.result_photo_url:
        raise HTTPException(status_code=422, detail="result_photo_url is required for completion")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(idea, field, value)
    log_action(db, moderator, "initiative", idea.id, payload.status, payload.result_comment)
    db.commit()
    db.refresh(idea)
    return idea
