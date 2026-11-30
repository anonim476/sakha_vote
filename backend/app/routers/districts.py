import json
from pathlib import Path

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import District
from ..schemas import DistrictOut

router = APIRouter(prefix="/api/districts", tags=["districts"])
FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "data_Yakutsk.json"


def district_group(name: str) -> str:
    if name.startswith("Микрорайон"):
        return "micro"
    if name.startswith("Село"):
        return "villages"
    if name.endswith("наслег"):
        return "nasleg"
    return "cities"


@router.get("", response_model=list[DistrictOut])
def list_districts(db: Session = Depends(get_db)):
    items = json.loads(FIXTURE.read_text(encoding="utf-8"))["districts"]
    codes = {item["label"]: item["value"] for item in items}
    return [
        DistrictOut(id=row.id, code=codes.get(row.name, str(row.id)), name=row.name, group=district_group(row.name))
        for row in db.scalars(select(District).order_by(District.id))
    ]
