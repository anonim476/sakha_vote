from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, get_optional_user
from ..models import District, Initiative, InitiativeStatus, Support, Survey, SurveyStatus, Topic, User, utcnow
from ..schemas import InitiativeCreate, InitiativeOut, SupportOut

router = APIRouter(prefix="/api/ideas", tags=["ideas"])


PUBLIC_STATUSES = (
    InitiativeStatus.SUPPORT.value,
    InitiativeStatus.READY_FOR_SURVEY.value,
    InitiativeStatus.VOTING.value,
    InitiativeStatus.IN_PROGRESS.value,
    InitiativeStatus.COMPLETED.value,
)


@router.get("", response_model=list[InitiativeOut])
def list_ideas(status: str | None = None, district_id: int | None = None, topic: Topic | None = None, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    # На модерации и отклонённые видит только автор; модераторы работают через /api/admin.
    visible = Initiative.status.in_(PUBLIC_STATUSES)
    if user:
        visible = or_(visible, Initiative.author_id == user.id)
    query = select(Initiative).where(visible).order_by(Initiative.created_at.desc())
    if status:
        query = query.where(Initiative.status == status)
    if district_id:
        query = query.where(Initiative.district_id == district_id)
    if topic:
        query = query.where(Initiative.topic == topic.value)
    ideas = list(db.scalars(query))
    counts = dict(db.execute(select(Support.idea_id, func.count(Support.id)).group_by(Support.idea_id)).all())
    mine = set(db.scalars(select(Support.idea_id).where(Support.user_id == user.id))) if user else set()
    surveys = dict(db.execute(select(Survey.idea_id, Survey.id).where(Survey.status == SurveyStatus.ACTIVE.value, Survey.idea_id.is_not(None)).order_by(Survey.id)).all())
    threshold = get_settings().support_threshold
    return [
        InitiativeOut.model_validate(idea).model_copy(update={
            "support_count": counts.get(idea.id, 0),
            "support_threshold": threshold,
            "supported": idea.id in mine,
            "survey_id": surveys.get(idea.id),
        })
        for idea in ideas
    ]


@router.post("", response_model=InitiativeOut, status_code=201)
def create_idea(payload: InitiativeCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.district_id:
        raise HTTPException(status_code=400, detail="Choose your district before submitting an initiative")
    if not db.get(District, payload.district_id):
        raise HTTPException(status_code=404, detail="District not found")
    idea = Initiative(author_id=user.id, district_id=payload.district_id, title=payload.title, description=payload.description, photo_url=payload.photo_url, topic=payload.topic.value)
    db.add(idea)
    db.commit()
    db.refresh(idea)
    return idea


@router.put("/{idea_id}/resubmit", response_model=InitiativeOut)
def resubmit_idea(idea_id: int, payload: InitiativeCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    idea = db.get(Initiative, idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    if idea.author_id != user.id:
        raise HTTPException(status_code=403, detail="Only the author can resubmit an initiative")
    if idea.status != InitiativeStatus.REJECTED.value:
        raise HTTPException(status_code=409, detail="Only rejected initiatives can be resubmitted")
    if not db.get(District, payload.district_id):
        raise HTTPException(status_code=404, detail="District not found")
    idea.title = payload.title
    idea.description = payload.description
    idea.photo_url = payload.photo_url
    idea.topic = payload.topic.value
    idea.district_id = payload.district_id
    idea.status = InitiativeStatus.MODERATION.value
    idea.reject_reason = None
    idea.sent_at = utcnow()  # исправленную идею модератор видит сразу
    db.commit()
    db.refresh(idea)
    return idea


def own_idea(db: Session, idea_id: int, user: User) -> Initiative:
    idea = db.get(Initiative, idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    if idea.author_id != user.id:
        raise HTTPException(status_code=403, detail="Only the author can change an initiative")
    return idea


@router.put("/{idea_id}/edit", response_model=InitiativeOut)
def edit_idea(idea_id: int, payload: InitiativeCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Автор правит идею, пока её не увидел модератор (окно EDIT_WINDOW_MINUTES)."""
    idea = own_idea(db, idea_id, user)
    if not idea.editable_until:
        raise HTTPException(status_code=409, detail="The edit window has closed")
    if not db.get(District, payload.district_id):
        raise HTTPException(status_code=404, detail="District not found")
    idea.title = payload.title
    idea.description = payload.description
    idea.photo_url = payload.photo_url
    idea.topic = payload.topic.value
    idea.district_id = payload.district_id
    db.commit()
    db.refresh(idea)
    return idea


@router.post("/{idea_id}/send", response_model=InitiativeOut)
def send_idea(idea_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Автор отправляет идею модератору, не дожидаясь конца окна правки."""
    idea = own_idea(db, idea_id, user)
    if idea.status != InitiativeStatus.MODERATION.value or idea.sent_at is not None:
        raise HTTPException(status_code=409, detail="The initiative is already with the moderator")
    idea.sent_at = utcnow()
    db.commit()
    db.refresh(idea)
    return idea


@router.post("/{idea_id}/support", response_model=SupportOut)
def support_idea(idea_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    idea = db.get(Initiative, idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    if not user.district_id or user.district_id != idea.district_id:
        raise HTTPException(status_code=403, detail="Only residents of the initiative district can support it")
    if idea.status != InitiativeStatus.SUPPORT.value:
        raise HTTPException(status_code=409, detail="Initiative is not collecting support")
    db.add(Support(user_id=user.id, idea_id=idea.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already supported this initiative")
    count = db.scalar(select(func.count(Support.id)).where(Support.idea_id == idea.id)) or 0
    if count >= get_settings().support_threshold:
        idea.status = InitiativeStatus.READY_FOR_SURVEY.value
        db.commit()
    return SupportOut(idea_id=idea.id, support_count=count, status=idea.status)
