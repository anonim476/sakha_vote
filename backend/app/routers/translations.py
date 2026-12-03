"""Машинный перевод опубликованных идей и голосований между русским и языком саха через Яндекс Переводчик.

Ключ хранится только на сервере (YANDEX_CLOUD_API_KEY), браузер его не видит. Переводы кэшируются в базе:
одну идею переводим один раз и заново — только если автор изменил текст. Текст, который уже на нужном языке,
в Яндекс не отправляется (саха узнаём по буквам ҕ ҥ ө һ ү), чтобы не платить за лишние символы.
"""
import hashlib
import logging

import httpx
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..config import get_settings
from ..database import get_db
from ..models import Initiative, IdeaTranslation, Survey, SurveyStatus, TextTranslation
from .ideas import PUBLIC_STATUSES

router = APIRouter(prefix="/api/translations", tags=["translations"])
logger = logging.getLogger("uvicorn.error")

LANGS = ("ru", "sah")
SAKHA_LETTERS = set("ҕҥөһүҔҤӨҺҮ")
# Яндекс принимает до 10 000 символов за запрос — берём с запасом
CHUNK_CHARS = 9000


class TranslateIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=50)
    lang: str = Field(pattern="^(ru|sah)$")


class TranslatedIdea(BaseModel):
    id: int
    title: str
    description: str
    translated: bool
    # комментарий о результате («Было — Стало»): переводится отдельно, через кэш коротких текстов
    result_comment: str | None = None


class TranslateOut(BaseModel):
    items: list[TranslatedIdea]


class TranslateError(Exception):
    pass


def enabled() -> bool:
    return bool(get_settings().yandex_cloud_api_key)


def looks_sakha(text: str) -> bool:
    return any(ch in SAKHA_LETTERS for ch in text)


def needs_translation(text: str, lang: str) -> bool:
    """На саха переводим тексты без букв саха; на русский — только тексты с буквами саха."""
    if not text.strip():
        return False
    return not looks_sakha(text) if lang == "sah" else looks_sakha(text)


def yandex_translate(texts: list[str], lang: str) -> list[str]:
    """Перевести список строк; порядок сохраняется. Длинные списки делятся на несколько запросов."""
    settings = get_settings()
    headers = {"Authorization": f"Api-Key {settings.yandex_cloud_api_key}"}
    out: list[str] = []
    chunk: list[str] = []

    def flush():
        if not chunk:
            return
        body = {"texts": list(chunk), "targetLanguageCode": lang, "format": "PLAIN_TEXT"}
        if settings.yandex_cloud_folder:
            body["folderId"] = settings.yandex_cloud_folder
        try:
            r = httpx.post(settings.yandex_translate_url, json=body, headers=headers, timeout=15)
        except httpx.HTTPError as exc:
            raise TranslateError(f"network: {exc.__class__.__name__}") from exc
        if r.status_code != 200:
            # текст ответа Яндекса — в лог сервера (ключ в нём не возвращается)
            raise TranslateError(f"yandex {r.status_code}: {r.text[:300]}")
        items = r.json().get("translations") or []
        if len(items) != len(chunk):
            raise TranslateError("yandex returned a different number of texts")
        out.extend(item.get("text", "") for item in items)
        chunk.clear()

    size = 0
    for text in texts:
        if chunk and size + len(text) > CHUNK_CHARS:
            flush()
            size = 0
        chunk.append(text)
        size += len(text)
    flush()
    return out


def source_hash(idea: Initiative, lang: str) -> str:
    return hashlib.sha256(f"{lang}\n{idea.title}\n{idea.description}".encode()).hexdigest()


def save_cache(db: Session, lang: str, fresh: dict, cached: dict) -> None:
    """Записать переводы в кэш. Если ту же идею одновременно перевёл другой запрос, обновляем его запись."""
    for idea_id, (digest, title, description, was) in fresh.items():
        row = cached.get(idea_id) or IdeaTranslation(idea_id=idea_id, lang=lang)
        row.source_hash, row.title, row.description, row.translated = digest, title, description, was
        db.add(row)
    try:
        db.commit()
        return
    except IntegrityError:
        db.rollback()
    for idea_id, (digest, title, description, was) in fresh.items():
        row = db.scalar(select(IdeaTranslation).where(IdeaTranslation.idea_id == idea_id, IdeaTranslation.lang == lang))
        if row is None:
            row = IdeaTranslation(idea_id=idea_id, lang=lang)
            db.add(row)
        row.source_hash, row.title, row.description, row.translated = digest, title, description, was
    try:
        db.commit()
    except IntegrityError:
        # третья гонка подряд маловероятна; перевод всё равно отдаём, кэш допишет следующий запрос
        db.rollback()


@router.get("/status")
def status():
    return {"enabled": enabled(), "langs": list(LANGS)}


