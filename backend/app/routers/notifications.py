"""Уведомления внутри сайта: что произошло с идеями жителя, пока его не было.

Отдельной таблицы нет: уведомления — это события истории идеи (idea_events), которые сделал не сам автор.
Прочитанным считается всё, что старше users.notifications_seen_at."""
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from ..models import IdeaEvent, Initiative, User, utcnow
from ..schemas import NotificationOut, NotificationsOut

router = APIRouter(prefix="/api/notifications", tags=["notifications"])

# события, о которых сообщаем автору
KINDS = ("approved", "rejected", "revision", "support_reached", "voting_started", "voting_closed",
         "in_progress", "progress_updated", "completed", "deletion_declined", "deleted")


def mine(user: User):
    return (
        select(IdeaEvent, Initiative.title)
        .join(Initiative, Initiative.id == IdeaEvent.idea_id)
        .where(Initiative.author_id == user.id, IdeaEvent.kind.in_(KINDS),
               or_(IdeaEvent.actor_id.is_(None), IdeaEvent.actor_id != user.id))
    )


def unread_count(db: Session, user: User) -> int:
    query = mine(user).with_only_columns(func.count(IdeaEvent.id))
    if user.notifications_seen_at:
        query = query.where(IdeaEvent.created_at > user.notifications_seen_at)
    return db.scalar(query) or 0


@router.get("", response_model=NotificationsOut)
def list_notifications(limit: int = Query(default=30, ge=0, le=100), user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.execute(mine(user).order_by(IdeaEvent.created_at.desc(), IdeaEvent.id.desc()).limit(limit)).all() if limit else []
    seen = user.notifications_seen_at
    items = [NotificationOut(id=e.id, idea_id=e.idea_id, idea_title=title, kind=e.kind, comment=e.comment, created_at=e.created_at,
                             unread=not seen or e.created_at > seen) for e, title in rows]
    return NotificationsOut(unread=unread_count(db, user), items=items)


@router.post("/read", response_model=NotificationsOut)
def mark_read(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    user.notifications_seen_at = utcnow()
    db.commit()
    return NotificationsOut(unread=0, items=[])
