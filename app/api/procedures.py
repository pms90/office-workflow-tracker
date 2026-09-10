from typing import List, Optional
from datetime import datetime, timedelta, timezone
from collections import defaultdict
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload, defer
from sqlalchemy import func, and_, or_
from app.procedure_query import (scoped_procedure_query, filtered_query, filter_params,
                                 configured_timezone, cursor_context, apply_cursor, encode_cursor, ProcedureFilters)

from app.db import get_db
from app.models.models import User, Role, Procedure, ProcedureLog, ProcedureStatus, Comment, ProcedurePriority, ProcedureView
from app.schemas import procedure as procedure_schema
from app.api.deps import get_current_user, check_role

router = APIRouter()


def to_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_admin(user: User) -> bool:
    return user.role == Role.ADMIN


def is_chief(user: User) -> bool:
    return user.role == Role.CHIEF


def is_sector_manager(user: User) -> bool:
    return user.role == Role.SECTOR_MANAGER


def is_gestor(user: User) -> bool:
    return user.role == Role.GESTOR


def can_view_all_groups(user: User) -> bool:
    return user.role in [Role.CHIEF, Role.ADMIN]


def can_assign_procedures(user: User) -> bool:
    return user.role in [Role.SECTOR_MANAGER, Role.CHIEF, Role.ADMIN]


def can_set_high_priority(user: User) -> bool:
    return user.role in [Role.CHIEF, Role.ADMIN]


def get_scoped_procedure_or_404(db: Session, current_user: User, procedure_id: int) -> Procedure:
    procedure = scoped_procedure_query(db, current_user).filter(Procedure.id == procedure_id).first()
    if not procedure:
        raise HTTPException(status_code=404, detail="Trámite no encontrado")
    return procedure


def can_manage_procedure(current_user: User, procedure: Procedure) -> bool:
    if can_view_all_groups(current_user):
        return True
    if is_sector_manager(current_user):
        return procedure.sector_id == current_user.sector_id
    if is_gestor(current_user):
        return procedure.assigned_id == current_user.id
    return False


def can_view_notification_for_procedure(current_user: User, procedure: Procedure) -> bool:
    if current_user.role in [Role.CHIEF, Role.ADMIN]:
        return True
    if is_sector_manager(current_user):
        return procedure.sector_id == current_user.sector_id
    if is_gestor(current_user):
        return procedure.assigned_id == current_user.id
    return False


def ensure_procedure_action_access(current_user: User, procedure: Procedure):
    if not can_manage_procedure(current_user, procedure):
        raise HTTPException(status_code=403, detail="Sin permiso para actuar sobre este trámite")


def validate_assigned_user(db: Session, current_user: User, assigned_id: Optional[int], procedure_sector_id: Optional[int] = None):
    if assigned_id is None:
        return None

    assigned_user = db.query(User).filter(User.id == assigned_id).first()
    if not assigned_user:
        raise HTTPException(status_code=404, detail="Usuario asignado no encontrado")
    if assigned_user.role != Role.GESTOR:
        raise HTTPException(status_code=400, detail="Solo se pueden asignar trámites a usuarios con rol Gestor")
    if procedure_sector_id is not None and assigned_user.sector_id != procedure_sector_id:
        raise HTTPException(status_code=400, detail="El responsable debe pertenecer al mismo grupo que el trámite")

    if is_gestor(current_user) and assigned_user.id != current_user.id:
        raise HTTPException(status_code=403, detail="No puedes asignar trámites a otros usuarios")
    if is_sector_manager(current_user) and assigned_user.sector_id != current_user.sector_id:
        raise HTTPException(status_code=403, detail="Solo puedes asignar trámites a gestores de tu grupo")

    return assigned_user


def add_system_comment(db: Session, procedure_id: int, user_id: int, text: str):
    db_comment = Comment(
        procedure_id=procedure_id,
        user_id=user_id,
        text=f"{text.replace('ProcedureStatus.PENDING', 'PENDIENTE').replace('ProcedureStatus.IN_PROGRESS', 'EN PROGRESO').replace('ProcedureStatus.COMPLETED', 'COMPLETADO').replace('ProcedurePriority.ALTA', 'ALTA').replace('ProcedurePriority.NORMAL', 'NORMAL').replace('ProcedurePriority.BAJA', 'BAJA').replace('ProcedureStatus.STOPPED', 'DETENIDO').replace('ProcedureStatus.FINISHED', 'FINALIZADO')}",
    )
    db.add(db_comment)


