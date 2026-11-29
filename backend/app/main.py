from contextlib import asynccontextmanager
import json
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import select

from .database import Base, SessionLocal, engine
from .models import District
from .routers import admin, auth, ideas, surveys

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"


def district_labels() -> list[str]:
    source = FIXTURES_DIR / "data_Yakutsk.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    return [item["label"] for item in payload["districts"]]


def seed_districts() -> None:
    with SessionLocal() as db:
        if db.scalar(select(District.id).limit(1)) is None:
            db.add_all([District(name=name) for name in district_labels()])
            db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(bind=engine)
    seed_districts()
    yield


app = FastAPI(title="Голос горожанина API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
app.include_router(auth.router)
app.include_router(ideas.router)
app.include_router(surveys.router)
app.include_router(admin.router)


@app.get("/health")
def health():
    return {"status": "ok", "service": "sakha-vote-backend"}
