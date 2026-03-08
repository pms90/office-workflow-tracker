from typing import Optional
from pydantic import BaseModel, ConfigDict
from app.models.models import Role


class SectorBase(BaseModel):
    name: str


class SectorCreate(SectorBase):
    pass


class Sector(SectorBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


class UserBase(BaseModel):
    username: str
    role: Role = Role.WORKER
    sector_id: Optional[int] = None


class UserCreate(UserBase):
    password: str


class UserUpdate(BaseModel):
    password: Optional[str] = None
    role: Optional[Role] = None
    sector_id: Optional[int] = None


class User(UserBase):
    id: int
    model_config = ConfigDict(from_attributes=True)
