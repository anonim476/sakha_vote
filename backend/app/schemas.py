from datetime import datetime

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .models import Topic


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RequestCodeIn(BaseModel):
    phone: str = Field(min_length=10, max_length=20)


class VerifyCodeIn(BaseModel):
    phone: str
    code: str = Field(min_length=4, max_length=6)
    district_id: int | None = None
    # подтверждение «мне исполнилось 18 лет» при первой регистрации
    adult: bool = False
    # согласие на обработку персональных данных: обязательно при регистрации, дата сохраняется
    consent: bool = False


class ProfileIn(BaseModel):
    # имя, которое видят другие жители под комментариями; пустое — показывается скрытый номер
    display_name: str | None = Field(default=None, max_length=40)


class DistrictIn(BaseModel):
    district_id: int


class UserOut(ORMModel):
    id: int
    phone: str
    district_id: int | None
    role: str
    district_locked_until: datetime | None = None
    display_name: str | None = None
    consent_at: datetime | None = None

class UserPage(BaseModel):
    items: list[UserOut]
    total: int


class RoleUpdateIn(BaseModel):
    role: str = Field(pattern="^(user|moderator|admin)$")


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


PHOTO_PATTERN = "^(https?://|/uploads/)[^\\s\"<>]*$"
PhotoUrl = Annotated[str, Field(max_length=500, pattern=PHOTO_PATTERN)]


class InitiativeCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=2000)
    district_id: int
    photo_url: str | None = Field(default=None, max_length=500, pattern=PHOTO_PATTERN)
    # несколько фото (порядок важен, первое — обложка); если не передано, берётся photo_url
    photos: list[PhotoUrl] | None = Field(default=None, max_length=5)
    topic: Topic = Topic.OTHER
    # сохранить как черновик: идея не уходит модератору, её видит только автор
    draft: bool = False
    # место на карте: точка внутри городского округа Якутск (с запасом); обе координаты или ни одной
    lat: float | None = Field(default=None, ge=61.5, le=62.6)
    lon: float | None = Field(default=None, ge=128.5, le=130.6)

    @model_validator(mode="after")
    def both_coordinates(self):
        if (self.lat is None) != (self.lon is None):
            raise ValueError("Give both lat and lon or neither")
        return self


class DeletionRequestIn(BaseModel):
    reason: str = Field(min_length=3, max_length=500)


class PhotoOut(ORMModel):
    url: str
    kind: str


class EventOut(ORMModel):
    kind: str
    comment: str | None
    created_at: datetime


class InitiativeOut(ORMModel):
    id: int
    author_id: int
    title: str
    description: str
    district_id: int
    photo_url: str | None
    lat: float | None = None
    lon: float | None = None
    topic: str
    status: str
    reject_reason: str | None
    assignee: str | None
    deadline: datetime | None
    result_photo_url: str | None
    result_comment: str | None
    created_at: datetime
    updated_at: datetime
    editable_until: datetime | None = None
    photos: list[PhotoOut] = []
    possible_duplicate_of: int | None = None
    deletion_requested_at: datetime | None = None
    support_count: int = 0
    comment_count: int = 0
    support_threshold: int = 0
    supported: bool = False
    survey_id: int | None = None


class InitiativeDetail(InitiativeOut):
    author_name: str
    events: list[EventOut] = []


class AdminIdeaOut(InitiativeOut):
    """Идея для модератора: автор, его активность за сутки, возможный дубль и запрос удаления."""

    author_phone: str = ""
    author_today: int = 0
    duplicate_title: str | None = None
    deletion_reason: str | None = None


class RevisionIn(BaseModel):
    reason: str = Field(min_length=3, max_length=2000)


class DeletionDecisionIn(BaseModel):
    approve: bool
    reason: str | None = Field(default=None, max_length=2000)


class BallotOut(BaseModel):
    voter: str  # номер со скрытыми цифрами
    district: str | None
    option: str | None
    created_at: datetime


class BallotsOut(BaseModel):
    survey_id: int
    active: list[BallotOut]
    cancelled: list[BallotOut]


