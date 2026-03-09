from typing import List, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.db import get_db
from app.models.models import User, Role, Procedure, ProcedureLog, ProcedureStatus, Comment, ProcedurePriority, ProcedureView
from app.schemas import procedure as procedure_schema
from app.api.deps import get_current_user, check_role

router = APIRouter()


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
    current_user: User = Depends(check_role([Role.BOSS]))
):
    stats = db.query(Procedure.status, func.count(Procedure.id)).group_by(Procedure.status).all()
    return {status.value: count for status, count in stats}


@router.get("/", response_model=List[procedure_schema.Procedure])
def read_procedures(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
    skip: int = 0,
    limit: int = 100
):
    query = db.query(Procedure)
    if current_user.role == Role.BOSS:
        pass 
    elif current_user.role == Role.MANAGER:
        query = query.filter(Procedure.sector_id == current_user.sector_id)
    else: 
        query = query.filter(Procedure.assigned_id == current_user.id)
        
    procedures = query.offset(skip).limit(limit).all()
    
    for p in procedures:
        # Inyectar username del asignado
        if p.assigned_id:
            assigned = db.query(User).filter(User.id == p.assigned_id).first()
            p.assigned_username = assigned.username if assigned else "Desconocido"
        
        # Inyectar username de los comentarios
        for c in p.comments:
            user = db.query(User).filter(User.id == c.user_id).first()
            c.username = user.username if user else "Desconocido"
        
        # Calcular notificaciones no leídas
        view = db.query(ProcedureView).filter(
            ProcedureView.user_id == current_user.id,
            ProcedureView.procedure_id == p.id
        ).first()
        
        last_viewed = view.last_viewed_at if view else datetime.min
        
        unread_logs = db.query(ProcedureLog).filter(
            ProcedureLog.procedure_id == p.id,
            ProcedureLog.timestamp > last_viewed,
            ProcedureLog.changed_by_id != current_user.id
        ).count()
        
        unread_comments = db.query(Comment).filter(
            Comment.procedure_id == p.id,
            Comment.created_at > last_viewed,
            Comment.user_id != current_user.id
        ).count()
        
        p.unread_count = unread_logs + unread_comments
            
    return procedures


@router.post("/{procedure_id}/read")
def mark_as_read(
    procedure_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    view = db.query(ProcedureView).filter(
        ProcedureView.user_id == current_user.id,
        ProcedureView.procedure_id == procedure_id
    ).first()
    
    if view:
        view.last_viewed_at = datetime.utcnow()
    else:
        view = ProcedureView(user_id=current_user.id, procedure_id=procedure_id)
        db.add(view)
    
    db.commit()
    return {"status": "ok"}


@router.post("/", response_model=procedure_schema.Procedure)
def create_procedure(
    *,
    db: Session = Depends(get_db),
    procedure_in: procedure_schema.ProcedureCreate,
    current_user: User = Depends(check_role([Role.MANAGER, Role.BOSS]))
):
    sector_id = procedure_in.sector_id
    if current_user.role == Role.MANAGER:
        sector_id = current_user.sector_id

    priority = procedure_in.priority
    if priority == ProcedurePriority.ALTA and current_user.role != Role.BOSS:
        priority = ProcedurePriority.NORMAL

    db_obj = Procedure(
        title=procedure_in.title,
        description=procedure_in.description,
        sector_id=sector_id,
        creator_id=current_user.id,
        assigned_id=procedure_in.assigned_id,
        priority=priority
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
    
    if current_user.role == Role.WORKER and procedure.assigned_id != current_user.id:
        raise HTTPException(status_code=403, detail="No tienes permiso para actualizar este trámite")

    if status_in.priority and status_in.priority != procedure.priority:
        if current_user.role != Role.BOSS:
            raise HTTPException(status_code=403, detail="Solo el Jefe de Área puede cambiar la prioridad")
        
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
            procedure.finished_at = datetime.utcnow()
        elif procedure.finished_at is not None:
            procedure.finished_at = None

    if 'assigned_id' in status_in.model_fields_set and status_in.assigned_id != procedure.assigned_id and current_user.role >= Role.MANAGER:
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
    
    if current_user.role == Role.WORKER and procedure.assigned_id != current_user.id:
        raise HTTPException(status_code=403, detail="No tienes permiso para comentar en este trámite")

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
    current_user: User = Depends(check_role([Role.MANAGER, Role.BOSS]))
):
    procedure = db.query(Procedure).filter(Procedure.id == procedure_id).first()
    if not procedure:
        raise HTTPException(status_code=404, detail="Trámite no encontrado")
    
    db.delete(procedure)
    db.commit()
    return {"status": "deleted"}
