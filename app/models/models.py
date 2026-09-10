from datetime import datetime, timezone
from enum import Enum as PyEnum
from typing import List, Optional

from sqlalchemy import ForeignKey, String, Integer, DateTime, Enum, Text, UniqueConstraint, JSON, Boolean
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class Role(int, PyEnum):
    GESTOR = 0
    SECTOR_MANAGER = 1
    CHIEF = 2
    ADMIN = 3


class ProcedureStatus(str, PyEnum):
    PENDING = "Pendiente"
    IN_PROGRESS = "En Proceso"
    STOPPED = "Detenido"
    FINISHED = "Finalizado"


class ProcedurePriority(str, PyEnum):
    NORMAL = "NORMAL"
    ALTA = "ALTA"


class Sector(Base):
    __tablename__ = "sectors"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    users: Mapped[List["User"]] = relationship(back_populates="sector")
    procedures: Mapped[List["Procedure"]] = relationship(back_populates="sector")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True)
    hashed_password: Mapped[str] = mapped_column(String(255))
    role: Mapped[Role] = mapped_column(Integer, default=Role.GESTOR)
    sector_id: Mapped[Optional[int]] = mapped_column(ForeignKey("sectors.id"))
    sector: Mapped[Optional["Sector"]] = relationship(back_populates="users")
    created_procedures: Mapped[List["Procedure"]] = relationship("Procedure", foreign_keys="[Procedure.creator_id]", back_populates="creator")
    assigned_procedures: Mapped[List["Procedure"]] = relationship("Procedure", foreign_keys="[Procedure.assigned_id]", back_populates="assigned")


class Procedure(Base):
    __tablename__ = "procedures"
    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[Optional[str]] = mapped_column(Text)
    status: Mapped[ProcedureStatus] = mapped_column(Enum(ProcedureStatus), default=ProcedureStatus.PENDING)
    priority: Mapped[ProcedurePriority] = mapped_column(Enum(ProcedurePriority), default=ProcedurePriority.NORMAL)
    creator_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    assigned_id: Mapped[Optional[int]] = mapped_column(ForeignKey("users.id"))
    sector_id: Mapped[int] = mapped_column(ForeignKey("sectors.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    partido: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    partida: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    creator: Mapped["User"] = relationship("User", foreign_keys=[creator_id], back_populates="created_procedures")
    assigned: Mapped[Optional["User"]] = relationship("User", foreign_keys=[assigned_id], back_populates="assigned_procedures")
    sector: Mapped["Sector"] = relationship(back_populates="procedures")
    comments: Mapped[List["Comment"]] = relationship(back_populates="procedure", order_by="Comment.created_at", cascade="all, delete-orphan")
    logs: Mapped[List["ProcedureLog"]] = relationship(back_populates="procedure", cascade="all, delete-orphan")
    views: Mapped[List["ProcedureView"]] = relationship(back_populates="procedure", cascade="all, delete-orphan")


class ProcedureLog(Base):
    __tablename__ = "procedure_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    procedure_id: Mapped[int] = mapped_column(ForeignKey("procedures.id"))
    old_status: Mapped[Optional[ProcedureStatus]] = mapped_column(Enum(ProcedureStatus))
    new_status: Mapped[ProcedureStatus] = mapped_column(Enum(ProcedureStatus))
    changed_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    procedure: Mapped["Procedure"] = relationship(back_populates="logs")


class Comment(Base):
    __tablename__ = "comments"
    id: Mapped[int] = mapped_column(primary_key=True)
    procedure_id: Mapped[int] = mapped_column(ForeignKey("procedures.id"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    text: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    procedure: Mapped["Procedure"] = relationship(back_populates="comments")


class ProcedureView(Base):
    """Rastrea la última vez que un usuario vio la Seguimientode un trámite."""
    __tablename__ = "procedure_views"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    procedure_id: Mapped[int] = mapped_column(ForeignKey("procedures.id"))
    last_viewed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    procedure: Mapped["Procedure"] = relationship(back_populates="views")
    __table_args__ = (UniqueConstraint('user_id', 'procedure_id', name='_user_procedure_uc'),)


class SystemSetting(Base):
    __tablename__ = "system_settings"
    key: Mapped[str] = mapped_column(String(50), primary_key=True)
    value: Mapped[str] = mapped_column(String(255), nullable=False)


class ExportJob(Base):
    __tablename__ = 'export_jobs'
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    owner_id: Mapped[Optional[int]] = mapped_column(ForeignKey('users.id', ondelete='SET NULL'), index=True)
    filters: Mapped[dict] = mapped_column(JSON)
    timezone: Mapped[str] = mapped_column(String(100))
    include_tracking: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(String(20), default='queued', index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    rows_written: Mapped[int] = mapped_column(default=0)
    error: Mapped[Optional[str]] = mapped_column(String(255))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    snapshot_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class ExportMember(Base):
    __tablename__ = 'export_members'
    job_id: Mapped[str] = mapped_column(ForeignKey('export_jobs.id', ondelete='CASCADE'), primary_key=True)
    # No FK to procedures: deletion must not silently remove the permission manifest.
    procedure_id: Mapped[int] = mapped_column(primary_key=True)
