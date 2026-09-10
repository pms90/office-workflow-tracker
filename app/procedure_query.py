"""Shared permission scope, filters and keyset pagination."""
import base64
import hashlib
import json
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional, List, Literal
from zoneinfo import ZoneInfo

from fastapi import HTTPException, Query
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import tuple_

from app.models.models import Procedure, User, Role, ProcedureStatus, SystemSetting
from app.schemas.settings import DEFAULT_TIMEZONE


class ProcedureFilters(BaseModel):
    title: str = Field(default='', max_length=200)
    assigned: str = Field(default='', max_length=50)
    sector_id: Optional[int] = Field(default=None, gt=0)
    statuses: List[ProcedureStatus] = Field(default_factory=list, max_length=4)
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    view: Literal['monitor', 'assigned'] = 'monitor'

    @model_validator(mode='after')
    def dates_ordered(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError('Fecha desde posterior a fecha hasta')
        if any(value and value.year in (1, 9999) for value in (self.date_from, self.date_to)):
            raise ValueError('Fecha fuera de rango')
        return self


def filter_params(title: str = Query('', max_length=200),
                  assigned: str = Query('', max_length=50),
                  sector_id: Optional[int] = Query(None, gt=0),
                  statuses: List[ProcedureStatus] = Query(default=[]),
                  date_from: Optional[date] = None, date_to: Optional[date] = None,
                  view: Literal['monitor', 'assigned'] = 'monitor'):
    try:
        return ProcedureFilters(**locals())
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


def configured_timezone(db):
    setting = db.get(SystemSetting, 'timezone')
    return setting.value if setting else DEFAULT_TIMEZONE


def scoped_procedure_query(db, user):
    query = db.query(Procedure)
    if user.role in (Role.ADMIN, Role.CHIEF):
        return query
    if user.role == Role.SECTOR_MANAGER:
        return query.filter(Procedure.sector_id == user.sector_id)
    return query.filter(Procedure.assigned_id == user.id)


def filtered_query(db, user, filters, tz):
    query = scoped_procedure_query(db, user)
    if filters.view == 'assigned':
        query = query.filter(Procedure.assigned_id == user.id)
    if filters.title.strip():
        query = query.filter(Procedure.title.ilike('%' + escape_like(filters.title.strip()) + '%', escape='\\'))
    if filters.assigned.strip():
        query = query.filter(Procedure.assigned.has(User.username.ilike('%' + escape_like(filters.assigned.strip()) + '%', escape='\\')))
    if filters.sector_id is not None:
        query = query.filter(Procedure.sector_id == filters.sector_id)
    if filters.statuses:
        query = query.filter(Procedure.status.in_(filters.statuses))
    zone = ZoneInfo(tz)
    if filters.date_from:
        query = query.filter(Procedure.created_at >= datetime.combine(filters.date_from, time.min, zone).astimezone(timezone.utc))
    if filters.date_to:
        query = query.filter(Procedure.created_at < datetime.combine(filters.date_to + timedelta(days=1), time.min, zone).astimezone(timezone.utc))
    return query


def escape_like(value):
    return value.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')


def cursor_context(user, filters, tz):
    raw = [user.id, user.role, user.sector_id, filters.model_dump(mode='json'), tz]
    return hashlib.sha256(json.dumps(raw, sort_keys=True).encode()).hexdigest()


def encode_cursor(procedure, context):
    return base64.urlsafe_b64encode(json.dumps([procedure.created_at.isoformat(), procedure.id, context]).encode()).decode()


def apply_cursor(query, cursor, context):
    if not cursor:
        return query
    try:
        stamp, ident, saved_context = json.loads(base64.b64decode(cursor, altchars=b'-_', validate=True))
        dt = datetime.fromisoformat(stamp)
        if saved_context != context or type(ident) is not int or ident <= 0 or dt.tzinfo is None:
            raise ValueError()
    except (ValueError, TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(422, 'Cursor invalido o filtros modificados') from exc
    return query.filter(tuple_(Procedure.created_at, Procedure.id) < tuple_(dt, ident))
