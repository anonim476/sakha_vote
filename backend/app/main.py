from contextlib import asynccontextmanager
import json
import mimetypes
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import http_exception_handler
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy import select

from .config import get_settings
from .database import Base, SessionLocal, engine, upgrade_schema
from .demo import seed_demo
from .models import District
# манифест приложения (PWA): в Windows этот тип может быть неизвестен
mimetypes.add_type("application/manifest+json", ".webmanifest")

from .routers import admin, auth, districts, ideas, notifications, surveys, translations, uploads

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures"
FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"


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
    upgrade_schema()
    seed_districts()
    settings = get_settings()
    if settings.debug and settings.demo_data:
        with SessionLocal() as db:
            seed_demo(db)
    yield


app = FastAPI(title="Голос горожанина API", version="0.1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=False, allow_methods=["*"], allow_headers=["*"])
app.include_router(auth.router)
app.include_router(districts.router)
app.include_router(ideas.router)
app.include_router(surveys.router)
app.include_router(admin.router)
app.include_router(uploads.router)
app.include_router(notifications.router)
app.include_router(translations.router)


@app.middleware("http")
async def revalidate_static(request: Request, call_next):
    """Страницы и скрипты не кэшируются без проверки: после обновления браузер получает свежую версию."""
    response = await call_next(request)
    if not request.url.path.startswith("/api"):
        response.headers.setdefault("Cache-Control", "no-cache")
    else:
        # данные меняются после каждого голоса и поддержки: браузер не должен показывать сохранённую копию
        response.headers.setdefault("Cache-Control", "no-store")
    return response


API_PREFIXES = ("/api", "/docs", "/redoc", "/openapi.json", "/health")


def is_api(request: Request) -> bool:
    # внутри смонтированных статических файлов путь приходит без начального слеша
    return ("/" + request.url.path.lstrip("/")).startswith(API_PREFIXES)


def error_page(status: int) -> HTMLResponse:
    page = FRONTEND_DIR / f"{status}.html"
    if page.is_file():
        return HTMLResponse(page.read_text(encoding="utf-8"), status_code=status)
    return HTMLResponse(f"Error {status}", status_code=status)


@app.exception_handler(StarletteHTTPException)
async def not_found_page(request: Request, exc: StarletteHTTPException):
    """Для адресов сайта вместо JSON показываем страницу в стиле сайта; ответы API остаются JSON."""
    if exc.status_code == 404 and not is_api(request):
        return error_page(404)
    return await http_exception_handler(request, exc)


@app.exception_handler(Exception)
async def server_error_page(request: Request, exc: Exception):
    if is_api(request):
        return JSONResponse({"detail": "Internal Server Error"}, status_code=500)
    return error_page(500)


@app.get("/health")
def health():
    return {"status": "ok", "service": "sakha-vote-backend"}


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
async def api_not_found(path: str):
    """Неизвестный адрес API отвечает JSON, а не страницей сайта (её отдают статические файлы)."""
    raise StarletteHTTPException(status_code=404, detail="Not Found")


# Загруженные фото: имена случайные, файлы не меняются.
app.mount("/uploads", StaticFiles(directory=uploads.upload_dir()), name="uploads")

# Подключается последним, чтобы не перекрывать /api, /docs и /health.
if FRONTEND_DIR.is_dir():
    app.mount("/", StaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
