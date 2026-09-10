"""Dedicated PostgreSQL-backed CSV worker. No HTTP request generates the file."""
import csv
import logging
import math
import os
import time
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select, union_all, literal, cast, String, insert, tuple_, text
from sqlalchemy.orm import Session, joinedload

from app.db import engine, SessionLocal
from app.models.models import ExportJob, ExportMember, Procedure, ProcedureLog, Comment, User
from app.procedure_query import ProcedureFilters, filtered_query
from app.api.exports import EXPORT_DIR, TTL_HOURS

log = logging.getLogger(__name__)
BATCH_SIZE = 500
MAX_ATTEMPTS = 3
CONCURRENCY = max(1, int(os.getenv('EXPORT_CONCURRENCY', '2')))
MAX_BYTES = int(os.getenv('EXPORT_MAX_BYTES', str(2 * 1024**3)))
BASE_HEADERS = ['Referencia', 'Estado', 'Prioridad', 'Asignado', 'Fecha Inicio', 'D\u00edas Activo', 'Fecha Finalizaci\u00f3n', 'Descripci\u00f3n']
EVENT_HEADERS = ['Tipo Evento', 'Fecha Evento', 'Actor', 'Detalle']


def utc(dt):
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def csv_cell(value):
    # Prevent spreadsheet formula execution without changing ordinary CSV content.
    value = '' if value is None else str(value)
    if value != '-' and (value.lstrip().startswith(('=', '+', '-', '@')) or value.startswith(('\t', '\r'))):
        return "'" + value
    return value


def date_text(dt, zone, with_time=False):
    if dt is None:
        return ''
    local = utc(dt).astimezone(zone)
    result = f'{local.day}/{local.month}/{local.year}'
    return result + local.strftime(', %H:%M:%S') if with_time else result


def batch_events(db, ids):
    events = union_all(
        select(ProcedureLog.procedure_id.label('pid'), ProcedureLog.timestamp.label('stamp'),
               literal(0).label('kind'), ProcedureLog.id.label('eid'), literal('-').label('actor'),
               cast(ProcedureLog.old_status, String).label('old'), cast(ProcedureLog.new_status, String).label('new'),
               literal('').label('detail')).where(ProcedureLog.procedure_id.in_(ids)),
        select(Comment.procedure_id, Comment.created_at, literal(1), Comment.id,
               User.username, literal(''), literal(''), Comment.text).join(User, User.id == Comment.user_id)
        .where(Comment.procedure_id.in_(ids))
    ).subquery()
    statement = select(events).join(Procedure, Procedure.id == events.c.pid).order_by(
        Procedure.created_at.desc(), Procedure.id.desc(), events.c.stamp, events.c.kind, events.c.eid)
    return db.execute(statement.execution_options(yield_per=BATCH_SIZE))


def generate(ident):
    with SessionLocal() as control:
        job = control.get(ExportJob, ident)
        filters = ProcedureFilters.model_validate(job.filters)
        owner_id, tz, tracking = job.owner_id, job.timezone, job.include_tracking
    partial = EXPORT_DIR / f'{ident}.part'
    final = EXPORT_DIR / f'{ident}.csv'
    count = 0
    with engine.connect().execution_options(isolation_level='REPEATABLE READ') as conn, Session(bind=conn) as db:
        # First snapshot is established here, not at enqueue time. All batches and
        # tracking queries share it, including updates/deletes committed meanwhile.
        db.execute(text('SELECT pg_current_snapshot()'))
        started = db.scalar(select(text('transaction_timestamp()')))
        owner = db.get(User, owner_id) if owner_id is not None else None
        if owner is None:
            raise ValueError('Owner no longer exists')
        query = filtered_query(db, owner, filters, tz)
        db.query(ExportMember).filter(ExportMember.job_id == ident).delete(synchronize_session=False)
        db.execute(insert(ExportMember).from_select(['job_id', 'procedure_id'],
                   query.with_entities(literal(ident), Procedure.id).statement))
        with SessionLocal() as control:
            control.query(ExportJob).filter(ExportJob.id == ident).update({'snapshot_at': started, 'rows_written': 0})
            control.commit()
        zone = ZoneInfo(tz)
        cursor = None
        with partial.open('w', encoding='utf-8-sig', newline='') as output:
            writer = csv.writer(output, lineterminator='\n')
            writer.writerow(BASE_HEADERS + (EVENT_HEADERS if tracking else []))
            while True:
                page = query
                if cursor:
                    page = page.filter(tuple_(Procedure.created_at, Procedure.id) < tuple_(*cursor))
                procedures = page.options(joinedload(Procedure.assigned)).order_by(
                    Procedure.created_at.desc(), Procedure.id.desc()).limit(BATCH_SIZE).all()
                if not procedures:
                    break
                events = batch_events(db, [p.id for p in procedures]) if tracking else None
                iterator = iter(events) if events is not None else iter(())
                event = next(iterator, None)
                for p in procedures:
                    end = p.finished_at if p.status.value == 'Finalizado' and p.finished_at else started
                    base = [p.title, p.status.value, p.priority.value, p.assigned.username if p.assigned else '',
                            date_text(p.created_at, zone), math.ceil((utc(end) - utc(p.created_at)).total_seconds() / 86400),
                            date_text(p.finished_at, zone), p.description or '']
                    writer.writerow([csv_cell(v) for v in base] + ([''] * 4 if tracking else []))
                    while event is not None and event.pid == p.id:
                        labels = {'PENDING': 'Pendiente', 'IN_PROGRESS': 'En Proceso', 'STOPPED': 'Detenido', 'FINISHED': 'Finalizado'}
                        detail = event.detail if event.kind else f'{labels.get(event.old, "Creado")} \u2192 {labels[event.new]}'
                        writer.writerow([''] * 8 + [csv_cell(v) for v in [
                            'Comentario' if event.kind else 'Cambio de Estado', date_text(event.stamp, zone, True), event.actor, detail]])
                        if output.tell() > MAX_BYTES:
                            raise ValueError('Export exceeds EXPORT_MAX_BYTES')
                        event = next(iterator, None)
                    count += 1
                    if output.tell() > MAX_BYTES:
                        raise ValueError('Export exceeds EXPORT_MAX_BYTES')
                if events is not None:
                    events.close()
                cursor = (procedures[-1].created_at, procedures[-1].id)
                with SessionLocal() as control:
                    control.query(ExportJob).filter(ExportJob.id == ident).update({'rows_written': count})
                    control.commit()
                db.expunge_all()
            output.flush()
            os.fsync(output.fileno())
        db.commit()
    os.replace(partial, final)
    with SessionLocal() as control:
        control.query(ExportJob).filter(ExportJob.id == ident).update({
            'status': 'ready', 'rows_written': count, 'error': None,
            'expires_at': datetime.now(timezone.utc) + timedelta(hours=TTL_HOURS)})
        control.commit()


