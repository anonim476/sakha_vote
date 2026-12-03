from datetime import datetime, timedelta, timezone
import logging
import re
import secrets

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..config import get_settings
from ..deps import get_current_user
from ..models import Comment, District, Initiative, InitiativeStatus, Support, User, UserRole, Vote, add_event, utcnow, PushSubscription
from ..schemas import DistrictIn, ProfileIn, RequestCodeIn, TokenOut, UserOut, VerifyCodeIn
from ..security import create_access_token

router = APIRouter(prefix="/api/auth", tags=["auth"])
logger = logging.getLogger("uvicorn.error")
MAX_ATTEMPTS = 5
LOCK_MINUTES = 15
# phone -> (неудачные попытки подряд, до какого момента номер заблокирован); не сбрасывается новым запросом кода
_failures: dict[str, tuple[int, datetime | None]] = {}
# phone -> (код, срок действия, оставшиеся попытки)
_codes: dict[str, tuple[str, datetime, int]] = {}


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("8") and len(digits) == 11:
        digits = "7" + digits[1:]
    if len(digits) == 10 and digits.startswith("9"):
        digits = "7" + digits
    if len(digits) != 11 or not digits.startswith("7"):
        raise HTTPException(status_code=422, detail="Phone must be a Russian number")
    return "+" + digits


def admin_phones() -> set[str]:
    return {item.strip() for item in get_settings().admin_phones.split(",") if item.strip()}


def check_not_locked(phone: str) -> None:
    fails, until = _failures.get(phone, (0, None))
    if until and until > datetime.now(timezone.utc):
        raise HTTPException(status_code=429, detail="Too many wrong codes, try again later")
    if until:
        _failures.pop(phone, None)


def register_failure(phone: str) -> None:
    fails = _failures.get(phone, (0, None))[0] + 1
    if fails >= MAX_ATTEMPTS:
        _failures[phone] = (0, datetime.now(timezone.utc) + timedelta(minutes=LOCK_MINUTES))
        _codes.pop(phone, None)
    else:
        _failures[phone] = (fails, None)


def require_district(db: Session, district_id: int) -> None:
    if not db.get(District, district_id):
        raise HTTPException(status_code=404, detail="District not found")


@router.post("/request-code")
def request_code(payload: RequestCodeIn, db: Session = Depends(get_db)):
    settings = get_settings()
    phone = normalize_phone(payload.phone)
    check_not_locked(phone)
    user = db.scalar(select(User).where(User.phone == phone))
    is_staff = user.role != UserRole.USER.value if user else phone in admin_phones()
    use_staff_code = bool(is_staff and settings.staff_code)
    if use_staff_code:
        code = settings.staff_code
    elif settings.debug:
        code = settings.demo_code
    else:
        code = f"{secrets.randbelow(10000):04d}"
        # SMS-провайдер ещё не подключён: код виден только в логе сервера.
        logger.warning("Verification code for %s: %s", phone, code)
    _codes[phone] = (code, datetime.now(timezone.utc) + timedelta(minutes=10), MAX_ATTEMPTS)
    response = {"phone": phone, "message": "Verification code issued"}
    if settings.debug and not use_staff_code:
        response["dev_code"] = code
    return response


@router.post("/verify-code", response_model=TokenOut)
def verify_code(payload: VerifyCodeIn, db: Session = Depends(get_db)):
    phone = normalize_phone(payload.phone)
    check_not_locked(phone)
    invalid = HTTPException(status_code=401, detail="Invalid or expired verification code")
    saved = _codes.get(phone)
    if not saved or saved[1] < datetime.now(timezone.utc):
        _codes.pop(phone, None)
        raise invalid
    code, expires, attempts = saved
    if not secrets.compare_digest(payload.code.encode(), code.encode()):
        register_failure(phone)
        if attempts <= 1:
            _codes.pop(phone, None)
        else:
            _codes[phone] = (code, expires, attempts - 1)
        raise invalid
    user = db.scalar(select(User).where(User.phone == phone))
    # Округ при входе задаётся только тем, у кого его ещё нет; смена — через /district.
    new_district = payload.district_id if not user or user.district_id is None else None
    if new_district is not None:
        require_district(db, new_district)
    if not user:
        if not payload.adult:
            raise HTTPException(status_code=422, detail="Confirm that you are at least 18 years old")
        if not payload.consent:
            raise HTTPException(status_code=422, detail="Consent to personal data processing is required")
        role = UserRole.ADMIN.value if phone in admin_phones() else UserRole.USER.value
        user = User(phone=phone, district_id=new_district, role=role, district_changed_at=utcnow() if new_district else None,
                    adult_confirmed_at=utcnow(), consent_at=utcnow())
        db.add(user)
    elif new_district is not None:
        user.district_id = new_district
        user.district_changed_at = utcnow()
    if payload.consent and not user.consent_at:
        # жители, зарегистрированные до появления согласия, дают его при следующем входе
        user.consent_at = utcnow()
    db.commit()
    db.refresh(user)
    _codes.pop(phone, None)
    _failures.pop(phone, None)
    return TokenOut(access_token=create_access_token(user.id, user.role), user=UserOut.model_validate(user))


