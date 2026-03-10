from typing import Optional
from pydantic import BaseModel, ConfigDict
from app.models.models import Role


class SectorBase(BaseModel):
    name: str


class SectorCreate(SectorBase):
    pass


class SectorUpdate(BaseModel):
    name: str


class Sector(SectorBase):
    id: int
    model_config = ConfigDict(from_attributes=True)


class UserBase(BaseModel):
    username: str
    role: Role = Role.GESTOR
    sector_id: Optional[int] = None


class UserCreate(UserBase):
    password: str


class UserUpdate(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    role: Optional[Role] = None
    sector_id: Optional[int] = None


class User(UserBase):
    id: int
    sector_name: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)
