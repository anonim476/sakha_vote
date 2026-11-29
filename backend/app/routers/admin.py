from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import require_moderator
from ..models import Initiative, InitiativeStatus, ModerationAction, Survey, SurveyOption, SurveyStatus, User, Vote
from ..schemas import CloseSurveyOut, InitiativeOut, ModerateIn, RoleUpdateIn, StatusUpdateIn, SurveyCreate, SurveyOut, UserOut

router = APIRouter(prefix="/api/admin", tags=["moderation"])

@router.get("/users", response_model=list[UserOut])
def list_users(_: User = Depends(require_moderator), db: Session = Depends(get_db)):
    return list(db.scalars(select(User).order_by(User.id)))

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
    survey = Survey(idea_id=payload.idea_id, title=payload.title, scope=payload.scope, district_id=district_id, starts_at=payload.starts_at or datetime.now(timezone.utc), ends_at=payload.ends_at, status=SurveyStatus.ACTIVE.value, created_by=moderator.id)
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
    if idea.status not in {InitiativeStatus.IN_PROGRESS.value, InitiativeStatus.VOTING.value} and payload.status == InitiativeStatus.COMPLETED.value:
        raise HTTPException(status_code=409, detail="Initiative must be in progress before completion")
    if payload.status == InitiativeStatus.COMPLETED.value and not payload.result_photo_url:
        raise HTTPException(status_code=422, detail="result_photo_url is required for completion")
    idea.status = payload.status
    idea.assignee = payload.assignee
    idea.deadline = payload.deadline
    idea.result_photo_url = payload.result_photo_url
    idea.result_comment = payload.result_comment
    log_action(db, moderator, "initiative", idea.id, payload.status, payload.result_comment)
    db.commit()
    db.refresh(idea)
    return idea