@router.post("/district", response_model=UserOut)
def set_district(payload: DistrictIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    require_district(db, payload.district_id)
    if payload.district_id == user.district_id:
        return user
    locked = user.district_locked_until
    if locked:
        raise HTTPException(status_code=409, detail=f"District can be changed after {locked:%d.%m.%Y}")
    user.district_id = payload.district_id
    user.district_changed_at = utcnow()
    db.commit()
    db.refresh(user)
    return user


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


def public_name(user: User) -> str:
    """Как показывать автора другим жителям: имя из профиля или номер со скрытыми цифрами."""
    if not user.is_active:
        return DELETED_NAME
    return user.display_name or masked_phone(user.phone)


DELETED_NAME = "Житель удалил аккаунт"


def masked_phone(phone: str) -> str:
    if not phone.startswith("+7"):
        return DELETED_NAME
    digits = phone[2:]
    return f"+7 {digits[:3]} ***-**-{digits[-2:]}"


@router.patch("/me", response_model=UserOut)
def update_profile(payload: ProfileIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    name = " ".join((payload.display_name or "").split())
    if name and (len(name) < 2 or not re.fullmatch(r"[A-Za-zА-Яа-яЁёҔҕҤҥӨөҺһҮү .\-]+", name)):
        raise HTTPException(status_code=422, detail="Name may contain letters, spaces and hyphens, 2-40 characters")
    user.display_name = name or None
    db.commit()
    db.refresh(user)
    return user


@router.get("/me/export")
def export_my_data(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Все данные жителя одним файлом: право субъекта на доступ к своим данным (ст. 14 152-ФЗ)."""
    ideas = db.scalars(select(Initiative).where(Initiative.author_id == user.id).order_by(Initiative.id))
    comments = db.scalars(select(Comment).where(Comment.user_id == user.id).order_by(Comment.id))
    votes = db.scalars(select(Vote).where(Vote.user_id == user.id).order_by(Vote.id))
    supports = db.scalars(select(Support).where(Support.user_id == user.id).order_by(Support.id))
    iso = lambda d: d.isoformat() if d else None  # noqa: E731
    return {
        "exported_at": iso(utcnow()),
        "account": {
            "phone": user.phone, "display_name": user.display_name, "district": user.district.name if user.district else None,
            "role": user.role, "registered_at": iso(user.created_at), "adult_confirmed_at": iso(user.adult_confirmed_at), "consent_at": iso(user.consent_at),
        },
        "ideas": [{"id": i.id, "title": i.title, "description": i.description, "status": i.status, "created_at": iso(i.created_at),
                   "photos": [p.url for p in i.photos], "lat": i.lat, "lon": i.lon} for i in ideas],
        "comments": [{"id": c.id, "survey_id": c.survey_id, "text": c.text, "hidden": c.hidden, "created_at": iso(c.created_at)} for c in comments],
        "votes": [{"survey_id": v.survey_id, "option_id": v.option_id, "created_at": iso(v.created_at)} for v in votes],
        "supports": [{"idea_id": s.idea_id, "created_at": iso(s.created_at)} for s in supports],
    }


UNPUBLISHED = (InitiativeStatus.DRAFT.value, InitiativeStatus.MODERATION.value, InitiativeStatus.REVISION.value, InitiativeStatus.REJECTED.value)


@router.delete("/me", status_code=204)
def delete_account(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Удалить аккаунт: номер и имя стираются, неопубликованные идеи удаляются.
    Опубликованные идеи, голоса и комментарии остаются обезличенными — от них зависят итоги голосований."""
    for idea in db.scalars(select(Initiative).where(Initiative.author_id == user.id, Initiative.status.in_(UNPUBLISHED))):
        idea.status = InitiativeStatus.DELETED.value
        add_event(db, idea.id, "deleted", user.id)
    # подписки на уведомления — это адреса браузеров жителя: удаляем сразу
    db.query(PushSubscription).filter(PushSubscription.user_id == user.id).delete()
    user.phone = f"deleted:{user.id}"
    user.display_name = None
    user.district_id = None
    user.role = UserRole.USER.value
    user.is_active = False
    db.commit()
    return Response(status_code=204)

