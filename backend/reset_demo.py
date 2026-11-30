"""Вернуть демо-базу в исходное состояние: python reset_demo.py

Удаляет все таблицы и заполняет их заново. Без --force работает только с базой,
в имени файла которой есть «demo».
"""
import sys

from app.database import Base, SessionLocal, engine
from app.demo import seed_demo
from app.main import seed_districts


def main() -> None:
    name = engine.url.database or ""
    if "demo" not in name.lower() and "--force" not in sys.argv:
        sys.exit(f"База {name!r} не похожа на демо. Задайте DATABASE_URL=sqlite:///./demo.db или добавьте --force.")
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    seed_districts()
    with SessionLocal() as db:
        seed_demo(db)
    print(f"Демо-база {name} пересоздана.")


if __name__ == "__main__":
    main()