def job_lock(conn, ident, unlock=False):
    function = 'pg_advisory_unlock' if unlock else 'pg_try_advisory_lock'
    return conn.scalar(text(f'SELECT {function}(7811, hashtext(:id))'), {'id': ident})


def run_once():
    # Session advisory locks survive control commits and are released on process
    # death. Running jobs are then reclaimed, with a fresh snapshot per attempt.
    with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as locks:
        slot = next((i for i in range(CONCURRENCY) if locks.scalar(
            text('SELECT pg_try_advisory_lock(7810, :slot)'), {'slot': i})), None)
        if slot is None:
            return False
        try:
            with SessionLocal() as db:
                expired = [j.id for j in db.query(ExportJob).filter(ExportJob.expires_at <= datetime.now(timezone.utc)).limit(100)]
            for ident in expired:
                if job_lock(locks, ident):
                    try:
                        with SessionLocal() as db:
                            job = db.get(ExportJob, ident)
                            if not job or utc(job.expires_at) > datetime.now(timezone.utc):
                                continue
                        for suffix in ('part', 'csv'):
                            (EXPORT_DIR / f'{ident}.{suffix}').unlink(missing_ok=True)
                        with SessionLocal() as db:
                            db.query(ExportMember).filter(ExportMember.job_id == ident).delete()
                            db.query(ExportJob).filter(ExportJob.id == ident).delete()
                            db.commit()
                    finally:
                        job_lock(locks, ident, True)
            with SessionLocal() as db:
                candidates = [j.id for j in db.query(ExportJob).filter(ExportJob.status.in_(['queued', 'running']))
                              .order_by(ExportJob.created_at).limit(100)]
            for ident in candidates:
                if not job_lock(locks, ident):
                    continue
                try:
                    with SessionLocal() as db:
                        job = db.get(ExportJob, ident)
                        if not job or job.status not in ('queued', 'running'):
                            continue
                        if job.attempts >= MAX_ATTEMPTS:
                            job.status = 'failed'
                            job.error = 'Se agotaron los reintentos; genere otra exportacion'
                            db.commit()
                            continue
                        job.status = 'running'
                        job.attempts += 1
                        db.commit()
                    try:
                        generate(ident)
                    except Exception:
                        log.exception('Export failed: %s', ident)
                        (EXPORT_DIR / f'{ident}.part').unlink(missing_ok=True)
                        with SessionLocal() as db:
                            job = db.get(ExportJob, ident)
                            job.status = 'failed' if job.attempts >= MAX_ATTEMPTS else 'queued'
                            job.error = 'No se pudo generar el archivo; consulte el log del worker'
                            db.commit()
                    return True
                finally:
                    job_lock(locks, ident, True)
            return False
        finally:
            locks.execute(text('SELECT pg_advisory_unlock(7810, :slot)'), {'slot': slot})


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO)
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            run_once()
        except Exception:
            log.exception('Worker polling failed')
        time.sleep(2)
