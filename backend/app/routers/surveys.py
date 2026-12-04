from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user, get_optional_user
from .auth import public_name
from ..models import BallotEvent, Comment, IdeaPhoto, Initiative, InitiativeStatus, CommentReport, Survey, SurveyOption, SurveyStatus, User, Vote
from ..schemas import CommentIn, CommentOut, ReportIn, ResultsOut, SurveyOut, VoteIn, VoteOut

router = APIRouter(prefix="/api", tags=["surveys"])


def survey_out(db: Session, survey: Survey, user: User | None) -> SurveyOut:
    voted = db.scalar(select(Vote.option_id).where(Vote.survey_id == survey.id, Vote.user_id == user.id)) if user else None
    total = db.scalar(select(func.count(Vote.id)).where(Vote.survey_id == survey.id)) or 0
    extra = {"voted_option_id": voted, "votes_total": total}
    idea = db.get(Initiative, survey.idea_id) if survey.idea_id else None
    if idea and idea.status != InitiativeStatus.DELETED.value:
        extra["topic"] = idea.topic
        extra["photo_url"] = db.scalar(select(IdeaPhoto.url).where(IdeaPhoto.idea_id == idea.id, IdeaPhoto.kind == "problem")
                                       .order_by(IdeaPhoto.position, IdeaPhoto.id).limit(1))
    return SurveyOut.model_validate(survey).model_copy(update=extra)


