from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import Survey, SurveyOption, SurveyStatus, User, Vote
from ..schemas import SurveyOut, VoteIn, VoteOut

router = APIRouter(prefix="/api", tags=["surveys"])


@router.get("/surveys", response_model=list[SurveyOut])
def list_surveys(status: str | None = "active", db: Session = Depends(get_db)):
    query = select(Survey).order_by(Survey.starts_at.desc())
    if status:
        query = query.where(Survey.status == status)
    return list(db.scalars(query))


@router.post("/vote", response_model=VoteOut, status_code=201)
def vote(payload: VoteIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    survey = db.get(Survey, payload.survey_id)
    option = db.get(SurveyOption, payload.option_id)
    if not survey or not option or option.survey_id != survey.id:
        raise HTTPException(status_code=404, detail="Survey or option not found")
    if survey.status != SurveyStatus.ACTIVE.value:
        raise HTTPException(status_code=409, detail="Survey is not active")
    now = datetime.now(timezone.utc)
    if survey.starts_at and survey.starts_at > now:
        raise HTTPException(status_code=409, detail="Survey has not started")
    if survey.ends_at and survey.ends_at < now:
        raise HTTPException(status_code=409, detail="Survey has ended")
    if survey.scope == "district" and survey.district_id != user.district_id:
        raise HTTPException(status_code=403, detail="This survey is limited to your district")
    db.add(Vote(user_id=user.id, survey_id=survey.id, option_id=option.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=409, detail="You already voted in this survey")
    return VoteOut(survey_id=survey.id, option_id=option.id, message="Vote accepted")


@router.get("/results")
def results(survey_id: int, db: Session = Depends(get_db)):
    survey = db.get(Survey, survey_id)
    if not survey:
        raise HTTPException(status_code=404, detail="Survey not found")
    rows = db.execute(select(SurveyOption.id, SurveyOption.text, func.count(Vote.id)).outerjoin(Vote, Vote.option_id == SurveyOption.id).where(SurveyOption.survey_id == survey.id).group_by(SurveyOption.id)).all()
    return {"survey_id": survey.id, "status": survey.status, "results": [{"option_id": row[0], "text": row[1], "votes": row[2]} for row in rows]}
