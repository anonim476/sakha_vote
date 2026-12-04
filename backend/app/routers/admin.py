from datetime import datetime, timedelta, timezone
import re

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..deps import require_moderator
from ..ideas_common import set_photos
from ..models import add_event, BallotEvent, District, Initiative, InitiativeStatus, ModerationAction, Comment, CommentReport, Support, Survey, SurveyOption, SurveyStatus, Topic, User, UserRole, Vote, utcnow
from ..schemas import ActionOut, AdminCommentOut, AdminIdeaOut, BallotOut, BallotsOut, CommentHideIn, CloseSurveyOut, DeletionDecisionIn, InitiativeOut, ModerateIn, RevisionIn, RoleUpdateIn, StatusUpdateIn, SurveyCreate, SurveyOut, UserOut, UserPage
from .auth import masked_phone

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
        model = {"survey": Survey, "comment": Comment}.get(entry.entity_type, Initiative)
        target = db.get(model, entry.entity_id)
        title = (target.text[:80] if model is Comment else target.title) if target else ""
        # у закрытия опроса в comment лежит служебная пометка о победившем варианте
        comment = None if entry.entity_type in ("survey", "comment") else entry.comment
        result.append(ActionOut(
            id=entry.id, action=entry.action, entity_type=entry.entity_type, title=title,
            comment=comment, moderator_phone=phone, created_at=entry.created_at,
        ))
    return result


def admin_ideas(db: Session, ideas: list[Initiative]) -> list[AdminIdeaOut]:
    """Добавить к идеям то, что нужно модератору: поддержку, автора, его идеи за сутки, дубль."""
    ids = [i.id for i in ideas]
    counts = dict(db.execute(select(Support.idea_id, func.count(Support.id)).where(Support.idea_id.in_(ids)).group_by(Support.idea_id)).all())
    surveys = dict(db.execute(select(Survey.idea_id, Survey.id).where(Survey.status == SurveyStatus.ACTIVE.value, Survey.idea_id.in_(ids))).all())
    since = utcnow() - timedelta(days=1)
    today = dict(db.execute(
        select(Initiative.author_id, func.count(Initiative.id))
        .where(Initiative.author_id.in_({i.author_id for i in ideas}), Initiative.created_at >= since, Initiative.status != InitiativeStatus.DRAFT.value)
        .group_by(Initiative.author_id)
    ).all())
    dup_ids = {i.possible_duplicate_of for i in ideas if i.possible_duplicate_of}
    titles = dict(db.execute(select(Initiative.id, Initiative.title).where(Initiative.id.in_(dup_ids))).all()) if dup_ids else {}
    threshold = get_settings().support_threshold
    return [
        AdminIdeaOut.model_validate(idea).model_copy(update={
            "support_count": counts.get(idea.id, 0), "support_threshold": threshold, "survey_id": surveys.get(idea.id),
            "author_phone": idea.author.phone, "author_today": today.get(idea.author_id, 0),
            "duplicate_title": titles.get(idea.possible_duplicate_of), "deletion_reason": idea.deletion_reason,
        })
        for idea in ideas
    ]


@router.get("/moderation/queue", response_model=list[AdminIdeaOut])
def moderation_queue(_: User = Depends(require_moderator), db: Session = Depends(get_db)):
    # идея попадает к модератору после окна правки или когда автор отправил её сам
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=get_settings().edit_window_minutes)
    query = select(Initiative).where(
        Initiative.status == InitiativeStatus.MODERATION.value,
        or_(Initiative.sent_at.is_not(None), Initiative.created_at <= cutoff),
    ).order_by(Initiative.created_at)
    return admin_ideas(db, list(db.scalars(query)))


@router.get("/ideas", response_model=list[AdminIdeaOut])
def all_ideas(
    status: str = "", q: str = "", district_id: int | None = None, topic: Topic | None = None, deletion: bool = False,
    _: User = Depends(require_moderator), db: Session = Depends(get_db),
):
    """Все идеи кроме черновиков и удалённых: фильтр по статусу, округу, теме, поиск по тексту, запросы удаления."""
    query = select(Initiative).where(Initiative.status.not_in((InitiativeStatus.DRAFT.value, InitiativeStatus.DELETED.value)))
    if status:
        query = query.where(Initiative.status.in_(status.split(",")))
    if district_id:
        query = query.where(Initiative.district_id == district_id)
    if topic:
        query = query.where(Initiative.topic == topic.value)
    if deletion:
        query = query.where(Initiative.deletion_requested_at.is_not(None))
    ideas = list(db.scalars(query.order_by(Initiative.created_at.desc())))
    needle = q.strip().lower()
    if needle:
        # SQLite lower() не знает кириллицу, поэтому поиск по тексту — в Python
        ideas = [i for i in ideas if needle in f"{i.title} {i.description}".lower()]
    return admin_ideas(db, ideas)