@router.post("", response_model=TranslateOut)
def translate_ideas(payload: TranslateIn, db: Session = Depends(get_db)):
    if not enabled():
        raise HTTPException(status_code=404, detail="Translation is not configured")
    ids = list(dict.fromkeys(payload.ids))
    ideas = {i.id: i for i in db.scalars(select(Initiative).where(Initiative.id.in_(ids), Initiative.status.in_(PUBLIC_STATUSES)))}
    cached = {t.idea_id: t for t in db.scalars(select(IdeaTranslation).where(IdeaTranslation.idea_id.in_(list(ideas)), IdeaTranslation.lang == payload.lang))}

    result: dict[int, TranslatedIdea] = {}
    todo: list[Initiative] = []
    for idea_id, idea in ideas.items():
        row = cached.get(idea_id)
        if row and row.source_hash == source_hash(idea, payload.lang):
            result[idea_id] = TranslatedIdea(id=idea_id, title=row.title, description=row.description, translated=row.translated)
        else:
            todo.append(idea)

    if todo:
        texts, slots = [], []
        for idea in todo:
            for field in ("title", "description"):
                text = getattr(idea, field)
                if needs_translation(text, payload.lang):
                    slots.append((idea.id, field))
                    texts.append(text)
        try:
            translated = yandex_translate(texts, payload.lang) if texts else []
        except TranslateError as exc:
            logger.warning("Idea translation failed: %s", exc)
            translated = None
        if translated is not None:
            done = {slot: text for slot, text in zip(slots, translated)}
            fresh = {}
            for idea in todo:
                title = done.get((idea.id, "title"), idea.title)
                description = done.get((idea.id, "description"), idea.description)
                was = (idea.id, "title") in done or (idea.id, "description") in done
                fresh[idea.id] = (source_hash(idea, payload.lang), title, description, was)
                result[idea.id] = TranslatedIdea(id=idea.id, title=title, description=description, translated=was)
            save_cache(db, payload.lang, fresh, cached)
        else:
            # Яндекс недоступен — показываем оригинал, в кэш не пишем, попробуем при следующем запросе
            for idea in todo:
                result[idea.id] = TranslatedIdea(id=idea.id, title=idea.title, description=idea.description, translated=False)

    comments = [i.result_comment for i in ideas.values() if i.result_comment]
    if comments:
        done = translate_texts(db, comments, payload.lang) or {}
        for idea_id, item in result.items():
            text = ideas[idea_id].result_comment
            if text and text in done:
                item.result_comment = done[text]
                item.translated = True
    return TranslateOut(items=[result[i] for i in ids if i in result])


class TranslatedOption(BaseModel):
    id: int
    text: str


class TranslatedSurvey(BaseModel):
    id: int
    title: str
    options: list[TranslatedOption]
    translated: bool


class SurveysOut(BaseModel):
    items: list[TranslatedSurvey]


def text_hash(text: str, lang: str) -> str:
    return hashlib.sha256((lang + "|" + text).encode()).hexdigest()


def translate_texts(db: Session, texts: list[str], lang: str) -> dict[str, str] | None:
    """Перевести набор строк через кэш text_translations; None — Яндекс недоступен."""
    need = list(dict.fromkeys(t for t in texts if needs_translation(t, lang)))
    if not need:
        return {}
    hashes = {t: text_hash(t, lang) for t in need}
    rows = db.scalars(select(TextTranslation).where(TextTranslation.lang == lang, TextTranslation.source_hash.in_(list(hashes.values()))))
    by_hash = {r.source_hash: r.text for r in rows}
    out = {t: by_hash[h] for t, h in hashes.items() if h in by_hash}
    missing = [t for t in need if t not in out]
    if missing:
        try:
            fresh = yandex_translate(missing, lang)
        except TranslateError as exc:
            logger.warning("Survey translation failed: %s", exc)
            return out or None
        for src, dst in zip(missing, fresh):
            out[src] = dst
            db.add(TextTranslation(lang=lang, source_hash=hashes[src], text=dst))
        try:
            db.commit()
        except IntegrityError:
            db.rollback()
    return out


@router.post("/surveys", response_model=SurveysOut)
def translate_surveys(payload: TranslateIn, db: Session = Depends(get_db)):
    """Вопрос и варианты ответа голосования на нужном языке (идеи переводит POST /api/translations)."""
    if not enabled():
        raise HTTPException(status_code=404, detail="Translation is not configured")
    ids = list(dict.fromkeys(payload.ids))
    public = (SurveyStatus.ACTIVE.value, SurveyStatus.CLOSED.value)
    surveys = {s.id: s for s in db.scalars(select(Survey).where(Survey.id.in_(ids), Survey.status.in_(public)))}
    texts = [t for s in surveys.values() for t in [s.title, *(o.text for o in s.options)]]
    done = translate_texts(db, texts, payload.lang) or {}
    items = []
    for sid in ids:
        s = surveys.get(sid)
        if s is None:
            continue
        options = [TranslatedOption(id=o.id, text=done.get(o.text, o.text)) for o in s.options]
        was = s.title in done or any(o.text in done for o in s.options)
        items.append(TranslatedSurvey(id=s.id, title=done.get(s.title, s.title), options=options, translated=was))
    return SurveysOut(items=items)