@router.get("/surveys", response_model=list[SurveyOut])
def list_surveys(status: str | None = "active", user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    # отменённые голосования и голосования по удалённым идеям жителям не показываются
    deleted = select(Initiative.id).where(Initiative.status == InitiativeStatus.DELETED.value)
    query = select(Survey).where(or_(Survey.idea_id.is_(None), Survey.idea_id.not_in(deleted))).order_by(Survey.starts_at.desc())
    if status and status != "all":
        query = query.where(Survey.status == status)
    else:
        query = query.where(Survey.status.in_((SurveyStatus.ACTIVE.value, SurveyStatus.CLOSED.value)))
    return [survey_out(db, survey, user) for survey in db.scalars(query)]


@router.get("/surveys/{survey_id}", response_model=SurveyOut)
def get_survey(survey_id: int, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    survey = db.get(Survey, survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Survey not found")
    return survey_out(db, survey, user)


MAX_COMMENTS_PER_SURVEY = 10


def comment_view(comment: Comment, user: User | None, reported: set[int] | None = None) -> CommentOut:
    # автор — имя из профиля или номер со скрытыми цифрами; полный номер видят только модераторы
    return CommentOut(id=comment.id, text=comment.text, created_at=comment.created_at, district_id=comment.user.district_id,
                      author=public_name(comment.user), mine=bool(user and user.id == comment.user_id),
                      reported=comment.id in (reported or set()))


@router.get("/surveys/{survey_id}/comments", response_model=list[CommentOut])
def list_comments(survey_id: int, limit: int = 50, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    if not db.get(Survey, survey_id):
        raise HTTPException(status_code=404, detail="Survey not found")
    query = select(Comment).where(Comment.survey_id == survey_id, Comment.hidden.is_(False)).order_by(Comment.id.desc()).limit(min(max(limit, 1), 100))
    comments = list(db.scalars(query))
    reported = set(db.scalars(select(CommentReport.comment_id).where(CommentReport.user_id == user.id))) if user else set()
    return [comment_view(c, user, reported) for c in comments]


@router.post("/comments/{comment_id}/report", status_code=201)
def report_comment(comment_id: int, payload: ReportIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    comment = db.get(Comment, comment_id)
    if not comment or comment.hidden:
        raise HTTPException(status_code=404, detail="Comment not found")
    if comment.user_id == user.id:
        raise HTTPException(status_code=400, detail="You cannot report your own comment")
    db.add(CommentReport(comment_id=comment.id, user_id=user.id, reason=payload.reason))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already reported this comment")
    return {"comment_id": comment.id, "message": "Report accepted"}


@router.post("/surveys/{survey_id}/comments", response_model=CommentOut, status_code=201)
def add_comment(survey_id: int, payload: CommentIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not db.get(Survey, survey_id):
        raise HTTPException(status_code=404, detail="Survey not found")
    text = " ".join(payload.text.split())
    if len(text) < 3:
        raise HTTPException(status_code=422, detail="Comment is too short")
    mine = db.scalar(select(func.count(Comment.id)).where(Comment.survey_id == survey_id, Comment.user_id == user.id)) or 0
    if mine >= MAX_COMMENTS_PER_SURVEY:
        raise HTTPException(status_code=429, detail="Too many comments in this survey")
    comment = Comment(survey_id=survey_id, user_id=user.id, text=text)
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return comment_view(comment, user)


# — комментарии к идеям: сбор поддержки, работа и «Было — Стало» (у голосования — свои, выше) —
IDEA_COMMENTABLE = (InitiativeStatus.SUPPORT.value, InitiativeStatus.READY_FOR_SURVEY.value,
                    InitiativeStatus.IN_PROGRESS.value, InitiativeStatus.COMPLETED.value)


def commentable_idea(db: Session, idea_id: int) -> Initiative:
    idea = db.get(Initiative, idea_id)
    if not idea or idea.status not in IDEA_COMMENTABLE:
        raise HTTPException(status_code=404, detail="Initiative not found")
    return idea


@router.get("/ideas/{idea_id}/comments", response_model=list[CommentOut])
def list_idea_comments(idea_id: int, limit: int = 50, user: User | None = Depends(get_optional_user), db: Session = Depends(get_db)):
    commentable_idea(db, idea_id)
    query = select(Comment).where(Comment.idea_id == idea_id, Comment.hidden.is_(False)).order_by(Comment.id.desc()).limit(min(max(limit, 1), 100))
    comments = list(db.scalars(query))
    reported = set(db.scalars(select(CommentReport.comment_id).where(CommentReport.user_id == user.id))) if user else set()
    return [comment_view(c, user, reported) for c in comments]


@router.post("/ideas/{idea_id}/comments", response_model=CommentOut, status_code=201)
def add_idea_comment(idea_id: int, payload: CommentIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    commentable_idea(db, idea_id)
    text = " ".join(payload.text.split())
    if len(text) < 3:
        raise HTTPException(status_code=422, detail="Comment is too short")
    mine = db.scalar(select(func.count(Comment.id)).where(Comment.idea_id == idea_id, Comment.user_id == user.id)) or 0
    if mine >= MAX_COMMENTS_PER_SURVEY:
        raise HTTPException(status_code=429, detail="Too many comments in this survey")
    comment = Comment(idea_id=idea_id, user_id=user.id, text=text)
    db.add(comment)
    db.commit()
    db.refresh(comment)
    return comment_view(comment, user)


@router.post("/vote", response_model=VoteOut, status_code=201)
def vote(payload: VoteIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    survey = db.get(Survey, payload.survey_id)
    option = db.get(SurveyOption, payload.option_id)
    if not survey or not option or option.survey_id != survey.id:
        raise HTTPException(status_code=404, detail="Survey or option not found")
    if survey.status != SurveyStatus.ACTIVE.value:
        raise HTTPException(status_code=403, detail="Survey is not active")
    now = datetime.now(timezone.utc)
    if survey.starts_at and survey.starts_at > now:
        raise HTTPException(status_code=403, detail="Survey has not started")
    if survey.ends_at and survey.ends_at < now:
        raise HTTPException(status_code=403, detail="Survey has ended")
    if survey.scope == "district" and survey.district_id != user.district_id:
        raise HTTPException(status_code=403, detail="This survey is limited to your district")
    db.add(Vote(user_id=user.id, survey_id=survey.id, option_id=option.id))
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already voted in this survey")
    db.add(BallotEvent(user_id=user.id, action="vote", survey_id=survey.id, option_id=option.id))
    db.commit()
    return VoteOut(survey_id=survey.id, option_id=option.id, message="Vote accepted")


def check_open(survey: Survey) -> None:
    if survey.status != SurveyStatus.ACTIVE.value:
        raise HTTPException(status_code=403, detail="Survey is not active")
    now = datetime.now(timezone.utc)
    if survey.ends_at and survey.ends_at < now:
        raise HTTPException(status_code=403, detail="Survey has ended")


@router.delete("/vote/{survey_id}", response_model=VoteOut)
def cancel_vote(survey_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Отменить голос можно, пока голосование идёт; затем можно проголосовать заново. Всё пишется в журнал."""
    survey = db.get(Survey, survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Survey not found")
    check_open(survey)
    vote_row = db.scalar(select(Vote).where(Vote.survey_id == survey.id, Vote.user_id == user.id))
    if not vote_row:
        raise HTTPException(status_code=404, detail="You have not voted in this survey")
    option_id = vote_row.option_id
    db.delete(vote_row)
    db.add(BallotEvent(user_id=user.id, action="unvote", survey_id=survey.id, option_id=option_id))
    db.commit()
    return VoteOut(survey_id=survey.id, option_id=option_id, message="Vote withdrawn")


@router.get("/results", response_model=ResultsOut)
def results(survey_id: int, db: Session = Depends(get_db)):
    survey = db.get(Survey, survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Survey not found")
    rows = db.execute(select(SurveyOption.id, SurveyOption.text, func.count(Vote.id)).outerjoin(Vote, Vote.option_id == SurveyOption.id).where(SurveyOption.survey_id == survey.id).group_by(SurveyOption.id).order_by(SurveyOption.id)).all()
    total = sum(row[2] for row in rows)
    return {
        "survey_id": survey.id,
        "status": survey.status,
        "total": total,
        "results": [{"option_id": row[0], "text": row[1], "votes": row[2], "percent": round(row[2] * 100 / total) if total else 0} for row in rows],
    }
