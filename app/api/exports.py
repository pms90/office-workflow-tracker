import os
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from jose import jwt, JWTError
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.db import get_db
from app.models.models import ExportJob, ExportMember, User, Procedure
from app.procedure_query import ProcedureFilters, configured_timezone, scoped_procedure_query

router = APIRouter()
EXPORT_DIR = Path(os.getenv('EXPORT_DIR', '/app/exports'))
TTL_HOURS = int(os.getenv('EXPORT_TTL_HOURS', '24'))


class ExportRequest(BaseModel):
    filters: ProcedureFilters
    include_tracking: bool = False


def owned_job(db, user, ident):
    job = db.get(ExportJob, ident)
    if not job or job.owner_id != user.id:
        raise HTTPException(404, 'Exportacion no encontrada')
    expiry = job.expires_at.replace(tzinfo=timezone.utc) if job.expires_at.tzinfo is None else job.expires_at
    if expiry <= datetime.now(timezone.utc):
        raise HTTPException(410, 'Exportacion vencida')
    return job


def download_allowed(db, user, job):
    if job.status != 'ready':
        raise HTTPException(409, 'Exportacion no disponible')
    visible = scoped_procedure_query(db, user).filter(Procedure.id == ExportMember.procedure_id).exists()
    if db.query(ExportMember).filter(ExportMember.job_id == job.id,
                                    ~visible).first():
        raise HTTPException(403, 'Los permisos sobre los tramites exportados cambiaron; genere otra exportacion')


@router.post('/', status_code=202)
def create_export(body: ExportRequest, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    # Serialize admissions per owner, including concurrent HTTP requests.
    db.query(User).filter(User.id == user.id).with_for_update().one()
    now = datetime.now(timezone.utc)
    if db.query(ExportJob).filter(ExportJob.owner_id == user.id, ExportJob.expires_at > now,
                                 ExportJob.status.in_(['queued', 'running'])).count() >= 2:
        raise HTTPException(429, 'Ya hay dos exportaciones pendientes')
    job = ExportJob(id=uuid.uuid4().hex, owner_id=user.id, filters=body.filters.model_dump(mode='json'),
                    timezone=configured_timezone(db), include_tracking=body.include_tracking,
                    expires_at=now + timedelta(hours=TTL_HOURS))
    db.add(job)
    db.commit()
    return {'id': job.id, 'status': job.status}


@router.get('/')
def list_exports(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return [job_info(job) for job in db.query(ExportJob).filter(ExportJob.owner_id == user.id,
            ExportJob.expires_at > datetime.now(timezone.utc)).order_by(ExportJob.created_at.desc()).limit(20)]


def job_info(job):
    return {key: getattr(job, key) for key in ('id', 'status', 'rows_written', 'attempts', 'error', 'snapshot_at', 'expires_at')}


@router.get('/{ident}')
def export_status(ident: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    return job_info(owned_job(db, user, ident))


@router.post('/{ident}/download')
def authorize_download(ident: str, request: Request, response: Response,
                       db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    job = owned_job(db, user, ident)
    download_allowed(db, user, job)
    path = f'/api/exports/{ident}/file'
    token = jwt.encode({'sub': str(user.id), 'job': ident, 'purpose': 'export-download', 'aud': 'export-download',
                        'exp': datetime.now(timezone.utc) + timedelta(minutes=2)},
                       settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    response.set_cookie('export_download', token, max_age=120, httponly=True,
                        secure=request.url.scheme == 'https', samesite='strict', path=path)
    return {'url': path}


@router.get('/{ident}/file')
def download_export(ident: str, request: Request, db: Session = Depends(get_db)):
    try:
        payload = jwt.decode(request.cookies.get('export_download', ''), settings.SECRET_KEY,
                             algorithms=[settings.ALGORITHM], audience='export-download')
        if payload.get('job') != ident or payload.get('purpose') != 'export-download':
            raise ValueError()
        user = db.get(User, int(payload['sub']))
        if not user:
            raise ValueError()
    except (JWTError, ValueError, KeyError) as exc:
        raise HTTPException(401, 'Descarga no autorizada') from exc
    job = owned_job(db, user, ident)
    download_allowed(db, user, job)
    path = EXPORT_DIR / f'{job.id}.csv'
    if not path.is_file():
        raise HTTPException(410, 'Archivo no disponible')
    return FileResponse(path, media_type='text/csv; charset=utf-8', filename=f'tramites_{job.created_at:%Y-%m-%d}.csv',
                        headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})
