from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict
from app.models.models import ProcedureStatus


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


class ProcedureCreate(ProcedureBase):
    assigned_id: Optional[int] = None
    sector_id: int


class ProcedureUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    status: Optional[ProcedureStatus] = None
    assigned_id: Optional[int] = None


class Procedure(ProcedureBase):
    id: int
    creator_id: int
    assigned_id: Optional[int]
    sector_id: int
    created_at: datetime
    updated_at: datetime
    comments: List[Comment] = []
    logs: List[ProcedureLog] = []

    model_config = ConfigDict(from_attributes=True)
