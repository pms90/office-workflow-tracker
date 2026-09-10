"""Idempotent PostgreSQL migration; run before starting API and workers."""
from sqlalchemy import text
from app.db import engine
from app.models.models import Base


def migrate():
    Base.metadata.create_all(engine)
    # Concurrent indexes also work for populated installations without blocking writes.
    with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as conn:
        conn.execute(text('CREATE EXTENSION IF NOT EXISTS pg_trgm'))
        for name, table, columns, method in [
            ('ix_proc_cursor', 'procedures', 'created_at DESC, id DESC', 'btree'),
            ('ix_proc_sector_cursor', 'procedures', 'sector_id, created_at DESC, id DESC', 'btree'),
            ('ix_proc_assigned_cursor', 'procedures', 'assigned_id, created_at DESC, id DESC', 'btree'),
            ('ix_proc_status_cursor', 'procedures', 'status, created_at DESC, id DESC', 'btree'),
            ('ix_proc_sector_status_cursor', 'procedures', 'sector_id, status, created_at DESC, id DESC', 'btree'),
            ('ix_proc_assigned_status_cursor', 'procedures', 'assigned_id, status, created_at DESC, id DESC', 'btree'),
            ('ix_proc_title_trgm', 'procedures', 'title gin_trgm_ops', 'gin'),
            ('ix_user_name_trgm', 'users', 'username gin_trgm_ops', 'gin'),
            ('ix_logs_proc_time', 'procedure_logs', 'procedure_id, timestamp, id', 'btree'),
            ('ix_comments_proc_time', 'comments', 'procedure_id, created_at, id', 'btree'),
        ]:
            valid = conn.scalar(text('SELECT i.indisvalid FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE c.relname = :name'), {'name': name})
            if valid is False:
                conn.execute(text(f'DROP INDEX CONCURRENTLY {name}'))
            conn.execute(text(f'CREATE INDEX CONCURRENTLY IF NOT EXISTS {name} ON {table} USING {method} ({columns})'))


if __name__ == '__main__':
    migrate()
