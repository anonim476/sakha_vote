from datetime import datetime, timedelta, timezone
from enum import StrEnum

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import TypeDecorator

from .config import get_settings
from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class UTCDateTime(TypeDecorator):
    """SQLite не хранит часовой пояс: пишем в UTC и возвращаем с tzinfo=UTC."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None or value.tzinfo is None:
            return value
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is not None and value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value


class UserRole(StrEnum):
    USER = "user"
    MODERATOR = "moderator"
    ADMIN = "admin"


class InitiativeStatus(StrEnum):
    DRAFT = "draft"  # черновик: видит только автор
    MODERATION = "moderation"
    REVISION = "revision"  # модератор вернул автору на доработку
    DELETED = "deleted"  # удалена: скрыта отовсюду, данные сохранены для аудита
    REJECTED = "rejected"
    SUPPORT = "support"
    READY_FOR_SURVEY = "ready_for_survey"
    VOTING = "voting"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"


class SurveyStatus(StrEnum):
    DRAFT = "draft"
    ACTIVE = "active"
    CLOSED = "closed"
    CANCELLED = "cancelled"


class Topic(StrEnum):
    """Тема идеи: по ней жители фильтруют ленту, а модератор распределяет работу."""

    URBAN = "urban"  # благоустройство и городская среда
    ROADS = "roads_utilities"  # дороги, транспорт и ЖКХ
    EDUCATION = "education"  # образование, наука и ИТ
    CULTURE = "culture"  # культура, родные языки и туризм
    SPORT = "sport_social"  # спорт, здоровье и соцподдержка
    ECONOMY = "economy"  # экономика, безопасность и сельское хозяйство
    OTHER = "other"


# темы до 01.12 → новые
OLD_TOPICS = {"roads": "roads_utilities", "light": "urban", "yard": "urban", "transport": "roads_utilities", "clean": "roads_utilities", "access": "sport_social"}


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    phone: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    district_id: Mapped[int | None] = mapped_column(ForeignKey("districts.id"), nullable=True)
    district_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    adult_confirmed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # когда житель согласился на обработку персональных данных (152-ФЗ)
    consent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    # до какого момента уведомления прочитаны
    notifications_seen_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    display_name: Mapped[str | None] = mapped_column(String(60), nullable=True)
    role: Mapped[str] = mapped_column(String(20), default=UserRole.USER.value)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    district: Mapped["District | None"] = relationship(back_populates="users")

    @property
    def district_locked_until(self) -> datetime | None:
        """До какого момента нельзя менять округ; None — можно менять."""
        days = get_settings().district_lock_days
        if days <= 0 or self.role != UserRole.USER.value or not self.district_changed_at:
            return None
        until = self.district_changed_at + timedelta(days=days)
        return until if until > utcnow() else None


class District(Base):
    __tablename__ = "districts"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(120), unique=True)
    users: Mapped[list[User]] = relationship(back_populates="district")


class Initiative(Base):
    __tablename__ = "initiatives"

    id: Mapped[int] = mapped_column(primary_key=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    district_id: Mapped[int] = mapped_column(ForeignKey("districts.id"), index=True)
    photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    # место на карте, которое указал автор (широта, долгота); можно поправить до начала работ
    lat: Mapped[float | None] = mapped_column(Float, nullable=True)
    lon: Mapped[float | None] = mapped_column(Float, nullable=True)
    topic: Mapped[str] = mapped_column(String(20), default=Topic.OTHER.value, server_default=Topic.OTHER.value, index=True)
    status: Mapped[str] = mapped_column(String(32), default=InitiativeStatus.MODERATION.value, index=True)
    sent_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    reject_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    moderator_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    moderated_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    assignee: Mapped[str | None] = mapped_column(String(200), nullable=True)
    deadline: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    result_photo_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    result_comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    possible_duplicate_of: Mapped[int | None] = mapped_column(ForeignKey("initiatives.id"), nullable=True)
    deletion_requested_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    deletion_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow, onupdate=utcnow)
    author: Mapped[User] = relationship(foreign_keys=[author_id])
    district: Mapped[District] = relationship()
    photos: Mapped[list["IdeaPhoto"]] = relationship(order_by="IdeaPhoto.position", cascade="all, delete-orphan")

    @property
    def editable_until(self) -> datetime | None:
        """До какого момента автор может править идею; None — окно закрыто или его нет."""
        minutes = get_settings().edit_window_minutes
        if minutes <= 0 or self.status != InitiativeStatus.MODERATION.value or self.sent_at is not None or not self.created_at:
            return None
        until = self.created_at + timedelta(minutes=minutes)
        return until if until > utcnow() else None


class Support(Base):
    __tablename__ = "supports"
    __table_args__ = (UniqueConstraint("user_id", "idea_id", name="uq_support_user_idea"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    idea_id: Mapped[int] = mapped_column(ForeignKey("initiatives.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Survey(Base):
    __tablename__ = "surveys"

    id: Mapped[int] = mapped_column(primary_key=True)
    idea_id: Mapped[int | None] = mapped_column(ForeignKey("initiatives.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(200))
    scope: Mapped[str] = mapped_column(String(30), default="district")
    district_id: Mapped[int | None] = mapped_column(ForeignKey("districts.id"), nullable=True)
    starts_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    ends_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default=SurveyStatus.DRAFT.value, index=True)
    created_by: Mapped[int] = mapped_column(ForeignKey("users.id"))
    closed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    winning_option_id: Mapped[int | None] = mapped_column(nullable=True)
    options: Mapped[list["SurveyOption"]] = relationship(back_populates="survey", cascade="all, delete-orphan")


class SurveyOption(Base):
    __tablename__ = "survey_options"

    id: Mapped[int] = mapped_column(primary_key=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id"), index=True)
    text: Mapped[str] = mapped_column(String(300))
    survey: Mapped[Survey] = relationship(back_populates="options")


class Vote(Base):
    __tablename__ = "votes"
    __table_args__ = (UniqueConstraint("user_id", "survey_id", name="uq_vote_user_survey"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    survey_id: Mapped[int] = mapped_column(ForeignKey("surveys.id"), index=True)
    option_id: Mapped[int] = mapped_column(ForeignKey("survey_options.id"))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class ModerationAction(Base):
    __tablename__ = "moderation_actions"

    id: Mapped[int] = mapped_column(primary_key=True)
    moderator_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    entity_type: Mapped[str] = mapped_column(String(30))
    entity_id: Mapped[int] = mapped_column(Integer)
    action: Mapped[str] = mapped_column(String(50))
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class Comment(Base):
    __tablename__ = "comments"

    id: Mapped[int] = mapped_column(primary_key=True)
    # комментарий либо к голосованию, либо к идее (сбор поддержки, работа, «Было — Стало»)
    survey_id: Mapped[int | None] = mapped_column(ForeignKey("surveys.id"), nullable=True, index=True)
    idea_id: Mapped[int | None] = mapped_column(ForeignKey("initiatives.id"), nullable=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    text: Mapped[str] = mapped_column(String(500))
    hidden: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)
    survey: Mapped[Survey | None] = relationship()
    idea: Mapped["Initiative | None"] = relationship()
    user: Mapped[User] = relationship()


class CommentReport(Base):
    """Жалоба жителя на комментарий: одна от человека на комментарий."""

    __tablename__ = "comment_reports"
    __table_args__ = (UniqueConstraint("comment_id", "user_id", name="uq_report_comment_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    comment_id: Mapped[int] = mapped_column(ForeignKey("comments.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    reason: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class IdeaPhoto(Base):
    """Фото идеи: kind=problem — как сейчас, kind=result — результат работ."""

    __tablename__ = "idea_photos"

    id: Mapped[int] = mapped_column(primary_key=True)
    idea_id: Mapped[int] = mapped_column(ForeignKey("initiatives.id"), index=True)
    url: Mapped[str] = mapped_column(String(500))
    kind: Mapped[str] = mapped_column(String(10), default="problem")
    position: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class IdeaTranslation(Base):
    """Кэш машинного перевода идеи: переводим один раз, заново — только если автор изменил текст (source_hash)."""

    __tablename__ = "idea_translations"
    __table_args__ = (UniqueConstraint("idea_id", "lang", name="uq_idea_translation_lang"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    idea_id: Mapped[int] = mapped_column(ForeignKey("initiatives.id"), index=True)
    lang: Mapped[str] = mapped_column(String(5))
    source_hash: Mapped[str] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    # False — текст уже был на нужном языке, показываем оригинал без пометки «машинный перевод»
    translated: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class TextTranslation(Base):
    """Кэш машинного перевода коротких текстов (вопросы и варианты голосований): одна строка — один перевод."""

    __tablename__ = "text_translations"
    __table_args__ = (UniqueConstraint("lang", "source_hash", name="uq_text_translation"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    lang: Mapped[str] = mapped_column(String(5))
    source_hash: Mapped[str] = mapped_column(String(64))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class PushSubscription(Base):
    """Подписка браузера на уведомления (Web Push): куда слать и ключи шифрования; язык — для текста уведомления."""

    __tablename__ = "push_subscriptions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    endpoint: Mapped[str] = mapped_column(String(1000), unique=True)
    p256dh: Mapped[str] = mapped_column(String(200))
    auth: Mapped[str] = mapped_column(String(100))
    lang: Mapped[str] = mapped_column(String(5), default="ru")
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


# события идеи, о которых автору приходит уведомление на телефон (как и на сайте)
PUSH_KINDS = ("approved", "rejected", "revision", "support_reached", "voting_started", "voting_closed",
              "in_progress", "progress_updated", "completed", "deletion_declined", "deleted", "removed")


class IdeaEvent(Base):
    """Публичная история идеи: создана, принята, набрала поддержку, голосование, в работе, реализована…"""

    __tablename__ = "idea_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    idea_id: Mapped[int] = mapped_column(ForeignKey("initiatives.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


class BallotEvent(Base):
    """Журнал голосов и поддержки, включая отменённые: для проверки прозрачности голосования."""

    __tablename__ = "ballot_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    action: Mapped[str] = mapped_column(String(12))  # vote, unvote, support, unsupport
    survey_id: Mapped[int | None] = mapped_column(ForeignKey("surveys.id"), nullable=True, index=True)
    option_id: Mapped[int | None] = mapped_column(ForeignKey("survey_options.id"), nullable=True)
    idea_id: Mapped[int | None] = mapped_column(ForeignKey("initiatives.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, default=utcnow)


def add_event(db, idea_id: int, kind: str, actor_id: int | None = None, comment: str | None = None, at: datetime | None = None) -> None:
    db.add(IdeaEvent(idea_id=idea_id, kind=kind, actor_id=actor_id, comment=comment, created_at=at or utcnow()))
    if kind in PUSH_KINDS and at is None:
        from . import push
        push.queue(db, idea_id, kind, actor_id)
