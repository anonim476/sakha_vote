from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class RequestCodeIn(BaseModel):
    phone: str = Field(min_length=10, max_length=20)


class VerifyCodeIn(BaseModel):
    phone: str
    code: str = Field(min_length=4, max_length=6)
    district_id: int | None = None


class DistrictIn(BaseModel):
    district_id: int


class UserOut(ORMModel):
    id: int
    phone: str
    district_id: int | None
    role: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class DistrictOut(BaseModel):
    id: int
    code: str
    name: str
    group: str


class InitiativeCreate(BaseModel):
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10)
    district_id: int
    photo_url: str | None = None


class InitiativeOut(ORMModel):
    id: int
    author_id: int
    title: str
    description: str
    district_id: int
    photo_url: str | None
    status: str
    created_at: datetime
    support_count: int = 0
    support_threshold: int = 0
    supported: bool = False
    survey_id: int | None = None


class SupportOut(BaseModel):
    idea_id: int
    support_count: int
    status: str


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
