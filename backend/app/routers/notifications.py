"""Уведомления: на сайте (что произошло с идеями жителя, пока его не было) и на телефон (Web Push, app/push.py).

Отдельной таблицы нет: уведомления — это события истории идеи (idea_events), которые сделал не сам автор.
Прочитанным считается всё, что старше users.notifications_seen_at."""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import get_current_user
from .. import push
from ..models import PUSH_KINDS, IdeaEvent, Initiative, PushSubscription, User, utcnow
from ..schemas import NotificationOut, NotificationsOut, PushEndpointIn, PushStatusOut, PushSubscriptionIn

router = APIRouter(prefix="/api/notifications", tags=["notifications"])

# события, о которых сообщаем автору (на сайте и на телефон)
KINDS = PUSH_KINDS
MAX_DEVICES = 10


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


@router.get("/push", response_model=PushStatusOut)
def push_status():
    """Включены ли уведомления на телефон и открытый ключ сервера для подписки в браузере."""
    return PushStatusOut(enabled=push.enabled(), public_key=push.public_key())


@router.post("/push", response_model=PushStatusOut)
def push_subscribe(payload: PushSubscriptionIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not push.enabled():
        raise HTTPException(status_code=404, detail="Push notifications are not configured")
    if not push.allowed_endpoint(payload.endpoint):
        raise HTTPException(status_code=422, detail="Unknown push service")
    sub = db.query(PushSubscription).filter(PushSubscription.endpoint == payload.endpoint).first()
    if sub is None:
        devices = db.query(PushSubscription).filter(PushSubscription.user_id == user.id).order_by(PushSubscription.id).all()
        for old in devices[: max(0, len(devices) - MAX_DEVICES + 1)]:
            db.delete(old)
        sub = PushSubscription(endpoint=payload.endpoint)
        db.add(sub)
    sub.user_id, sub.p256dh, sub.auth, sub.lang = user.id, payload.keys.p256dh, payload.keys.auth, payload.lang
    db.commit()
    return push_status()


@router.post("/push/off", status_code=204)
def push_unsubscribe(payload: PushEndpointIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    db.query(PushSubscription).filter(PushSubscription.endpoint == payload.endpoint, PushSubscription.user_id == user.id).delete()
    db.commit()
