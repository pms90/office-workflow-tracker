"""Smoke test for an isolated, seeded API plus independently running worker.

API_BASE_URL must point to a disposable deployment seeded by init_db.py.
"""
import csv
import io
import json
import os
import time
import uuid
from http.cookiejar import CookieJar
from urllib.parse import urlencode
from urllib.request import Request, build_opener, HTTPCookieProcessor

base = os.environ['API_BASE_URL'].rstrip('/')
client = build_opener(HTTPCookieProcessor(CookieJar()))
login = Request(base + '/api/auth/login', data=urlencode({'username': 'admin', 'password': 'admin123'}).encode())
token = json.load(client.open(login))['access_token']


def request(path, body=None):
    headers = {'Authorization': 'Bearer ' + token}
    if body is not None:
        headers['Content-Type'] = 'application/json'
    return json.load(client.open(Request(base + path, headers=headers,
                                        data=json.dumps(body).encode() if body is not None else None)))


sectors = request('/api/auth/sectors')
title = 'Docker smoke ' + uuid.uuid4().hex
procedure = request('/api/procedures/', {'title': title, 'description': 'Worker separado', 'sector_id': sectors[0]['id']})
job = request('/api/exports/', {'filters': {'title': title}, 'include_tracking': True})
for _ in range(60):
    state = request('/api/exports/' + job['id'])
    if state['status'] in ('ready', 'failed'):
        break
    time.sleep(1)
assert state['status'] == 'ready', state
assert state['rows_written'] == 1, state
download = request('/api/exports/' + job['id'] + '/download', {})
with client.open(base + download['url']) as response:
    rows = list(csv.reader(io.StringIO(response.read().decode('utf-8-sig'))))
assert len(rows[0]) == 12 and rows[1][0] == title, rows
assert rows[1][7] == 'Worker separado', rows
assert request('/api/procedures/?title=' + title.replace(' ', '%20'))['items'][0]['id'] == procedure['id']
print('Docker E2E: real login, create, list, persisted job, separate worker, shared CSV, authenticated download OK')