class CommentIn(BaseModel):
    text: str = Field(min_length=3, max_length=500)


class CommentOut(BaseModel):
    id: int
    text: str
    created_at: datetime
    district_id: int | None
    author: str
    mine: bool = False
    reported: bool = False


class ReportIn(BaseModel):
    reason: str = Field(pattern="^(insult|spam|personal|other)$")


class AdminCommentOut(BaseModel):
    id: int
    text: str
    created_at: datetime
    survey_id: int | None = None
    idea_id: int | None = None
    # о чём комментарий: вопрос голосования или название идеи
    survey_title: str
    author_phone: str
    author_name: str | None = None
    hidden: bool
    reports: int = 0
    reasons: dict[str, int] = {}


class CommentHideIn(BaseModel):
    hidden: bool


class DistrictOut(BaseModel):
    id: int
    code: str
    name: str
    group: str


class ModerateIn(BaseModel):
    decision: str = Field(pattern="^(approve|reject)$")
    reason: str | None = Field(default=None, max_length=2000)
    # модератор может исправить тему при проверке
    topic: Topic | None = None


class ActionOut(BaseModel):
    id: int
    action: str
    entity_type: str
    title: str
    comment: str | None
    moderator_phone: str
    created_at: datetime


class SupportOut(BaseModel):
    idea_id: int
    support_count: int
    status: str


class SurveyOptionIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)


class SurveyCreate(BaseModel):
    idea_id: int | None = None
    title: str = Field(min_length=3, max_length=200)
    scope: str = Field(default="district", pattern="^(district|city)$")
    district_id: int | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    options: list[SurveyOptionIn] = Field(min_length=2, max_length=10)


class SurveyOptionOut(ORMModel):
    id: int
    text: str


class SurveyOut(ORMModel):
    id: int
    idea_id: int | None
    title: str
    scope: str
    district_id: int | None
    starts_at: datetime
    ends_at: datetime | None
    status: str
    options: list[SurveyOptionOut]
    voted_option_id: int | None = None
    votes_total: int = 0
    # обложка карточки: первое фото идеи «как сейчас»; без фото сайт показывает иллюстрацию темы
    photo_url: str | None = None
    topic: str | None = None


class VoteIn(BaseModel):
    survey_id: int
    option_id: int


class VoteOut(BaseModel):
    survey_id: int
    option_id: int
    message: str


class ResultRow(BaseModel):
    option_id: int
    text: str
    votes: int
    percent: int


class ResultsOut(BaseModel):
    survey_id: int
    status: str
    total: int
    results: list[ResultRow]


class StatusUpdateIn(BaseModel):
    status: str = Field(pattern="^(in_progress|completed)$")
    assignee: str | None = None
    deadline: datetime | None = None
    result_photo_url: str | None = Field(default=None, max_length=500, pattern=PHOTO_PATTERN)
    result_photos: list[PhotoUrl] | None = Field(default=None, max_length=5)
    result_comment: str | None = None


class CloseSurveyOut(BaseModel):
    survey_id: int
    status: str
    winning_option_id: int | None
    message: str


class NotificationOut(BaseModel):
    id: int
    idea_id: int
    idea_title: str
    kind: str
    comment: str | None
    created_at: datetime
    unread: bool


class NotificationsOut(BaseModel):
    unread: int
    items: list[NotificationOut]


class PushKeys(BaseModel):
    p256dh: str = Field(min_length=80, max_length=200, pattern=r"^[A-Za-z0-9_-]+=*$")
    auth: str = Field(min_length=16, max_length=100, pattern=r"^[A-Za-z0-9_-]+=*$")


class PushSubscriptionIn(BaseModel):
    """Подписка из браузера (PushSubscription.toJSON()) и язык уведомлений."""

    endpoint: str = Field(min_length=20, max_length=1000)
    keys: PushKeys
    lang: str = Field(default="ru", pattern="^(ru|sah)$")


class PushEndpointIn(BaseModel):
    endpoint: str = Field(min_length=20, max_length=1000)


class PushStatusOut(BaseModel):
    enabled: bool
    public_key: str | None = None

