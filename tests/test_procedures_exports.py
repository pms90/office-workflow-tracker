"""Integration tests, only against an explicitly supplied disposable PostgreSQL DB.

TEST_DATABASE_URL=postgresql://... python -m unittest discover -s tests -v
The suite creates/drops all application tables in that database.
"""
import csv
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

if not os.getenv('TEST_DATABASE_URL'):
    raise unittest.SkipTest('Set TEST_DATABASE_URL to an EMPTY disposable PostgreSQL database')
os.environ['DATABASE_URL'] = os.environ['TEST_DATABASE_URL']

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text, event
from app.db import engine, SessionLocal
from app.models.models import (Base, Sector, User, Role, Procedure, ProcedureStatus,
                               Comment, ProcedureLog, ProcedureView, ExportJob, ExportMember, SystemSetting)
from app.api import procedures, exports
from app.api.deps import get_current_user
from app import export_worker as worker
from app.migrate import migrate


class IntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        Base.metadata.drop_all(engine)
        migrate()
        migrate()  # Existing databases, including indexes, are idempotent.
        cls.temp = tempfile.TemporaryDirectory()
        exports.EXPORT_DIR = worker.EXPORT_DIR = Path(cls.temp.name)
        app = FastAPI()
        app.include_router(procedures.router, prefix='/api/procedures')
        app.include_router(exports.router, prefix='/api/exports')
        cls.app = app
        cls.client = TestClient(app)

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.temp.cleanup()
        Base.metadata.drop_all(engine)
        engine.dispose()

    def setUp(self):
        with engine.begin() as conn:
            conn.execute(text('TRUNCATE export_members, export_jobs, procedure_views, comments, procedure_logs, procedures, users, sectors, system_settings RESTART IDENTITY CASCADE'))
        with SessionLocal() as db:
            db.add_all([Sector(id=1, name='A'), Sector(id=2, name='B')])
            db.flush()
            db.add_all([User(id=i, username=name, hashed_password='unused', role=role, sector_id=sector)
                        for i, name, role, sector in [(1, 'admin', Role.ADMIN, 1), (2, 'manager', Role.SECTOR_MANAGER, 1),
                                                     (3, 'gestor', Role.GESTOR, 1), (4, 'other', Role.GESTOR, 2),
                                                     (5, 'chief', Role.CHIEF, None)]])
            db.commit()
        self.as_user(1)

    def as_user(self, ident):
        def override():
            with SessionLocal() as db:
                return db.get(User, ident)
        self.app.dependency_overrides[get_current_user] = override

    def seed(self, count=125):
        stamp = datetime(2026, 9, 10, 3, tzinfo=timezone.utc)
        with SessionLocal() as db:
            db.add_all([Procedure(id=i, title=f'Ref {i}', description='Description, "quoted"\nnext line',
                                  creator_id=1, sector_id=1 if i % 2 else 2,
                                  assigned_id=3 if i % 2 else 4, created_at=stamp,
                                  status=ProcedureStatus.PENDING) for i in range(1, count + 1)])
            db.commit()

    def create_job(self, filters=None, tracking=False):
        response = self.client.post('/api/exports/', json={'filters': filters or {}, 'include_tracking': tracking})
        self.assertEqual(response.status_code, 202, response.text)
        return response.json()['id']

    def test_cursor_pages_permissions_and_validation(self):
        self.seed()
        response = self.client.get('/api/procedures/')
        self.assertEqual(response.status_code, 200, response.text)
        first = response.json()
        self.assertEqual(len(first['items']), 50)
        self.assertNotIn('description', first['items'][0])
        ids = [p['id'] for p in first['items']]
        cursor = first['next_cursor']
        # Insert ahead of the cursor cannot cause duplicate rows on the next page.
        with SessionLocal() as db:
            db.add(Procedure(id=126, title='New', creator_id=1, assigned_id=3, sector_id=1))
            db.commit()
        while cursor:
            page = self.client.get('/api/procedures/', params={'cursor': cursor}).json()
            ids += [p['id'] for p in page['items']]
            cursor = page['next_cursor']
        self.assertEqual(ids, list(range(125, 0, -1)))
        for params in ({'limit': 0}, {'limit': 101}, {'cursor': 'invalid'}, {'statuses': 'bad'},
                       {'date_from': '2026-09-12', 'date_to': '2026-09-10'},
                       {'cursor': first['next_cursor'], 'title': 'changed'}):
            self.assertEqual(self.client.get('/api/procedures/', params=params).status_code, 422)
        for user, expected in [(2, 1), (3, 1), (4, 2)]:
            self.as_user(user)
            page = self.client.get('/api/procedures/', params={'limit': 100}).json()
            self.assertTrue(all(p['sector_id'] == expected for p in page['items']))
        self.as_user(5)
        self.assertEqual(len(self.client.get('/api/procedures/').json()['items']), 50)
        self.assertEqual(self.client.get('/api/procedures/', params={'view': 'assigned'}).json()['items'], [])

    def test_filters_dates_unread_detail(self):
        self.seed(3)
        stamp = datetime(2026, 9, 10, 3, tzinfo=timezone.utc)
        with SessionLocal() as db:
            db.get(Procedure, 1).title = 'Literal %_ Case'
            db.get(Procedure, 2).created_at = stamp - timedelta(seconds=1)
            db.add(ProcedureView(user_id=1, procedure_id=1, last_viewed_at=stamp))
            db.add_all([Comment(procedure_id=1, user_id=3, text='event', created_at=stamp + timedelta(seconds=offset)) for offset in (-1, 0, 1, 2)])
            db.add(Comment(procedure_id=1, user_id=1, text='own', created_at=stamp + timedelta(seconds=3)))
            db.add(ProcedureLog(procedure_id=1, changed_by_id=3, new_status=ProcedureStatus.PENDING, timestamp=stamp + timedelta(seconds=1)))
            db.commit()
        page = self.client.get('/api/procedures/', params={'title': '%_ cASE', 'assigned': 'GEST', 'sector_id': 1,
                               'statuses': 'Pendiente', 'date_from': '2026-09-10', 'date_to': '2026-09-10'}).json()
        self.assertEqual([p['id'] for p in page['items']], [1])
        self.assertEqual(page['items'][0]['unread_count'], 3)
        date_page = self.client.get('/api/procedures/', params={'date_to': '2026-09-09'}).json()
        self.assertEqual([p['id'] for p in date_page['items']], [2])
        self.assertIn('Description', self.client.get('/api/procedures/1/detail').json()['description'])
        self.as_user(4)
        self.assertEqual(self.client.get('/api/procedures/1/detail').status_code, 404)

    def test_full_csv_tracking_download_and_revocation(self):
        self.seed(125)
        with SessionLocal() as db:
            db.add_all([Comment(procedure_id=i, user_id=3, text='=HYPERLINK("bad")') for i in range(1, 126)])
            db.add(ProcedureLog(procedure_id=1, changed_by_id=1, new_status=ProcedureStatus.PENDING))
            db.commit()
        ident = self.create_job(tracking=True)
        with patch.object(worker, 'BATCH_SIZE', 20):
            self.assertTrue(worker.run_once())
        state = self.client.get(f'/api/exports/{ident}').json()
        self.assertEqual(state['status'], 'ready', state)
        self.assertEqual(state['rows_written'], 125)
        self.assertEqual(self.client.get(f'/api/exports/{ident}/file').status_code, 401)
        response = self.client.post(f'/api/exports/{ident}/download')
        self.assertEqual(response.status_code, 200, response.text)
        download_token = response.cookies.get('export_download')
        self.app.dependency_overrides.clear()
        try:
            self.assertEqual(self.client.get('/api/procedures/').status_code, 401)
            self.assertEqual(self.client.get('/api/procedures/', headers={'Authorization': f'Bearer {download_token}'}).status_code, 401)
        finally:
            self.as_user(1)
        response = self.client.get(response.json()['url'])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.content.startswith(b'\xef\xbb\xbf'))
        rows = list(csv.reader(response.content.decode('utf-8-sig').splitlines()))
        self.assertEqual(len(rows), 252)
        self.assertEqual(len(rows[0]), 12)
        self.assertTrue(any(row[-1].startswith("'=HYPERLINK") for row in rows))
        with SessionLocal() as db:
            db.delete(db.get(Procedure, 2))
            db.commit()
        self.assertEqual(self.client.get(f'/api/exports/{ident}/file').status_code, 403)
        self.as_user(4)
        self.assertEqual(self.client.get(f'/api/exports/{ident}').status_code, 404)
        self.assertEqual(self.client.post(f'/api/exports/{ident}/download').status_code, 404)
        self.as_user(3)
        owned = self.create_job({'view': 'assigned'})
        worker.run_once()
        with SessionLocal() as db:
            db.get(Procedure, 1).assigned_id = 4
            db.commit()
        self.assertEqual(self.client.post(f'/api/exports/{owned}/download').status_code, 403)

    def test_snapshot_across_batches_and_bounded_queries(self):
        self.seed(65)
        with SessionLocal() as db:
            db.add(Comment(procedure_id=1, user_id=3, text='BEFORE SNAPSHOT'))
            db.commit()
        ident = self.create_job(tracking=True)
        statements = []
        changed = False

        def observe(conn, cursor, statement, parameters, context, executemany):
            nonlocal changed
            statements.append(statement)
            if statement.startswith('UPDATE export_jobs SET rows_written') and not changed:
                changed = True
                with SessionLocal() as db:
                    db.get(Procedure, 1).title = 'CHANGED AFTER SNAPSHOT'
                    db.query(Comment).filter(Comment.procedure_id == 1).update({'text': 'AFTER SNAPSHOT'})
                    db.add(Comment(procedure_id=1, user_id=3, text='INSERTED AFTER SNAPSHOT'))
                    db.add(Procedure(id=66, title='INSERTED AFTER SNAPSHOT', creator_id=1, sector_id=1))
                    db.commit()
        event.listen(engine, 'after_cursor_execute', observe)
        try:
            with patch.object(worker, 'BATCH_SIZE', 20):
                worker.run_once()
        finally:
            event.remove(engine, 'after_cursor_execute', observe)
        with (worker.EXPORT_DIR / f'{ident}.csv').open(encoding='utf-8-sig', newline='') as file:
            rows = list(csv.reader(file))
        self.assertEqual(len(rows), 67)
        self.assertEqual(rows[-2][0], 'Ref 1')
        self.assertEqual(rows[-1][-1], 'BEFORE SNAPSHOT')
        self.assertFalse(any('AFTER SNAPSHOT' in ' '.join(row) for row in rows))
        self.assertLess(len(statements), 55)

    def test_daylight_saving_date_boundaries(self):
        self.seed(3)
        with SessionLocal() as db:
            db.add(SystemSetting(key='timezone', value='America/New_York'))
            db.get(Procedure, 1).created_at = datetime(2026, 3, 8, 5, tzinfo=timezone.utc)
            db.get(Procedure, 2).created_at = datetime(2026, 3, 9, 3, 59, 59, tzinfo=timezone.utc)
            db.get(Procedure, 3).created_at = datetime(2026, 3, 9, 4, tzinfo=timezone.utc)
            db.commit()
        page = self.client.get('/api/procedures/', params={'date_from': '2026-03-08', 'date_to': '2026-03-08'}).json()
        self.assertEqual([p['id'] for p in page['items']], [2, 1])

    def test_recovery_concurrency_retries_and_cleanup(self):
        self.seed(2)
        first = self.create_job()
        second = self.create_job()
        self.assertEqual(self.client.post('/api/exports/', json={'filters': {}}).status_code, 429)
        with engine.connect().execution_options(isolation_level='AUTOCOMMIT') as locks:
            worker.job_lock(locks, first)
            try:
                self.assertTrue(worker.run_once())
                self.assertEqual(self.client.get(f'/api/exports/{first}').json()['status'], 'queued')
                self.assertEqual(self.client.get(f'/api/exports/{second}').json()['status'], 'ready')
            finally:
                worker.job_lock(locks, first, True)
        with SessionLocal() as db:
            job = db.get(ExportJob, first)
            job.status = 'running'  # Simulate process death after claim.
            job.attempts = 1
            db.commit()
        self.assertTrue(worker.run_once())
        self.assertEqual(self.client.get(f'/api/exports/{first}').json()['attempts'], 2)
        failing = self.create_job()
        with self.assertLogs(worker.log, level='ERROR'), patch.object(worker, 'generate', side_effect=RuntimeError('test retry')):
            for _ in range(3):
                worker.run_once()
        self.assertEqual(self.client.get(f'/api/exports/{failing}').json()['status'], 'failed')
        with SessionLocal() as db:
            db.get(ExportJob, first).expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            db.commit()
        self.assertEqual(self.client.get(f'/api/exports/{first}').status_code, 410)
        worker.run_once()
        self.assertFalse((worker.EXPORT_DIR / f'{first}.csv').exists())
        with SessionLocal() as db:
            self.assertIsNone(db.get(ExportJob, first))
            self.assertEqual(db.query(ExportMember).filter_by(job_id=first).count(), 0)

    @unittest.skipUnless(os.getenv('RUN_SCALE_TEST') == '1', 'Set RUN_SCALE_TEST=1 for one million rows')
    def test_million_rows(self):
        started = time.monotonic()
        with engine.begin() as conn:
            conn.execute(text("""
                INSERT INTO procedures (id, title, description, status, priority, creator_id,
                    assigned_id, sector_id, created_at, updated_at)
                SELECT i, 'Scale ' || i, 'Scale description', 'PENDING', 'NORMAL', 1, 3, 1,
                    TIMESTAMPTZ '2026-09-10 03:00:00+00' - i * INTERVAL '1 second', now()
                FROM generate_series(1, 1000000) i
            """))
            conn.execute(text('ANALYZE procedures'))
        seeded = time.monotonic()
        response = self.client.get('/api/procedures/', params={'limit': 100})
        self.assertEqual(len(response.json()['items']), 100)
        from app.procedure_query import encode_cursor, cursor_context, ProcedureFilters, configured_timezone
        with SessionLocal() as db:
            context = cursor_context(db.get(User, 1), ProcedureFilters(), configured_timezone(db))
            cursor = encode_cursor(db.get(Procedure, 900000), context)
        deep_start = time.monotonic()
        deep = self.client.get('/api/procedures/', params={'cursor': cursor}).json()
        deep_elapsed = time.monotonic() - deep_start
        self.assertEqual(deep['items'][0]['id'], 900001)
        ident = self.create_job()
        worker.run_once()
        state = self.client.get(f'/api/exports/{ident}').json()
        self.assertEqual(state['status'], 'ready', state)
        self.assertEqual(state['rows_written'], 1000000)
        auth_start = time.monotonic()
        response = self.client.post(f'/api/exports/{ident}/download')
        self.assertEqual(response.status_code, 200, response.text)
        auth_elapsed = time.monotonic() - auth_start
        with (worker.EXPORT_DIR / f'{ident}.csv').open(encoding='utf-8-sig', newline='') as output:
            self.assertEqual(sum(1 for _ in csv.reader(output)), 1000001)
        print(f'\nScale: seed={seeded-started:.2f}s; deep page={deep_elapsed:.3f}s; authorization={auth_elapsed:.3f}s; '
              f'export+verification={time.monotonic()-seeded:.2f}s; '
              f'CSV={(worker.EXPORT_DIR / (ident + ".csv")).stat().st_size} bytes')


if __name__ == '__main__':
    unittest.main()
