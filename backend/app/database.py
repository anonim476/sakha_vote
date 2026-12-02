from collections.abc import Generator

from sqlalchemy import create_engine, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(settings.database_url, connect_args=connect_args)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)


def upgrade_schema() -> None:
    """create_all не меняет существующие таблицы: добавляем колонки, появившиеся позже."""
    inspector = inspect(engine)
    if inspector.has_table("initiatives") and "topic" not in {c["name"] for c in inspector.get_columns("initiatives")}:
        with engine.begin() as connection:
            connection.execute(text("ALTER TABLE initiatives ADD COLUMN topic VARCHAR(20) NOT NULL DEFAULT 'other'"))
            connection.execute(text("CREATE INDEX IF NOT EXISTS ix_initiatives_topic ON initiatives (topic)"))
    add_column("users", "district_changed_at", "DATETIME")
    add_column("users", "adult_confirmed_at", "DATETIME")
    add_column("users", "display_name", "VARCHAR(60)")
    add_column("initiatives", "sent_at", "DATETIME")
    if inspect(engine).has_table("initiatives"):
        from .models import OLD_TOPICS

        with engine.begin() as connection:
            for old, new in OLD_TOPICS.items():
                connection.execute(text("UPDATE initiatives SET topic = :new WHERE topic = :old"), {"old": old, "new": new})


def add_column(table: str, column: str, ddl: str) -> None:
    inspector = inspect(engine)
    if inspector.has_table(table) and column not in {c["name"] for c in inspector.get_columns(table)}:
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
