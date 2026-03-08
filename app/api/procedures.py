from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from sqlalchemy import func

from app.db import get_db
from app.models.models import User, Role, Procedure, ProcedureLog, ProcedureStatus, Comment
from app.schemas import procedure as procedure_schema
from app.api.deps import get_current_user, check_role

router = APIRouter()


def add_system_comment(db: Session, procedure_id: int, user_id: int, text: str):
    """Función auxiliar para registrar eventos del sistema en la bitácora."""
    db_comment = Comment(
        procedure_id=procedure_id,
        user_id=user_id,
        text=f"[SISTEMA] {text}"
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
    
    # RBAC: Filtrado por nivel
    if current_user.role == Role.BOSS:
        pass 
    elif current_user.role == Role.MANAGER:
        query = query.filter(Procedure.sector_id == current_user.sector_id)
    else: 
        query = query.filter(Procedure.assigned_id == current_user.id)
        
    procedures = query.offset(skip).limit(limit).all()
    
    # Inyectar el username en cada comentario (para que el esquema de Pydantic lo capture)
    for p in procedures:
        for c in p.comments:
            user = db.query(User).filter(User.id == c.user_id).first()
            c.username = user.username if user else "Desconocido"
            
    return procedures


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

    db_obj = Procedure(
        title=procedure_in.title,
        description=procedure_in.description,
        sector_id=sector_id,
        creator_id=current_user.id,
        assigned_id=procedure_in.assigned_id
    )
    db.add(db_obj)
    db.commit()
    db.refresh(db_obj)

    # Registro en Bitácora (Evento de Creación)
    add_system_comment(db, db_obj.id, current_user.id, f"Trámite iniciado por {current_user.username}")
    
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

    # Registro de Trazabilidad y Nota de Bitácora si cambia el estado
    if status_in.status and status_in.status != procedure.status:
        old_status = procedure.status
        new_status = status_in.status
        
        log_entry = ProcedureLog(
            procedure_id=procedure.id,
            old_status=old_status,
            new_status=new_status,
            changed_by_id=current_user.id
        )
        db.add(log_entry)
        
        # Nota Automática en Bitácora
        add_system_comment(db, procedure.id, current_user.id, f"Cambio de estado: {old_status} -> {new_status}")
        procedure.status = new_status

    # Registro de Re-asignación
    if status_in.assigned_id and status_in.assigned_id != procedure.assigned_id and current_user.role >= Role.MANAGER:
        assigned_user = db.query(User).filter(User.id == status_in.assigned_id).first()
        if assigned_user:
            add_system_comment(db, procedure.id, current_user.id, f"Re-asignado a: {assigned_user.username} por {current_user.username}")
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

    db_comment = Comment(
        procedure_id=procedure_id,
        user_id=current_user.id,
        text=comment_in.text
    )
    db.add(db_comment)
    db.commit()
    db.refresh(db_comment)
    
    # Inyectar username para la respuesta inmediata del frontend
    db_comment.username = current_user.username
    return db_comment