@router.get("/stats")
def read_procedure_stats(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    period: int = 30,
    sector_id: Optional[int] = None
):
    day_count = max(1, min(period, 365))
    today = datetime.now(timezone.utc).date()
    start_day = today - timedelta(days=day_count - 1)
    cutoff = datetime.combine(start_day, datetime.min.time(), tzinfo=timezone.utc)
    scoped_query = scoped_procedure_query(db, current_user)

    if sector_id is not None:
        if not can_view_all_groups(current_user) and current_user.sector_id != sector_id:
            raise HTTPException(status_code=403, detail="Sin permiso para consultar estadísticas de otro grupo")
        scoped_query = scoped_query.filter(Procedure.sector_id == sector_id)

    # Counts por estado
    status_rows = scoped_query.with_entities(Procedure.status, func.count(Procedure.id)).group_by(Procedure.status).all()
    status_counts = {s.value: c for s, c in status_rows}
    total = sum(status_counts.values())
    stock = (status_counts.get("Pendiente", 0) +
             status_counts.get("En Proceso", 0) +
             status_counts.get("Detenido", 0))

    # Trámites iniciados por día (último período)
    started_rows = scoped_query.with_entities(
        func.date(Procedure.created_at).label("day"),
        func.count(Procedure.id)
    ).filter(Procedure.created_at >= cutoff)\
     .group_by(func.date(Procedure.created_at))\
     .order_by(func.date(Procedure.created_at)).all()

    # Trámites finalizados por día (último período)
    finished_rows = scoped_query.with_entities(
        func.date(Procedure.finished_at).label("day"),
        func.count(Procedure.id)
    ).filter(
        Procedure.finished_at >= cutoff,
        Procedure.finished_at.isnot(None)
    ).group_by(func.date(Procedure.finished_at))\
     .order_by(func.date(Procedure.finished_at)).all()

    max_dt_utc = datetime.max.replace(tzinfo=timezone.utc)
    stock_rows = scoped_query.with_entities(
        Procedure.created_at,
        Procedure.finished_at
    ).filter(
        Procedure.created_at <= datetime.combine(today, datetime.max.time(), tzinfo=timezone.utc),
        func.coalesce(Procedure.finished_at, max_dt_utc) >= cutoff
    ).all()

    daily_stock = []
    for offset in range(day_count):
        day = start_day + timedelta(days=offset)
        day_end = datetime.combine(day, datetime.max.time(), tzinfo=timezone.utc)
        stock_count = sum(
            1
            for created_at, finished_at in stock_rows
            if to_utc(created_at) <= day_end and (finished_at is None or to_utc(finished_at) > day_end)
        )
        daily_stock.append({"date": day.isoformat(), "count": stock_count})

    # Promedio de días de resolución (solo finalizados con finished_at)
    avg_resolution = scoped_query.with_entities(
        func.avg(
            func.extract("epoch", Procedure.finished_at - Procedure.created_at) / 86400
        )
    ).filter(
        Procedure.status == ProcedureStatus.FINISHED,
        Procedure.finished_at.isnot(None)
    ).scalar()

    return {
        "status_counts": status_counts,
        "total": total,
        "stock": stock,
        "avg_resolution_days": round(float(avg_resolution), 1) if avg_resolution is not None else None,
        "daily_started":  [{"date": str(r[0]), "count": r[1]} for r in started_rows],
        "daily_finished": [{"date": str(r[0]), "count": r[1]} for r in finished_rows],
        "daily_stock": daily_stock,
    }


