from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Initiative, InitiativeStatus
from ..schemas import InitiativeOut

router = APIRouter(prefix="/api/ideas", tags=["ideas"])

# Подача идей, поддержка и модерация — следующий этап (B.5–B.9).
PUBLIC_STATUSES = (
    InitiativeStatus.SUPPORT.value,
    InitiativeStatus.READY_FOR_SURVEY.value,
    InitiativeStatus.VOTING.value,
    InitiativeStatus.IN_PROGRESS.value,
    InitiativeStatus.COMPLETED.value,
)


@router.get("", response_model=list[InitiativeOut])
def list_ideas(db: Session = Depends(get_db)):
    query = select(Initiative).where(Initiative.status.in_(PUBLIC_STATUSES)).order_by(Initiative.created_at.desc())
    return list(db.scalars(query))
