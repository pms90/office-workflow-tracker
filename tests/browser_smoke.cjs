// Run with Playwright available through NODE_PATH (or a local installation).
const { chromium } = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');

(async () => {
    const browser = await chromium.launch({ executablePath: process.env.CHROME_PATH || undefined, headless: true });
    try {
        for (const viewport of [{ width: 1440, height: 1000 }, { width: 390, height: 844 }]) {
            const page = await browser.newPage({ viewport });
            const errors = [], listRequests = [], exports = [];
            const user = { id: 1, username: 'admin', role: 3, sector_id: 1 };
            const edits = [], alerts = [];
            let editFailure = false;
            page.on('dialog', async dialog => { alerts.push(dialog.message()); await dialog.accept(); });
            const procedure = id => ({ id, title: `Ref ${id}`, status: 'Pendiente', priority: 'NORMAL',
                assigned_id: 1, assigned_username: 'admin', sector_id: 1, unread_count: 1,
                created_at: '2026-09-10T03:00:00Z', updated_at: '2026-09-10T03:00:00Z' });
            page.on('pageerror', error => errors.push(error.message));
            await page.addInitScript(() => localStorage.setItem('access_token', 'browser-test'));
            await page.route('**/*', async route => {
                const url = new URL(route.request().url());
                const reply = data => route.fulfill({ json: data });
                if (url.hostname !== 'gestor.test') return route.abort();
                if (url.pathname === '/') return route.fulfill({ contentType: 'text/html', body: fs.readFileSync('static/index.html', 'utf8') });
                if (url.pathname === '/static/style.css') return route.fulfill({ contentType: 'text/css', body: fs.readFileSync('static/style.css', 'utf8') });
                if (url.pathname === '/api/auth/me') return reply(user);
                if (url.pathname === '/api/auth/users') return reply([user]);
                if (url.pathname === '/api/auth/users/1' && route.request().method() === 'PATCH') {
                    edits.push(route.request().postDataJSON());
                    if (editFailure) return route.abort();
                    Object.assign(user, edits.at(-1));
                    return reply(user);
                }
                if (url.pathname === '/api/settings/timezones') return reply(['America/Argentina/Buenos_Aires']);
                if (url.pathname === '/api/auth/sectors') return reply([{ id: 1, name: 'A' }]);
                if (url.pathname === '/api/settings/') return reply({ timezone: 'America/Argentina/Buenos_Aires' });
                if (url.pathname === '/api/procedures/') {
                    listRequests.push(url.searchParams);
                    if (url.searchParams.get('title') === 'slow') await new Promise(resolve => setTimeout(resolve, 700));
                    const items = url.searchParams.get('cursor') ? [procedure(1)] : [procedure(3), procedure(2)];
                    items.forEach(item => item.title += ' ' + (url.searchParams.get('title') || ''));
                    return reply({ items,
                        next_cursor: url.searchParams.get('cursor') ? null : 'page-two' });
                }
                if (url.pathname.endsWith('/detail')) return reply({ ...procedure(3), description: 'Detail from server' });
                if (url.pathname.endsWith('/tracking')) return reply({ comments: [], logs: [] });
                if (url.pathname.endsWith('/read')) return reply({ status: 'ok' });
                if (url.pathname === '/api/exports/') {
                    if (route.request().method() === 'POST') {
                        exports.push(route.request().postDataJSON());
                        return reply({ id: 'job', status: 'queued' });
                    }
                    return reply(exports.length ? [{ id: 'job', status: 'queued', rows_written: 0, attempts: 0 }] : []);
                }
                return route.fulfill({ status: 404, json: { detail: url.pathname } });
            });
            await page.goto('http://gestor.test/');
            await page.waitForFunction(() => document.getElementById('pageStatus').textContent.includes('Pagina 1'));
            await page.locator('#selectAllProcedures').check();
            await page.locator('#pageNext').click();
            await page.waitForFunction(() => document.getElementById('pageStatus').textContent.includes('Pagina 2'));
            assert.equal(await page.locator('#proceduresTableBody input:checked').count(), 0);
            assert.equal(listRequests.at(-1).get('cursor'), 'page-two');
            await page.locator('#pagePrevious').click();
            await page.waitForFunction(() => document.getElementById('pageStatus').textContent.includes('Pagina 1'));
            await page.locator('#proceduresTableBody .table-cell-title').first().click();
            await page.waitForFunction(() => document.getElementById('det-desc').textContent === 'Detail from server');
            await page.waitForTimeout(300);
            assert.equal(await page.locator('#commentSection').evaluate(el => el.classList.contains('hidden')), false);
            const reqCountBefore = listRequests.length;
            await page.locator('#filterId').fill('slow');
            await page.waitForTimeout(400);
            assert.equal(listRequests.length, reqCountBefore, 'Typing in filter should not trigger search');
            assert.equal(await page.locator('#commentSection').evaluate(el => el.classList.contains('hidden')), false, 'Detail should stay open while editing filter');
            await page.locator('#filterId').fill('fresh');
            await page.locator('#btnSearchProcedures').click();
            await page.waitForFunction(() => document.getElementById('pageStatus').textContent.includes('Pagina 1'));
            assert.equal(listRequests.at(-1).get('title'), 'fresh');
            assert.match(await page.locator('#proceduresTableBody .table-cell-title').first().textContent(), /fresh/);
            assert.equal(await page.locator('#commentSection').evaluate(el => el.classList.contains('hidden')), true);
            await page.locator('#pageSize').selectOption('100');
            await page.waitForFunction(() => document.getElementById('pageStatus').textContent.includes('Pagina 1'));
            assert.equal(listRequests.at(-1).get('limit'), '100');
            await page.locator('.btn-export').click();
            await page.locator('#exportStart').click();
            await page.waitForFunction(() => document.getElementById('exportJobs').textContent.includes('En cola'));
            assert.equal(exports[0].filters.title, 'fresh');
            assert.equal(Object.hasOwn(exports[0].filters, 'cursor'), false);
            await page.locator('#exportModal .btn-modal-cancel').click();
            await page.locator('.btn-export').click();
            await page.waitForFunction(() => document.getElementById('exportJobs').textContent.includes('En cola'));
            const pager = await page.locator('.procedure-pagination').boundingBox();
            assert(pager.width <= viewport.width, `Pager overflows at ${viewport.width}px`);
            await page.locator('#exportModal .btn-modal-cancel').click();
            await page.evaluate(() => switchTab('admin'));
            const editButton = page.locator('#adminUsersTableBody button').filter({ hasText: 'Editar' });
            await editButton.click();
            assert.equal(await page.locator('#adminUsername').inputValue(), 'admin');
            assert.equal(await page.locator('#adminPassword').inputValue(), '');
            assert.equal(await page.locator('#adminUserFormTitle').textContent(), 'Editar usuario: admin');
            assert.equal(await page.locator('#adminUsername').evaluate(el => el === document.activeElement), true);
            await page.locator('#adminUsername').fill('renamed');
            await page.locator('#adminUserSave').click();
            await page.waitForFunction(() => document.getElementById('adminUserSave').textContent === 'Crear usuario' && !document.getElementById('adminUserSave').disabled);
            assert.deepEqual(edits[0], { username: 'renamed', role: 3, sector_id: 1 });
            assert.equal(await page.locator('#userNameDisplay').textContent(), 'renamed');
            assert.match(await page.locator('#adminUsersTableBody').textContent(), /renamed/);
            await editButton.click();
            await page.locator('#adminUsername').fill('   ');
            await page.locator('#adminUserSave').click();
            assert.equal(edits.length, 1);
            assert.match(alerts.at(-1), /vacío/);
            await page.locator('#adminUsername').fill('retry');
            editFailure = true;
            await page.locator('#adminUserSave').click();
            await page.waitForFunction(() => !document.getElementById('adminUserSave').disabled);
            assert.match(alerts.at(-1), /conexión/);
            assert.equal(await page.locator('#adminUsername').inputValue(), 'retry');
            await page.locator('#adminUserCancel').click();
            assert.equal(await page.locator('#adminUsername').inputValue(), '');
            assert.equal(await page.locator('#adminUserSave').textContent(), 'Crear usuario');
            assert.deepEqual(errors, []);
            console.log(`Browser ${viewport.width}x${viewport.height}: pagination, selection, detail, filters, export state, user editing OK`);
            await page.close();
        }
    } finally { await browser.close(); }
})().catch(error => { console.error(error); process.exitCode = 1; });