@router.get("/", response_model=procedure_schema.ProcedurePage)
def read_procedures(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    filters: ProcedureFilters = Depends(filter_params),
    cursor: Optional[str] = Query(None, max_length=1024),
    limit: int = Query(50, ge=1, le=100)
):
    tz = configured_timezone(db)
    context = cursor_context(current_user, filters, tz)
    query = apply_cursor(filtered_query(db, current_user, filters, tz), cursor, context)
    procedures = query.options(joinedload(Procedure.assigned), defer(Procedure.description)).order_by(
        Procedure.created_at.desc(), Procedure.id.desc()).limit(limit + 1).all()
    has_more = len(procedures) > limit
    procedures = procedures[:limit]
    proc_ids = [p.id for p in procedures]
    counts = defaultdict(int)
    # SQL aggregates return at most one count per procedure, never event histories.
    for model, actor, stamp in [(ProcedureLog, ProcedureLog.changed_by_id, ProcedureLog.timestamp),
                                 (Comment, Comment.user_id, Comment.created_at)]:
        if proc_ids:
            rows = db.query(model.procedure_id, func.count(model.id)).outerjoin(ProcedureView, and_(
                ProcedureView.procedure_id == model.procedure_id, ProcedureView.user_id == current_user.id
            )).filter(model.procedure_id.in_(proc_ids), actor != current_user.id,
                      or_(ProcedureView.id.is_(None), stamp > ProcedureView.last_viewed_at)
            ).group_by(model.procedure_id).all()
            for ident, count in rows:
                counts[ident] += count
    for p in procedures:
        p.unread_count = counts[p.id]
        p.assigned_username = p.assigned.username if p.assigned else None
    return {'items': procedures, 'next_cursor': encode_cursor(procedures[-1], context) if has_more else None}


