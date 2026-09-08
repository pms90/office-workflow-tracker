from typing import Optional
from pydantic import BaseModel, ConfigDict, model_validator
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

    @model_validator(mode="after")
    def validate_operational_role_sector(self):
        if self.role in [Role.GESTOR, Role.SECTOR_MANAGER] and self.sector_id is None:
            raise ValueError("Los roles operativos (Gestor y Encargado de Sector) requieren un grupo asignado")
        return self


class UserUpdate(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    role: Optional[Role] = None
    sector_id: Optional[int] = None

    @model_validator(mode="after")
    def validate_operational_role_sector(self):
        if self.role in [Role.GESTOR, Role.SECTOR_MANAGER] and 'sector_id' in self.model_fields_set and self.sector_id is None:
            raise ValueError("Los roles operativos (Gestor y Encargado de Sector) requieren un grupo asignado")
        return self


class User(UserBase):
    id: int
    sector_name: Optional[str] = None
    model_config = ConfigDict(from_attributes=True)
