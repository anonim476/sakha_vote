"""Пересоздать базу с тестовыми данными: python seed.py

Удаляет все таблицы и заполняет их заново: 15 округов, пример инициативы,
активный опрос №1, идеи на сборе поддержки и тестовые пользователи.
"""
from app.database import Base, SessionLocal, engine
from app.main import seed_districts
from app.seed import seed_demo


def main() -> None:
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    seed_districts()
    with SessionLocal() as db:
        seed_demo(db)
    print(f"База {engine.url.database} заполнена тестовыми данными.")


if __name__ == "__main__":
    main()
