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


class InitiativeOut(ORMModel):
    id: int
    author_id: int
    title: str
    description: str
    district_id: int
    status: str
    created_at: datetime
