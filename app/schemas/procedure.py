from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict
from app.models.models import ProcedureStatus, ProcedurePriority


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


class ProcedureLog(BaseModel):
    id: int
    old_status: Optional[ProcedureStatus]
    new_status: ProcedureStatus
    changed_by_id: int
    timestamp: datetime
    model_config = ConfigDict(from_attributes=True)


class ProcedureBase(BaseModel):
    title: str
    description: Optional[str] = None
    status: ProcedureStatus = ProcedureStatus.PENDING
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


class ProcedureLight(ProcedureBase):
    """Schema liviano para el listado: sin comentarios ni logs."""
    id: int
    creator_id: int
    assigned_id: Optional[int]
    assigned_username: Optional[str] = None
    sector_id: int
    unread_count: int = 0
    created_at: datetime
    updated_at: datetime
    finished_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ProcedureTracking(BaseModel):
    """Solo seguimiento de un trámite: comentarios y logs."""
    comments: List[Comment] = []
    logs: List[ProcedureLog] = []

    model_config = ConfigDict(from_attributes=True)


class Procedure(ProcedureLight):
    """Schema completo (usado en create/update). Incluye comentarios y logs."""
    comments: List[Comment] = []
    logs: List[ProcedureLog] = []
