from datetime import timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session, joinedload

from app.core import security
from app.core.config import settings
from app.db import get_db
from app.models.models import User, Role, Sector, Procedure
from app.schemas import user as user_schema
from app.schemas.token import Token
from app.api.deps import get_current_user, check_role

router = APIRouter()


def _attach_sector_name(user: User) -> User:
    user.sector_name = user.sector.name if user.sector else None
    return user


def _query_visible_users(db: Session, current_user: User):
    query = db.query(User).options(joinedload(User.sector)).order_by(User.username.asc())

    if current_user.role == Role.ADMIN:
        return query
    if current_user.role == Role.CHIEF:
        return query.filter(User.role == Role.GESTOR)
    if current_user.role == Role.SECTOR_MANAGER:
        return query.filter(User.role == Role.GESTOR, User.sector_id == current_user.sector_id)

    return query.filter(User.id == current_user.id)


def validate_user_role_and_sector(db: Session, role: Role, sector_id: Optional[int]):
    if role in [Role.GESTOR, Role.SECTOR_MANAGER] and sector_id is None:
        raise HTTPException(
            status_code=400,
            detail="Los roles operativos (Gestor y Encargado de Sector) requieren un grupo asignado"
        )
    if sector_id is not None:
        sector = db.query(Sector).filter(Sector.id == sector_id).first()
        if not sector:
            raise HTTPException(status_code=404, detail="Grupo no encontrado")


@router.post("/login", response_model=Token)
def login_access_token(
    db: Session = Depends(get_db), form_data: OAuth2PasswordRequestForm = Depends()
):
    user = db.query(User).filter(User.username == form_data.username).first()
    if not user or not security.verify_password(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario o contraseña incorrectos",
            headers={"WWW-Authenticate": "Bearer"},
        )
    
    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    return {
        "access_token": security.create_access_token(
            {"sub": str(user.id), "token_version": 2}, expires_delta=access_token_expires
        ),
        "token_type": "bearer",
    }


@router.get("/me", response_model=user_schema.User)
def read_user_me(
    current_user: User = Depends(get_current_user)
):
    return _attach_sector_name(current_user)


@router.get("/users", response_model=List[user_schema.User])
def read_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    users = _query_visible_users(db, current_user).all()
    return [_attach_sector_name(user) for user in users]


@router.post("/signup", response_model=user_schema.User)
def create_user(
    *,
    db: Session = Depends(get_db),
    user_in: user_schema.UserCreate,
    current_user: User = Depends(check_role([Role.ADMIN]))
):
    user = db.query(User).filter(User.username == user_in.username).first()
    if user:
        raise HTTPException(
            status_code=400,
            detail="El nombre de usuario ya está registrado",
        )

    validate_user_role_and_sector(db, user_in.role, user_in.sector_id)
    
    db_user = User(
        username=user_in.username,
        hashed_password=security.get_password_hash(user_in.password),
        role=user_in.role,
        sector_id=user_in.sector_id,
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return _attach_sector_name(db_user)


@router.get("/sectors", response_model=List[user_schema.Sector])
def read_sectors(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return db.query(Sector).order_by(Sector.name.asc()).all()


@router.post("/users", response_model=user_schema.User)
def admin_create_user(
    *,
    db: Session = Depends(get_db),
    user_in: user_schema.UserCreate,
    current_user: User = Depends(check_role([Role.ADMIN]))
):
    existing_user = db.query(User).filter(User.username == user_in.username).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="El nombre de usuario ya está registrado")

    validate_user_role_and_sector(db, user_in.role, user_in.sector_id)

    db_user = User(
        username=user_in.username,
        hashed_password=security.get_password_hash(user_in.password),
        role=user_in.role,
        sector_id=user_in.sector_id,
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return _attach_sector_name(db_user)


@router.patch("/users/{user_id}", response_model=user_schema.User)
def admin_update_user(
    *,
    user_id: int,
    db: Session = Depends(get_db),
    user_in: user_schema.UserUpdate,
    current_user: User = Depends(check_role([Role.ADMIN]))
):
    db_user = db.query(User).options(joinedload(User.sector)).filter(User.id == user_id).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")

    if user_in.role is not None and db_user.id == current_user.id and user_in.role != Role.ADMIN:
        raise HTTPException(status_code=400, detail="No puedes cambiar tu propio rol de administrador")

    if user_in.username and user_in.username != db_user.username:
        existing_user = db.query(User).filter(User.username == user_in.username, User.id != user_id).first()
        if existing_user:
            raise HTTPException(status_code=400, detail="El nombre de usuario ya está registrado")
        db_user.username = user_in.username

    target_role = user_in.role if user_in.role is not None else db_user.role
    target_sector_id = user_in.sector_id if 'sector_id' in user_in.model_fields_set else db_user.sector_id
    validate_user_role_and_sector(db, target_role, target_sector_id)

    if 'sector_id' in user_in.model_fields_set:
        db_user.sector_id = user_in.sector_id

    if user_in.role is not None:
        db_user.role = user_in.role
    if user_in.password:
        db_user.hashed_password = security.get_password_hash(user_in.password)

    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return _attach_sector_name(db_user)


@router.delete("/users/{user_id}")
def admin_delete_user(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_role([Role.ADMIN]))
):
    db_user = db.query(User).filter(User.id == user_id).first()
    if not db_user:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    if db_user.id == current_user.id:
        raise HTTPException(status_code=400, detail="No puedes eliminar tu propio usuario")

    db.delete(db_user)
    db.commit()
    return {"status": "deleted"}


@router.post("/sectors", response_model=user_schema.Sector)
def admin_create_sector(
    *,
    db: Session = Depends(get_db),
    sector_in: user_schema.SectorCreate,
    current_user: User = Depends(check_role([Role.ADMIN]))
):
    existing_sector = db.query(Sector).filter(Sector.name == sector_in.name).first()
    if existing_sector:
        raise HTTPException(status_code=400, detail="El grupo ya existe")

    sector = Sector(name=sector_in.name)
    db.add(sector)
    db.commit()
    db.refresh(sector)
    return sector


@router.patch("/sectors/{sector_id}", response_model=user_schema.Sector)
def admin_update_sector(
    *,
    sector_id: int,
    db: Session = Depends(get_db),
    sector_in: user_schema.SectorUpdate,
    current_user: User = Depends(check_role([Role.ADMIN]))
):
    sector = db.query(Sector).filter(Sector.id == sector_id).first()
    if not sector:
        raise HTTPException(status_code=404, detail="Grupo no encontrado")

    existing_sector = db.query(Sector).filter(Sector.name == sector_in.name, Sector.id != sector_id).first()
    if existing_sector:
        raise HTTPException(status_code=400, detail="Ya existe otro grupo con ese nombre")

    sector.name = sector_in.name
    db.add(sector)
    db.commit()
    db.refresh(sector)
    return sector


@router.delete("/sectors/{sector_id}")
def admin_delete_sector(
    sector_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(check_role([Role.ADMIN]))
):
    sector = db.query(Sector).filter(Sector.id == sector_id).first()
    if not sector:
        raise HTTPException(status_code=404, detail="Grupo no encontrado")

    has_users = db.query(User).filter(User.sector_id == sector_id).first() is not None
    has_procedures = db.query(Procedure).filter(Procedure.sector_id == sector_id).first() is not None
    if has_users or has_procedures:
        raise HTTPException(status_code=400, detail="No puedes eliminar un grupo con usuarios o trámites asociados")

    db.delete(sector)
    db.commit()
    return {"status": "deleted"}
