from datetime import timedelta
from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from app.core import security
from app.core.config import settings
from app.db import get_db
from app.models.models import User, Role
from app.schemas import user as user_schema
from app.schemas.token import Token
from app.api.deps import get_current_user

router = APIRouter()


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
            {"sub": user.username}, expires_delta=access_token_expires
        ),
        "token_type": "bearer",
    }


@router.get("/me", response_model=user_schema.User)
def read_user_me(
    current_user: User = Depends(get_current_user)
):
    return current_user


@router.get("/users", response_model=List[user_schema.User])
def read_users(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # El administrador o encargado pueden ver la lista de usuarios
    return db.query(User).all()


@router.post("/signup", response_model=user_schema.User)
def create_user(
    *,
    db: Session = Depends(get_db),
    user_in: user_schema.UserCreate
):
    user = db.query(User).filter(User.username == user_in.username).first()
    if user:
        raise HTTPException(
            status_code=400,
            detail="El nombre de usuario ya está registrado",
        )
    
    db_user = User(
        username=user_in.username,
        hashed_password=security.get_password_hash(user_in.password),
        role=user_in.role,
        sector_id=user_in.sector_id,
    )
    db.add(db_user)
    db.commit()
    db.refresh(db_user)
    return db_user
