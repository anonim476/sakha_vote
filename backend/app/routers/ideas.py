from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..database import get_db
from ..deps import get_current_user, get_optional_user
from ..models import BallotEvent, Comment, District, IdeaEvent, Initiative, InitiativeStatus, Support, Survey, SurveyStatus, Topic, User, add_event, utcnow
from ..ideas_common import find_duplicate, set_photos
from ..schemas import DeletionRequestIn, EventOut, InitiativeCreate, InitiativeDetail, InitiativeOut, SupportOut
from .auth import public_name

router = APIRouter(prefix="/api/ideas", tags=["ideas"])


MAX_DRAFTS = 20

PUBLIC_STATUSES = (
    InitiativeStatus.SUPPORT.value,
    InitiativeStatus.READY_FOR_SURVEY.value,
    InitiativeStatus.VOTING.value,
    InitiativeStatus.IN_PROGRESS.value,
    InitiativeStatus.COMPLETED.value,
)


@router.get("", response_model=list[InitiativeOut])
def list_ideas(status: str | None = None, district_id: int | None = None, topic: Topic | None = None, mine: bool = False, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    # На модерации и отклонённые видит только автор; модераторы работают через /api/admin.
    visible = Initiative.status.in_(PUBLIC_STATUSES)
    if user:
        visible = or_(visible, (Initiative.author_id == user.id) & (Initiative.status != InitiativeStatus.DELETED.value))
    query = select(Initiative).options(selectinload(Initiative.photos)).where(visible).order_by(Initiative.created_at.desc())
    if status:
        query = query.where(Initiative.status == status)
    if district_id:
        query = query.where(Initiative.district_id == district_id)
    if topic:
        query = query.where(Initiative.topic == topic.value)
    if mine:
        if not user:
            raise HTTPException(status_code=401, detail="Bearer token is required")
        query = query.where(Initiative.author_id == user.id)
    ideas = list(db.scalars(query))
    counts = dict(db.execute(select(Support.idea_id, func.count(Support.id)).group_by(Support.idea_id)).all())
    mine = set(db.scalars(select(Support.idea_id).where(Support.user_id == user.id))) if user else set()
    surveys = dict(db.execute(select(Survey.idea_id, Survey.id).where(Survey.status == SurveyStatus.ACTIVE.value, Survey.idea_id.is_not(None)).order_by(Survey.id)).all())
    comments = dict(db.execute(select(Comment.idea_id, func.count(Comment.id)).where(Comment.idea_id.is_not(None), Comment.hidden.is_(False)).group_by(Comment.idea_id)).all())
    threshold = get_settings().support_threshold
    return [
        InitiativeOut.model_validate(idea).model_copy(update={
            "support_count": counts.get(idea.id, 0),
            "support_threshold": threshold,
            "supported": idea.id in mine,
            "survey_id": surveys.get(idea.id),
            "comment_count": comments.get(idea.id, 0),
        })
        for idea in ideas
    ]


@router.post("", response_model=InitiativeOut, status_code=201)
def create_idea(payload: InitiativeCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not user.district_id:
        raise HTTPException(status_code=400, detail="Choose your district before submitting an initiative")
    if not db.get(District, payload.district_id):
        raise HTTPException(status_code=404, detail="District not found")
    if payload.draft:
        drafts = db.scalar(select(func.count(Initiative.id)).where(Initiative.author_id == user.id, Initiative.status == InitiativeStatus.DRAFT.value)) or 0
        if drafts >= MAX_DRAFTS:
            raise HTTPException(status_code=429, detail=f"No more than {MAX_DRAFTS} drafts")
    else:
        check_limits(db, user)
    status = InitiativeStatus.DRAFT.value if payload.draft else InitiativeStatus.MODERATION.value
    idea = Initiative(author_id=user.id, district_id=payload.district_id, title=payload.title, description=payload.description, topic=payload.topic.value, status=status, lat=payload.lat, lon=payload.lon)
    db.add(idea)
    set_photos(db, idea, "problem", photo_list(payload))
    db.flush()
    if not payload.draft:
        idea.possible_duplicate_of = find_duplicate(db, idea)
    add_event(db, idea.id, "created", user.id)
    db.commit()
    db.refresh(idea)
    return idea


def photo_list(payload: InitiativeCreate) -> list[str]:
    if payload.photos is not None:
        urls = payload.photos
    else:
        urls = [payload.photo_url] if payload.photo_url else []
    if len(urls) > get_settings().max_photos:
        raise HTTPException(status_code=422, detail="Too many photos")
    return urls


def check_limits(db: Session, user: User) -> None:
    """Не больше N новых идей в сутки и M одновременно на проверке: модератора не завалить спамом."""
    settings = get_settings()
    since = utcnow() - timedelta(days=1)
    mine = select(func.count(Initiative.id)).where(Initiative.author_id == user.id)
    today = db.scalar(mine.where(Initiative.created_at >= since, Initiative.status != InitiativeStatus.DRAFT.value)) or 0
    if today >= settings.max_ideas_per_day:
        raise HTTPException(status_code=429, detail=f"No more than {settings.max_ideas_per_day} new initiatives per day")
    pending = db.scalar(mine.where(Initiative.status == InitiativeStatus.MODERATION.value)) or 0
    if pending >= settings.max_ideas_pending:
        raise HTTPException(status_code=429, detail=f"No more than {settings.max_ideas_pending} initiatives can wait for moderation at once")


@router.get("/{idea_id}", response_model=InitiativeDetail)
def get_idea(idea_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    """Полная карточка идеи с историей. Черновики и идеи на проверке видит только автор и модераторы."""
    idea = db.get(Initiative, idea_id)
    staff = bool(user and user.role in ("moderator", "admin"))
    own = bool(user and idea and idea.author_id == user.id)
    if not idea or idea.status == InitiativeStatus.DELETED.value or (idea.status not in PUBLIC_STATUSES and not own and not staff):
        raise HTTPException(status_code=404, detail="Initiative not found")
    count = db.scalar(select(func.count(Support.id)).where(Support.idea_id == idea.id)) or 0
    supported = bool(user and db.scalar(select(Support.id).where(Support.idea_id == idea.id, Support.user_id == user.id)))
    survey_id = db.scalar(select(Survey.id).where(Survey.idea_id == idea.id).order_by(Survey.id.desc()))
    events = list(db.scalars(select(IdeaEvent).where(IdeaEvent.idea_id == idea.id).order_by(IdeaEvent.created_at, IdeaEvent.id)))
    if not own and not staff:
        # причины отказа и служебные пометки видны только автору и модераторам
        events = [e for e in events if e.kind not in ("rejected", "revision", "deletion_requested", "deletion_declined")]
    base = InitiativeOut.model_validate(idea).model_dump()
    base.update(support_count=count, support_threshold=get_settings().support_threshold, supported=supported, survey_id=survey_id)
    return InitiativeDetail(**base, author_name=public_name(idea.author), events=[EventOut.model_validate(e) for e in events])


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
    set_photos(db, idea, "problem", photo_list(payload))
    idea.topic = payload.topic.value
    idea.district_id = payload.district_id
    idea.lat, idea.lon = payload.lat, payload.lon
    idea.possible_duplicate_of = find_duplicate(db, idea)
    add_event(db, idea.id, "resubmitted", user.id)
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


FULL_EDIT = (InitiativeStatus.DRAFT.value, InitiativeStatus.REVISION.value)
REMODERATE = (InitiativeStatus.SUPPORT.value, InitiativeStatus.READY_FOR_SURVEY.value)
PHOTOS_ONLY = (InitiativeStatus.VOTING.value, InitiativeStatus.IN_PROGRESS.value, InitiativeStatus.COMPLETED.value)
LOCATION_LOCKED = (InitiativeStatus.IN_PROGRESS.value, InitiativeStatus.COMPLETED.value)


@router.put("/{idea_id}/edit", response_model=InitiativeOut)
def edit_idea(idea_id: int, payload: InitiativeCreate, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Правка автором. Черновик, доработка и первые 30 минут на проверке — любые поля.
    Сбор поддержки — текст, округ и тема возвращают идею на проверку и обнуляют поддержку; фото меняются свободно.
    После начала голосования — только фото. Место на карте — свободно до начала работ."""
    idea = own_idea(db, idea_id, user)
    if not db.get(District, payload.district_id):
        raise HTTPException(status_code=404, detail="District not found")
    changed = (payload.title, payload.description, payload.district_id, payload.topic.value) != (idea.title, idea.description, idea.district_id, idea.topic)
    photos = photo_list(payload)
    # место на карте автор поправляет без повторной проверки, но только до начала работ
    moved = (payload.lat, payload.lon) != (idea.lat, idea.lon)
    photos_changed = photos != [p.url for p in idea.photos if p.kind == "problem"]
    if moved and idea.status in LOCATION_LOCKED:
        raise HTTPException(status_code=409, detail="The place can be changed only before work starts")
    if idea.status in FULL_EDIT or idea.editable_until:
        mode = "full"
    elif idea.status in REMODERATE:
        mode = "remoderate" if changed else "photos"
    elif idea.status in PHOTOS_ONLY:
        if changed:
            raise HTTPException(status_code=409, detail="Only photos can be changed after voting has started")
        mode = "photos"
    elif moved and not changed and not photos_changed and idea.status == InitiativeStatus.MODERATION.value:
        mode = "location"  # идея уже у модератора: поправить можно только место
    else:
        raise HTTPException(status_code=409, detail="This initiative cannot be edited now")
    set_photos(db, idea, "problem", photos)
    if moved:
        idea.lat, idea.lon = payload.lat, payload.lon
        if mode != "full":
            add_event(db, idea.id, "location_updated", user.id)
    if mode in ("full", "remoderate"):
        idea.title, idea.description, idea.district_id, idea.topic = payload.title, payload.description, payload.district_id, payload.topic.value
        if idea.status != InitiativeStatus.DRAFT.value:
            idea.possible_duplicate_of = find_duplicate(db, idea)
    if mode == "remoderate":
        # соседи поддерживали прежний текст: подписи снимаются, идея снова проходит проверку
        removed = db.query(Support).filter(Support.idea_id == idea.id).delete()
        idea.status = InitiativeStatus.MODERATION.value
        idea.sent_at = utcnow()
        add_event(db, idea.id, "edited_remoderation", user.id, str(removed))
    elif mode == "photos" and photos_changed:
        add_event(db, idea.id, "photos_updated", user.id)
    db.commit()
    db.refresh(idea)
    return idea


@router.post("/{idea_id}/submit", response_model=InitiativeOut)
def submit_idea(idea_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Отправить на проверку черновик или идею после доработки."""
    idea = own_idea(db, idea_id, user)
    if idea.status not in FULL_EDIT:
        raise HTTPException(status_code=409, detail="Only drafts and initiatives returned for revision can be submitted")
    check_limits(db, user)
    revision = idea.status == InitiativeStatus.REVISION.value
    idea.status = InitiativeStatus.MODERATION.value
    # после доработки модератор видит идею сразу; новый черновик получает обычное окно правки
    idea.sent_at = utcnow() if revision else None
    if not revision:
        idea.created_at = utcnow()
    idea.reject_reason = None
    idea.possible_duplicate_of = find_duplicate(db, idea)
    add_event(db, idea.id, "resubmitted" if revision else "sent", user.id)
    db.commit()
    db.refresh(idea)
    return idea


DELETABLE = (InitiativeStatus.DRAFT.value, InitiativeStatus.MODERATION.value, InitiativeStatus.REJECTED.value, InitiativeStatus.REVISION.value)


@router.delete("/{idea_id}", status_code=204)
def delete_idea(idea_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Автор удаляет идею, которую ещё не видели соседи. Опубликованную — только через запрос модератору."""
    idea = own_idea(db, idea_id, user)
    if idea.status not in DELETABLE:
        raise HTTPException(status_code=409, detail="A published initiative can be deleted only by a moderator; send a deletion request")
    idea.status = InitiativeStatus.DELETED.value
    add_event(db, idea.id, "deleted", user.id)
    db.commit()


@router.post("/{idea_id}/deletion-request", response_model=InitiativeOut)
def request_deletion(idea_id: int, payload: DeletionRequestIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    idea = own_idea(db, idea_id, user)
    if idea.status in DELETABLE or idea.status == InitiativeStatus.DELETED.value:
        raise HTTPException(status_code=409, detail="This initiative can be deleted directly")
    if idea.deletion_requested_at:
        raise HTTPException(status_code=409, detail="Deletion has already been requested")
    idea.deletion_requested_at = utcnow()
    idea.deletion_reason = " ".join(payload.reason.split())
    add_event(db, idea.id, "deletion_requested", user.id, idea.deletion_reason)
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
    add_event(db, idea.id, "sent", user.id)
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
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already supported this initiative")
    db.add(BallotEvent(user_id=user.id, action="support", idea_id=idea.id))
    db.commit()
    count = db.scalar(select(func.count(Support.id)).where(Support.idea_id == idea.id)) or 0
    if count >= get_settings().support_threshold:
        idea.status = InitiativeStatus.READY_FOR_SURVEY.value
        add_event(db, idea.id, "support_reached", comment=str(count))
        db.commit()
    return SupportOut(idea_id=idea.id, support_count=count, status=idea.status)


@router.delete("/{idea_id}/support", response_model=SupportOut)
def cancel_support(idea_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Отменить свою поддержку можно, пока идея собирает подписи."""
    idea = db.get(Initiative, idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    support = db.scalar(select(Support).where(Support.idea_id == idea.id, Support.user_id == user.id))
    if not support:
        raise HTTPException(status_code=404, detail="You have not supported this initiative")
    if idea.status != InitiativeStatus.SUPPORT.value:
        raise HTTPException(status_code=409, detail="Support can be withdrawn only while the initiative collects support")
    db.delete(support)
    db.add(BallotEvent(user_id=user.id, action="unsupport", idea_id=idea.id))
    db.commit()
    count = db.scalar(select(func.count(Support.id)).where(Support.idea_id == idea.id)) or 0
    return SupportOut(idea_id=idea.id, support_count=count, status=idea.status)
