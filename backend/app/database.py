from collections.abc import AsyncGenerator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from .config import get_settings


class Base(DeclarativeBase):
    pass


settings = get_settings()
if settings.database_url.startswith("sqlite"):
    # Без ограниченного пула: соединение с файлом SQLite открывается за доли миллисекунды. С пулом в 15 (и даже 60)
    # соединений при 100 одновременных жителях запросы держали соединение, ожидая свободный поток, а потоки ждали
    # соединение — сервер зависал на 30 секунд (найдено нагрузочным тестом 02.12). Запись ждёт свободную базу до 15 с.
    engine = create_engine(settings.database_url, connect_args={"check_same_thread": False, "timeout": 15}, poolclass=NullPool)

    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(connection, _record):
        cursor = connection.cursor()
        # WAL: чтение не ждёт записи (лента открывается, пока кто-то голосует)
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()
else:
    engine = create_engine(settings.database_url, pool_size=20, max_overflow=20)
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
    add_column("users", "consent_at", "DATETIME")
    add_column("users", "notifications_seen_at", "DATETIME")
    add_column("initiatives", "sent_at", "DATETIME")
    add_column("initiatives", "possible_duplicate_of", "INTEGER")
    add_column("initiatives", "deletion_requested_at", "DATETIME")
    add_column("initiatives", "deletion_reason", "TEXT")
    add_column("initiatives", "lat", "FLOAT")
    add_column("initiatives", "lon", "FLOAT")
    migrate_single_photos()
    migrate_comment_targets()
    if inspect(engine).has_table("initiatives"):
        from .models import OLD_TOPICS

        with engine.begin() as connection:
            for old, new in OLD_TOPICS.items():
                connection.execute(text("UPDATE initiatives SET topic = :new WHERE topic = :old"), {"old": old, "new": new})


def migrate_comment_targets() -> None:
    """Комментарии к идеям: в старой таблице comments поле survey_id обязательное — перестраиваем её один раз.
    SQLite не умеет снимать NOT NULL, поэтому: переименовать старую, создать новую по модели, перенести строки (id сохраняются)."""
    inspector = inspect(engine)
    if not inspector.has_table("comments"):
        return
    cols = {c["name"]: c for c in inspector.get_columns("comments")}
    if "idea_id" in cols and cols["survey_id"]["nullable"]:
        return
    from .models import Comment

    with engine.begin() as connection:
        for index in inspector.get_indexes("comments"):
            connection.execute(text(f'DROP INDEX IF EXISTS "{index["name"]}"'))
        # иначе SQLite перепишет ссылку comment_reports → comments на временное имя, и жалобы останутся без таблицы
        connection.execute(text("PRAGMA legacy_alter_table = ON"))
        connection.execute(text("ALTER TABLE comments RENAME TO comments__old"))
        Comment.__table__.create(connection)
        connection.execute(text("INSERT INTO comments (id, survey_id, user_id, text, hidden, created_at) "
                                "SELECT id, survey_id, user_id, text, hidden, created_at FROM comments__old"))
        connection.execute(text("DROP TABLE comments__old"))
        connection.execute(text("PRAGMA legacy_alter_table = OFF"))


def migrate_single_photos() -> None:
    """Фото из старых колонок photo_url / result_photo_url переносятся в таблицу idea_photos (один раз)."""
    inspector = inspect(engine)
    if not (inspector.has_table("initiatives") and inspector.has_table("idea_photos")):
        return
    with engine.begin() as connection:
        for column, kind in (("photo_url", "problem"), ("result_photo_url", "result")):
            connection.execute(text(
                f"INSERT INTO idea_photos (idea_id, url, kind, position, created_at) "
                f"SELECT i.id, i.{column}, '{kind}', 0, i.created_at FROM initiatives i "
                f"WHERE i.{column} IS NOT NULL AND i.{column} != '' "
                f"AND NOT EXISTS (SELECT 1 FROM idea_photos p WHERE p.idea_id = i.id AND p.kind = '{kind}')"
            ))
        if inspector.has_table("idea_events"):
            # у идей, созданных до появления истории, первая запись — дата подачи
            connection.execute(text(
                "INSERT INTO idea_events (idea_id, kind, created_at) SELECT i.id, 'created', i.created_at FROM initiatives i "
                "WHERE NOT EXISTS (SELECT 1 FROM idea_events e WHERE e.idea_id = i.id)"
            ))


def add_column(table: str, column: str, ddl: str) -> None:
    inspector = inspect(engine)
    if inspector.has_table(table) and column not in {c["name"] for c in inspector.get_columns(table)}:
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}"))


async def get_db() -> AsyncGenerator[Session, None]:
    # async: сессия закрывается в цикле событий сразу после ответа, не дожидаясь свободного потока
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
