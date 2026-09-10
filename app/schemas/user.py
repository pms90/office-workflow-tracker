from typing import Annotated, Optional
from pydantic import BaseModel, ConfigDict, StringConstraints, model_validator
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


Username = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]


class UserCreate(UserBase):
    username: Username
    password: str

    @model_validator(mode="after")
    def validate_operational_role_sector(self):
        if self.role in [Role.GESTOR, Role.SECTOR_MANAGER] and self.sector_id is None:
            raise ValueError("Los roles operativos (Gestor y Encargado de Sector) requieren un grupo asignado")
        return self


class UserUpdate(BaseModel):
    username: Optional[Username] = None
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
