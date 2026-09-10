from datetime import datetime, timezone
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, field_validator
from app.models.models import ProcedureStatus, ProcedurePriority


def ensure_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


class CommentBase(BaseModel):
    text: str


class CommentCreate(CommentBase):
    pass


class Comment(CommentBase):
    id: int
    user_id: int
    username: Optional[str] = None
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)

    @field_validator("created_at", mode="after")
    @classmethod
    def validate_utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)


class ProcedureLog(BaseModel):
    id: int
    old_status: Optional[ProcedureStatus]
    new_status: ProcedureStatus
    changed_by_id: int
    timestamp: datetime
    model_config = ConfigDict(from_attributes=True)

    @field_validator("timestamp", mode="after")
    @classmethod
    def validate_utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)


class ProcedureBase(BaseModel):
    title: str
    description: Optional[str] = None
    priority: ProcedurePriority = ProcedurePriority.NORMAL
    partido: Optional[int] = None
    partida: Optional[int] = None


class ProcedureCreate(ProcedureBase):
    assigned_id: Optional[int] = None
    sector_id: int


class ProcedureUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[ProcedureStatus] = None
    priority: Optional[ProcedurePriority] = None
    assigned_id: Optional[int] = None


class ProcedureLight(BaseModel):
    """Schema liviano para el listado: sin comentarios ni logs."""
    id: int
    title: str
    priority: ProcedurePriority
    partido: Optional[int] = None
    partida: Optional[int] = None
    status: ProcedureStatus
    creator_id: int
    assigned_id: Optional[int]
    assigned_username: Optional[str] = None
    sector_id: int
    unread_count: int = 0
    created_at: datetime
    updated_at: datetime
    finished_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)

    @field_validator("created_at", "updated_at", "finished_at", mode="after")
    @classmethod
    def validate_utc(cls, v: Optional[datetime]) -> Optional[datetime]:
        return ensure_utc(v)


class ProcedureTracking(BaseModel):
    """Solo seguimiento de un trámite: comentarios y logs."""
    comments: List[Comment] = []
    logs: List[ProcedureLog] = []

    model_config = ConfigDict(from_attributes=True)


class ProcedurePage(BaseModel):
    items: List[ProcedureLight]
    next_cursor: Optional[str] = None


class ProcedureDetail(ProcedureLight):
    description: Optional[str] = None


class Procedure(ProcedureDetail):
    """Schema completo (usado en create/update). Incluye comentarios y logs."""
    comments: List[Comment] = []
    logs: List[ProcedureLog] = []