@router.get('/{procedure_id}/detail', response_model=procedure_schema.ProcedureDetail)
def read_procedure_detail(procedure_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    procedure = get_scoped_procedure_or_404(db, current_user, procedure_id)
    procedure.assigned_username = procedure.assigned.username if procedure.assigned else None
    return procedure


@router.get("/{procedure_id}/tracking", response_model=procedure_schema.ProcedureTracking)
def get_procedure_tracking(
    procedure_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    procedure = get_scoped_procedure_or_404(db, current_user, procedure_id)

    # Batch: usernames de los comentarios en 1 query
    user_ids = {c.user_id for c in procedure.comments}
    users = {
        u.id: u.username
        for u in db.query(User).filter(User.id.in_(user_ids)).all()
    } if user_ids else {}
    for c in procedure.comments:
        c.username = users.get(c.user_id, "Desconocido")

    return procedure


@router.post("/{procedure_id}/read")
def mark_as_read(
    procedure_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_scoped_procedure_or_404(db, current_user, procedure_id)

    view = db.query(ProcedureView).filter(
        ProcedureView.user_id == current_user.id,
        ProcedureView.procedure_id == procedure_id
    ).first()
    
    if view:
        view.last_viewed_at = datetime.now(timezone.utc)
    else:
        view = ProcedureView(user_id=current_user.id, procedure_id=procedure_id, last_viewed_at=datetime.now(timezone.utc))
        db.add(view)
    
    db.commit()
    return {"status": "ok"}


@router.post("/", response_model=procedure_schema.Procedure)
def create_procedure(
    *,
    db: Session = Depends(get_db),
    procedure_in: procedure_schema.ProcedureCreate,
    current_user: User = Depends(get_current_user)
):
    sector_id = procedure_in.sector_id
    assigned_id = procedure_in.assigned_id

    if current_user.role in [Role.GESTOR, Role.SECTOR_MANAGER]:
        if not current_user.sector_id:
            raise HTTPException(
                status_code=400,
                detail="El usuario no tiene un grupo asignado para crear trámites"
            )
        sector_id = current_user.sector_id

    if is_gestor(current_user):
        assigned_id = current_user.id

    validate_assigned_user(db, current_user, assigned_id, sector_id)

    priority = procedure_in.priority
    if priority == ProcedurePriority.ALTA and not can_set_high_priority(current_user):
        priority = ProcedurePriority.NORMAL

    db_obj = Procedure(
        title=procedure_in.title,
        description=procedure_in.description,
        sector_id=sector_id,
        creator_id=current_user.id,
        assigned_id=assigned_id,
        status=ProcedureStatus.PENDING,
        priority=priority,
        partido=procedure_in.partido,
        partida=procedure_in.partida,
    )
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)

    add_system_comment(db, db_obj.id, current_user.id, f"Trámite iniciado por {current_user.username}. Prioridad: {db_obj.priority}")
    if db_obj.assigned_id:
        assigned_user = db.query(User).filter(User.id == db_obj.assigned_id).first()
        if assigned_user:
            add_system_comment(db, db_obj.id, current_user.id, f"Asignado inicialmente a: {assigned_user.username}")
    
    db.commit()
    db.refresh(db_obj)
    return db_obj


@router.patch("/{procedure_id}", response_model=procedure_schema.Procedure)
def update_procedure_status(
    *,
    db: Session = Depends(get_db),
    procedure_id: int,
    status_in: procedure_schema.ProcedureUpdate,
    current_user: User = Depends(get_current_user)
):
    procedure = db.query(Procedure).filter(Procedure.id == procedure_id).first()
    if not procedure:
        raise HTTPException(status_code=404, detail="Trámite no encontrado")

    ensure_procedure_action_access(current_user, procedure)

    if status_in.priority and status_in.priority != procedure.priority:
        if not can_set_high_priority(current_user):
            raise HTTPException(status_code=403, detail="Solo Jefe o Admin pueden cambiar la prioridad")
        
        old_p = procedure.priority
        new_p = status_in.priority
        procedure.priority = new_p
        add_system_comment(db, procedure.id, current_user.id, f"Prioridad actualizada: {old_p} -> {new_p}")

    if status_in.status and status_in.status != procedure.status:
        old_status = procedure.status
        new_status = status_in.status
        log_entry = ProcedureLog(procedure_id=procedure.id, old_status=old_status, new_status=new_status, changed_by_id=current_user.id)
        db.add(log_entry)
        add_system_comment(db, procedure.id, current_user.id, f"Cambio de estado: {old_status} -> {new_status}")
        procedure.status = new_status
        if new_status == ProcedureStatus.FINISHED:
            procedure.finished_at = datetime.now(timezone.utc)
        elif procedure.finished_at is not None:
            procedure.finished_at = None

    if 'assigned_id' in status_in.model_fields_set and status_in.assigned_id != procedure.assigned_id:
        if not can_assign_procedures(current_user):
            raise HTTPException(status_code=403, detail="No tienes permiso para reasignar este trámite")

        validate_assigned_user(db, current_user, status_in.assigned_id, procedure.sector_id)
        if status_in.assigned_id:
            assigned_user = db.query(User).filter(User.id == status_in.assigned_id).first()
            if assigned_user:
                add_system_comment(db, procedure.id, current_user.id, f"Re-asignado a: {assigned_user.username} por {current_user.username}")
        else:
            add_system_comment(db, procedure.id, current_user.id, f"Desasignado (Pool General) por {current_user.username}")
        procedure.assigned_id = status_in.assigned_id

    if status_in.title: procedure.title = status_in.title
    if status_in.description: procedure.description = status_in.description

    db.add(procedure)
    db.commit()
    db.refresh(procedure)
    return procedure


@router.post("/{procedure_id}/comments", response_model=procedure_schema.Comment)
def create_comment(
    *,
    db: Session = Depends(get_db),
    procedure_id: int,
    comment_in: procedure_schema.CommentCreate,
    current_user: User = Depends(get_current_user)
):
    procedure = db.query(Procedure).filter(Procedure.id == procedure_id).first()
    if not procedure:
        raise HTTPException(status_code=404, detail="Trámite no encontrado")

    ensure_procedure_action_access(current_user, procedure)

    db_comment = Comment(procedure_id=procedure_id, user_id=current_user.id, text=comment_in.text)
    db.add(db_comment)
    db.commit()
    db.refresh(db_comment)
    db_comment.username = current_user.username
    return db_comment


@router.delete("/{procedure_id}")
def delete_procedure(
    procedure_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_role([Role.SECTOR_MANAGER, Role.CHIEF, Role.ADMIN]))
):
    procedure = db.query(Procedure).filter(Procedure.id == procedure_id).first()
    if not procedure:
        raise HTTPException(status_code=404, detail="Trámite no encontrado")

    ensure_procedure_action_access(current_user, procedure)
    
    db.delete(procedure)
    db.commit()
    return {"status": "deleted"}
