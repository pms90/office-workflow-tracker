from typing import Generator, Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.db import get_db
from app.models.models import User, Role

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="api/auth/login")


def get_current_user(
    db: Session = Depends(get_db), token: str = Depends(oauth2_scheme)
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="No se pudo validar las credenciales",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        version = payload.get("token_version")
        subject = payload.get("sub")
        # Never interpret legacy usernames (including numeric ones) as user IDs.
        if type(version) is not int or version != 2:
            raise credentials_exception
        if not isinstance(subject, str) or not subject.isascii() or not subject.isdecimal():
            raise credentials_exception
        user_id = int(subject)
        if not 0 < user_id <= 2147483647:
            raise credentials_exception
    except (JWTError, ValueError):
        raise credentials_exception
    
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise credentials_exception
    return user


def check_role(roles: list[Role]):
    def role_verifier(user: User = Depends(get_current_user)):
        if user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="No tienes permisos suficientes para esta acción",
            )
        return user
    return role_verifier
