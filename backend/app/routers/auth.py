from datetime import datetime, timedelta, timezone
import re

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..config import get_settings
from ..deps import get_current_user
from ..models import District, User
from ..schemas import DistrictIn, RequestCodeIn, TokenOut, UserOut, VerifyCodeIn
from ..security import create_access_token

router = APIRouter(prefix="/api/auth", tags=["auth"])
_codes: dict[str, tuple[str, datetime]] = {}


def normalize_phone(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if digits.startswith("8") and len(digits) == 11:
        digits = "7" + digits[1:]
    if len(digits) == 10 and digits.startswith("9"):
        digits = "7" + digits
    if len(digits) != 11 or not digits.startswith("7"):
        raise HTTPException(status_code=422, detail="Phone must be a Russian number")
    return "+" + digits


@router.post("/request-code")
def request_code(payload: RequestCodeIn):
    phone = normalize_phone(payload.phone)
    _codes[phone] = ("1234", datetime.now(timezone.utc) + timedelta(minutes=10))
    return {"phone": phone, "message": "Verification code issued", "dev_code": "1234"}


@router.post("/verify-code", response_model=TokenOut)
def verify_code(payload: VerifyCodeIn, db: Session = Depends(get_db)):
    phone = normalize_phone(payload.phone)
    saved = _codes.get(phone)
    if payload.code != "1234" and (not saved or saved[0] != payload.code or saved[1] < datetime.now(timezone.utc)):
        raise HTTPException(status_code=401, detail="Invalid or expired verification code")
    user = db.scalar(select(User).where(User.phone == phone))
    if not user:
        role = "admin" if phone in {item.strip() for item in get_settings().admin_phones.split(",") if item.strip()} else "user"
        user = User(phone=phone, district_id=payload.district_id, role=role)
        db.add(user)
    elif payload.district_id is not None:
        user.district_id = payload.district_id
    db.commit()
    db.refresh(user)
    return TokenOut(access_token=create_access_token(user.id, user.role), user=UserOut.model_validate(user))


@router.post("/district", response_model=UserOut)
def set_district(payload: DistrictIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not db.get(District, payload.district_id):
        raise HTTPException(status_code=404, detail="District not found")
    user.district_id = payload.district_id
    db.commit()
    db.refresh(user)
    return user


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user
