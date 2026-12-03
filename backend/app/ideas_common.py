"""Общие операции с идеями: фото, поиск возможных дублей."""
import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import IdeaPhoto, Initiative, InitiativeStatus

WORD = re.compile(r"[a-zа-яё0-9]+", re.IGNORECASE)
STOP = {"для", "или", "что", "это", "как", "при", "над", "под", "без", "дом", "дома", "улица", "прошу", "нужно", "надо"}


def set_photos(db: Session, idea: Initiative, kind: str, urls: list[str]) -> None:
    """Заменить фото одного вида; в старой колонке остаётся первое фото для совместимости."""
    for photo in [p for p in idea.photos if p.kind == kind]:
        idea.photos.remove(photo)
    for position, url in enumerate(urls):
        idea.photos.append(IdeaPhoto(url=url, kind=kind, position=position))
    if kind == "problem":
        idea.photo_url = urls[0] if urls else None
    else:
        idea.result_photo_url = urls[0] if urls else None


def words(text: str) -> set[str]:
    # грубая основа слова: первые 5 букв, этого хватает, чтобы «фонари» и «фонарей» совпали
    return {w.lower()[:5] for w in WORD.findall(text) if len(w) >= 3 and w.lower() not in STOP}


def find_duplicate(db: Session, idea: Initiative, threshold: float = 0.5) -> int | None:
    """Похожая идея в том же округе: доля общих слов заголовка не меньше threshold."""
    mine = words(idea.title)
    if not mine:
        return None
    skip = (InitiativeStatus.DRAFT.value, InitiativeStatus.DELETED.value, InitiativeStatus.REJECTED.value)
    best, best_score = None, 0.0
    query = select(Initiative.id, Initiative.title).where(Initiative.district_id == idea.district_id, Initiative.status.not_in(skip))
    for other_id, title in db.execute(query):
        if other_id == idea.id:
            continue
        theirs = words(title)
        if not theirs:
            continue
        score = len(mine & theirs) / len(mine | theirs)
        if score > best_score:
            best, best_score = other_id, score
    return best if best_score >= threshold else None