def cancel_surveys(db: Session, moderator: User, idea: Initiative, reason: str) -> None:
    """Голосование по идее отменяется: голоса остаются в базе для проверки, но итогов нет."""
    for survey in db.scalars(select(Survey).where(Survey.idea_id == idea.id, Survey.status == SurveyStatus.ACTIVE.value)):
        survey.status = SurveyStatus.CANCELLED.value
        survey.closed_at = utcnow()
        log_action(db, moderator, "survey", survey.id, "cancel", reason)


RETURNABLE = (
    InitiativeStatus.MODERATION.value, InitiativeStatus.SUPPORT.value, InitiativeStatus.READY_FOR_SURVEY.value,
    InitiativeStatus.VOTING.value, InitiativeStatus.IN_PROGRESS.value, InitiativeStatus.COMPLETED.value,
)


@router.post("/ideas/{idea_id}/revision", response_model=AdminIdeaOut)
def return_for_revision(idea_id: int, payload: RevisionIn, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    """Вернуть автору на доработку на любом этапе. Поддержка обнуляется, идущее голосование отменяется."""
    idea = db.get(Initiative, idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    if idea.status not in RETURNABLE:
        raise HTTPException(status_code=409, detail="This initiative cannot be returned for revision")
    if idea.editable_until:
        raise HTTPException(status_code=409, detail="The author can still edit this initiative")
    reason = " ".join(payload.reason.split())
    cancel_surveys(db, moderator, idea, reason)
    removed = db.query(Support).filter(Support.idea_id == idea.id).delete()
    idea.status = InitiativeStatus.REVISION.value
    idea.reject_reason = reason
    idea.moderator_id = moderator.id
    idea.moderated_at = utcnow()
    add_event(db, idea.id, "revision", moderator.id, reason)
    log_action(db, moderator, "initiative", idea.id, "revision", reason + (f" (снято подписей: {removed})" if removed else ""))
    db.commit()
    db.refresh(idea)
    return admin_ideas(db, [idea])[0]


@router.post("/ideas/{idea_id}/deletion", response_model=AdminIdeaOut)
def decide_deletion(idea_id: int, payload: DeletionDecisionIn, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    """Решение по запросу автора удалить опубликованную идею. Отказ — с причиной, её увидит автор."""
    idea = db.get(Initiative, idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    if not idea.deletion_requested_at or idea.status == InitiativeStatus.DELETED.value:
        raise HTTPException(status_code=409, detail="There is no deletion request")
    reason = " ".join((payload.reason or "").split()) or None
    if payload.approve:
        cancel_surveys(db, moderator, idea, "deleted")
        idea.status = InitiativeStatus.DELETED.value
        add_event(db, idea.id, "deleted", moderator.id, reason)
        log_action(db, moderator, "initiative", idea.id, "delete_approved", reason)
    else:
        if not reason:
            raise HTTPException(status_code=422, detail="A reason is required to decline")
        idea.deletion_requested_at = None
        idea.deletion_reason = None
        add_event(db, idea.id, "deletion_declined", moderator.id, reason)
        log_action(db, moderator, "initiative", idea.id, "delete_declined", reason)
    db.commit()
    db.refresh(idea)
    return admin_ideas(db, [idea])[0]


REMOVABLE = (InitiativeStatus.SUPPORT.value, InitiativeStatus.READY_FOR_SURVEY.value)


@router.post("/ideas/{idea_id}/remove", response_model=AdminIdeaOut)
def remove_idea(idea_id: int, payload: RevisionIn, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    """Удалить идею на сборе поддержки (нарушение правил, дубль и т. п.): исчезает с сайта, автор видит причину.
    Запись остаётся в базе для проверки, поддержка не удаляется."""
    idea = db.get(Initiative, idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    if idea.status not in REMOVABLE:
        raise HTTPException(status_code=409, detail="Only initiatives collecting support can be removed")
    reason = " ".join(payload.reason.split())
    idea.status = InitiativeStatus.DELETED.value
    add_event(db, idea.id, "removed", moderator.id, reason)
    log_action(db, moderator, "initiative", idea.id, "remove", reason)
    db.commit()
    db.refresh(idea)
    return admin_ideas(db, [idea])[0]


@router.get("/surveys/{survey_id}/ballots", response_model=BallotsOut)
def survey_ballots(survey_id: int, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    """Голоса по аккаунтам: номер со скрытыми цифрами, округ, вариант и время; отменённые отдельно. Просмотр пишется в журнал."""
    survey = db.get(Survey, survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Survey not found")
    options = {o.id: o.text for o in survey.options}

    def row(user: User, option_id: int | None, at: datetime) -> BallotOut:
        return BallotOut(voter=masked_phone(user.phone), district=user.district.name if user.district else None, option=options.get(option_id), created_at=at)

    active = [row(user, vote.option_id, vote.created_at) for vote, user in db.execute(
        select(Vote, User).join(User, User.id == Vote.user_id).where(Vote.survey_id == survey.id).order_by(Vote.created_at))]
    cancelled = [row(user, event.option_id, event.created_at) for event, user in db.execute(
        select(BallotEvent, User).join(User, User.id == BallotEvent.user_id)
        .where(BallotEvent.survey_id == survey.id, BallotEvent.action == "unvote").order_by(BallotEvent.created_at))]
    log_action(db, moderator, "survey", survey.id, "view_ballots")
    db.commit()
    return BallotsOut(survey_id=survey.id, active=active, cancelled=cancelled)


def comment_out(comment: Comment, db: Session) -> AdminCommentOut:
    reasons = dict(db.execute(select(CommentReport.reason, func.count(CommentReport.id)).where(CommentReport.comment_id == comment.id).group_by(CommentReport.reason)).all())
    title = comment.survey.title if comment.survey else comment.idea.title if comment.idea else ""
    return AdminCommentOut(id=comment.id, text=comment.text, created_at=comment.created_at, survey_id=comment.survey_id,
                           idea_id=comment.idea_id, survey_title=title, author_phone=comment.user.phone, author_name=comment.user.display_name,
                           hidden=comment.hidden, reports=sum(reasons.values()), reasons=reasons)


@router.get("/comments", response_model=list[AdminCommentOut])
def list_comments(limit: int = Query(default=50, ge=1, le=200), _: User = Depends(require_moderator), db: Session = Depends(get_db)):
    """Сначала видимые комментарии с жалобами, затем остальные, свежие первыми."""
    reported = set(db.scalars(select(CommentReport.comment_id)))
    flagged = [c for c in db.scalars(select(Comment).where(Comment.id.in_(reported), Comment.hidden.is_(False)).order_by(Comment.id.desc()))]
    rest = [c for c in db.scalars(select(Comment).order_by(Comment.id.desc()).limit(limit)) if c not in flagged]
    return [comment_out(c, db) for c in (flagged + rest)[: max(limit, len(flagged))]]


@router.post("/comments/{comment_id}/dismiss", response_model=AdminCommentOut)
def dismiss_reports(comment_id: int, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    """Жалобы признаны необоснованными: они удаляются, комментарий остаётся."""
    comment = db.get(Comment, comment_id)
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    for report in db.scalars(select(CommentReport).where(CommentReport.comment_id == comment.id)):
        db.delete(report)
    log_action(db, moderator, "comment", comment.id, "dismiss_reports")
    db.commit()
    return comment_out(comment, db)


@router.patch("/comments/{comment_id}", response_model=AdminCommentOut)
def hide_comment(comment_id: int, payload: CommentHideIn, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    comment = db.get(Comment, comment_id)
    if not comment:
        raise HTTPException(status_code=404, detail="Comment not found")
    comment.hidden = payload.hidden
    log_action(db, moderator, "comment", comment.id, "hide_comment" if payload.hidden else "restore_comment")
    db.commit()
    return comment_out(comment, db)


@router.post("/ideas/{idea_id}/moderate", response_model=InitiativeOut)
def moderate_idea(idea_id: int, payload: ModerateIn, moderator: User = Depends(require_moderator), db: Session = Depends(get_db)):
    idea = db.get(Initiative, idea_id)
    if not idea:
        raise HTTPException(status_code=404, detail="Initiative not found")
    if idea.status != InitiativeStatus.MODERATION.value:
        raise HTTPException(status_code=409, detail="Only initiatives in moderation can be decided")
    if idea.editable_until:
        raise HTTPException(status_code=409, detail="The author can still edit this initiative")
    if payload.decision == "reject" and not payload.reason:
        raise HTTPException(status_code=422, detail="Rejection reason is required")
    idea.moderator_id = moderator.id
    idea.moderated_at = datetime.now(timezone.utc)
    idea.status = InitiativeStatus.SUPPORT.value if payload.decision == "approve" else InitiativeStatus.REJECTED.value
    idea.reject_reason = payload.reason if payload.decision == "reject" else None
    if payload.topic:
        idea.topic = payload.topic.value
    add_event(db, idea.id, "approved" if payload.decision == "approve" else "rejected", moderator.id, payload.reason)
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
        add_event(db, idea.id, "voting_started", moderator.id, payload.title)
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
            won = db.get(SurveyOption, winner).text if winner else None
            add_event(db, idea.id, "voting_closed", moderator.id, won)
            add_event(db, idea.id, "in_progress", moderator.id)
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
    data = payload.model_dump(exclude_unset=True)
    result_photos = data.pop("result_photos", None)
    if result_photos is None and "result_photo_url" in data:
        result_photos = [data["result_photo_url"]] if data["result_photo_url"] else []
    data.pop("result_photo_url", None)
    has_photo = bool(result_photos) if result_photos is not None else any(p.kind == "result" for p in idea.photos)
    if payload.status == InitiativeStatus.COMPLETED.value and not has_photo:
        raise HTTPException(status_code=422, detail="result_photo_url is required for completion")
    before = idea.status
    for field, value in data.items():
        setattr(idea, field, value)
    if result_photos is not None:
        set_photos(db, idea, "result", result_photos)
    kind = payload.status if before != payload.status else "progress_updated"
    add_event(db, idea.id, kind, moderator.id, payload.result_comment)
    log_action(db, moderator, "initiative", idea.id, payload.status, payload.result_comment)
    db.commit()
    db.refresh(idea)
    return idea
