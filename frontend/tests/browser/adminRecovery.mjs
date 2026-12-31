import assert from 'node:assert/strict';
import { test } from 'node:test';
import { collectCoverage } from './coverage.mjs';
import { button, send, staff } from './release.mjs';

export function adminRecoveryTests({
  inventoryPage,
  policyPage,
  libraryPage,
  origin,
  channel,
  videos,
}) {
  test('alpha notification trial distinguishes rejection from delivery before saving or deleting', async t => {
    const path = '/api/task/notification/';
    const target = 'json://example.invalid/fixture';
    const writes = [];
    let saved = false;
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/task/schedule/') return send(route, []);
      if (!url.pathname.startsWith(path)) return staff(route, url);
      const req = route.request();
      if (req.method() === 'GET')
        return send(
          route,
          saved ? { download_pending: { title: 'Downloading', urls: [target] } } : {},
        );
      writes.push([req.method(), url.pathname, req.postDataJSON()]);
      if (url.pathname === path + 'test/') {
        if (writes.length === 1) return send(route, { success: false, message: 'No delivery' });
        return send(route, { success: true, message: 'Fixture delivered' });
      }
      saved = req.method() === 'POST';
      return send(route, {});
    });
    await page.goto(origin + '/settings/scheduling/');
    const panel = page.locator('.settings-group').filter({ hasText: 'Add Notification URL' });
    const trial = button(panel, 'Test'),
      save = button(panel, 'Save');
    assert.ok(await trial.isDisabled());
    await panel.locator('select').selectOption('download_pending');
    assert.ok(await save.isDisabled());
    const input = panel.locator('[name=apprise-url]');
    await input.fill(target);
    await trial.click();
    await panel.getByText('No delivery').waitFor();
    assert.equal(saved, false);
    await trial.click();
    await panel.getByText('Fixture delivered').waitFor();
    await save.click();
    const remove = button(panel, 'Delete');
    await remove.waitFor();
    assert.equal(await input.inputValue(), '');
    await remove.click();
    await remove.waitFor({ state: 'detached' });
    const body = { task_name: 'download_pending', url: target };
    assert.deepEqual(writes, [
      ['POST', path + 'test/', body],
      ['POST', path + 'test/', body],
      ['POST', path, body],
      ['DELETE', path, body],
    ]);
    await collectCoverage(page);
  });

  test('alpha import options apply only to the import and backup and embedding use separate jobs', async t => {
    const writes = [];
    const { page } = await libraryPage(t, (route, url) => {
      const req = route.request();
      if (url.pathname === '/api/appsettings/backup/' && req.method() === 'GET')
        return send(route, []);
      if (req.method() === 'POST') {
        writes.push([url.pathname, req.postDataJSON()]);
        return send(route, { task_id: 'local' });
      }
      return staff(route, url);
    });
    await page.goto(origin + '/settings/actions/');
    for (const name of [
      'manual_prefer_local',
      'manual_ignore_error',
      'prefer_local',
      'ignore_error',
    ])
      await page.locator('[name=' + name + ']').click();
    for (const [name, notice] of [
      ['Start import', 'Processing import'],
      ['Start process', 'Processing video metadata'],
      ['Start backup', 'Backing up archive'],
    ]) {
      await button(page, name).click();
      await page.getByText(notice, { exact: true }).waitFor();
    }
    assert.deepEqual(writes, [
      ['/api/appsettings/manual-import/', { ignore_error: true, prefer_local: true }],
      ['/api/task/by-name/resync_metadata/', null],
      ['/api/appsettings/backup/', null],
    ]);
    await collectCoverage(page);
  });

  test('alpha API token visibility resets on revocation and snapshot creation is single shot', async t => {
    const writes = [];
    const { page } = await libraryPage(t, (route, url) => {
      const path = url.pathname;
      if (path === '/api/channel/policies/') return send(route, {}, 503);
      if (path === '/api/appsettings/config/')
        return send(route, {
          downloads: {},
          subscriptions: {},
          application: { enable_snapshot: true },
        });
      if (['/api/appsettings/token/', '/api/appsettings/snapshot/'].includes(path)) {
        const method = route.request().method();
        if (method !== 'GET') {
          writes.push([path, method]);
          return route.fulfill({ status: 204 });
        }
        if (path.endsWith('token/'))
          return send(route, { token: writes.length ? 'replacement' : 'fixture' });
        return send(route, {
          snapshots: Array.from({ length: 11 }, (_, i) => ({ id: 'trial-' + i, state: 'SUCCESS' })),
        });
      }
      return staff(route, url);
    });
    await page.goto(origin + '/settings/application/#sntegrations');
    const integrations = page.locator('#sntegrations');
    const field = integrations.locator('input[readonly]');
    await button(integrations, 'Show').click();
    assert.equal(await field.inputValue(), 'fixture');
    await button(integrations, 'Revoke').click();
    await field.waitFor({ state: 'detached' });
    await page.locator('#snapshots summary').click();
    const panel = page.locator('#snapshots');
    await button(panel, 'Load More').click();
    await button(panel, 'Load More').waitFor({ state: 'detached' });
    await button(panel, 'Create snapshot now').click();
    await panel
      .getByText(/Snapshot in progress/)
      .first()
      .waitFor();
    await button(panel, 'Create snapshot now').waitFor({ state: 'detached' });
    assert.deepEqual(writes, [
      ['/api/appsettings/token/', 'DELETE'],
      ['/api/appsettings/snapshot/', 'POST'],
    ]);
    await collectCoverage(page);
  });

  test('alpha job history limits live logs, expands chart steps and clears filters between runs', async t => {
    const active = {
      id: 'run-1',
      title: 'Current run',
      status: 'active',
      started: '100',
      updated: '209',
      detail: 'Processing',
      event_count: '102',
      percent: '40',
      last_issue: 'Connection interrupted',
    };
    const jobs = [
      active,
      {
        id: 'run-2',
        title: 'Earlier run',
        status: 'completed',
        started: '50',
        updated: '53',
        percent: '',
        event_count: '0',
        result: 'backup.zip',
      },
    ];
    const entries = [
      { stage: 'start', at: 100, text: 'Started export' },
      ...Array.from({ length: 100 }, (_, i) => ({
        stage: i === 0 ? 'interrupted' : 'saved',
        at: 101 + i,
        text: 'Saved item ' + i,
      })),
      { stage: 'retry', at: 209, text: 'Retry pending' },
    ];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/task/history/')
        return send(route, {
          jobs,
          events: url.searchParams.get('job') === active.id ? entries : [],
        });
      return staff(route, url);
    });
    await page.goto(origin + '/jobs/');
    await page.waitForURL('**/jobs/?job=run-1');
    await page.getByLabel('Current phase').waitFor();
    assert.equal(await page.getByLabel('Current phase').getAttribute('value'), '40');
    await button(page, 'Pause updates').click();
    await button(page, 'Event log (102)').click();
    const rows = page.getByLabel('Events, newest first').getByRole('listitem');
    assert.equal(await rows.count(), 100);
    assert.match(await rows.first().innerText(), /Retry pending/);
    await button(page, 'Show earlier events (2)').click();
    assert.equal(await rows.count(), 102);
    assert.match(await rows.last().innerText(), /Started export/);
    await page.getByLabel('Filter steps').selectOption('start');
    assert.equal(await rows.count(), 1);
    await button(page, 'Issues & retries (2)').click();
    // Keep pointer hover separate from keyboard focus as the chart scrolls into view.
    await page.mouse.move(0, 0);
    const bar = page
      .frameLocator('iframe[title="Interactive job steps"]')
      .getByRole('button', { name: 'Retry pending', exact: true });
    await bar.scrollIntoViewIfNeeded();
    await bar.focus();
    await page.getByText(/\+109s · Retry pending/).waitFor();
    await bar.click();
    await page.locator('details[open] summary:focus').getByText('Retry pending').waitFor();
    await page.getByLabel('Search this log').fill('missing');
    await page.getByText('No matches.').waitFor();
    assert.ok(await button(page, 'Save log').isDisabled());
    await page.getByRole('button', { name: /Earlier run/ }).click();
    await page.getByText('Waiting for the first step.').waitFor();
    assert.equal(await page.getByLabel('Search this log').inputValue(), '');
    assert.equal(await page.getByLabel('Current phase').count(), 0);
    await page.getByLabel('Search jobs').fill('unknown job');
    await page.getByText('No matching jobs.').waitFor();
    await collectCoverage(page);
  });

  test('channel limits distinguish unavailable counts from free space and cancel draft changes', async t => {
    const { page, panel, button, state, actions } = await policyPage(t);
    const url = origin + '/channel/' + channel.channel_id + '/about/';
    state.book.links[channel.channel_id] = {
      profile: 'gaming',
      follow_since: 1700000000,
      overrides: { saved_limit: 10 },
    };
    await page.goto(url);
    await panel.getByText(/Full. Further downloads will pause/).waitFor();
    await panel.getByText(/Following uploads published after/).waitFor();
    const limit = panel.getByLabel('Saved-video limit');
    await limit.fill('15');
    await panel.getByText(/3 spaces available/).waitFor();
    const future = panel.getByLabel(/Follow only future/);
    await future.uncheck();
    await panel.getByText(/next scan can queue older uploads/).waitFor();
    await button('Cancel').click();
    assert.equal(await limit.inputValue(), '10');
    assert.ok(await future.isChecked());
    assert.ok(await button('Save channel settings').isDisabled());
    await collectCoverage(page);
    delete state.book.inventory;
    await page.reload();
    await panel.getByText('Saved and pending totals unavailable.').waitFor();
    assert.equal(await panel.getByText(/spaces available|Full. Further/).count(), 0);
    assert.deepEqual(actions, []);
    await collectCoverage(page);
  });

  test('watched cleanup rejects invalid days and respects declined deletion before saving', async t => {
    const { page, panel, button, state, actions } = await policyPage(t);
    await page.goto(origin + '/channel/' + channel.channel_id + '/about/');
    await button('Retention').click();
    const days = panel.getByLabel('Days after watching');
    const save = button('Save channel settings');
    for (const value of ['0', '-1', '1.5']) {
      await days.fill(value);
      await panel.getByText(/Use a positive whole number/).waitFor();
      assert.ok(await save.isDisabled());
    }
    await days.fill('7');
    state.accept = false;
    const prompt = page.waitForEvent('dialog');
    await save.click();
    assert.match((await prompt).message(), /at least 7 days.*permanently deleted/);
    assert.deepEqual(actions, []);
    assert.equal(state.overwrites, undefined);
    await days.fill('');
    assert.ok(await save.isDisabled());
    await days.fill('14');
    state.accept = true;
    await save.click();
    await panel.getByText(/Channel options could not be verified/).waitFor();
    assert.deepEqual(state.overwrites, { autodelete_days: 14 });
    assert.equal(actions.length, 1);
    assert.equal(actions[0].channel, channel.channel_id);
    await collectCoverage(page);
  });

  test('linked profiles require consent and preserve drafts on cancelled actions', async t => {
    const { page, panel, button, state, actions } = await policyPage(t);
    state.book.links[channel.channel_id] = { profile: 'gaming', overrides: { limit: 2 } };
    state.book.originals.gaming = state.book.profiles.gaming;
    await page.goto(origin + '/settings/application/');
    await panel.getByText(/1 linked channels/).waitFor();
    assert.ok(await button('Delete unused profile').isDisabled());
    const name = panel.getByLabel('Profile name');
    await name.fill('New rules');
    state.accept = false;
    for (const action of ['New', 'Save profile', 'Reset to original']) {
      const prompt = page.waitForEvent('dialog');
      await button(action).click();
      assert.match((await prompt).message(), /unsaved profile edits|1 linked channels/);
      assert.equal(await name.inputValue(), 'New rules');
      assert.deepEqual(actions, []);
    }
    await button('Cancel').click();
    assert.equal(await name.inputValue(), 'Gaming');
    await button('New').click();
    assert.equal(await name.inputValue(), '');
    assert.ok(await button('Create profile').isDisabled());
    await button('Cancel').click();
    await name.fill('Approved');
    state.accept = true;
    await button('Save profile').click();
    await panel.getByText('Saved.', { exact: true }).waitFor();
    assert.equal(actions.length, 1);
    assert.equal(actions[0].id, 'gaming');
    assert.equal(actions[0].name, 'Approved');
    assert.equal(actions[0].rules.limit, 5);
    await collectCoverage(page);
  });

  test('alpha archive protection retry keeps the selection and excludes deselected channels', async t => {
    const { page, panel, button, state, actions } = await policyPage(t);
    state.book.links[channel.channel_id] = { archive: true };
    await page.goto(origin + '/settings/application/');
    await panel.getByText('Archive protection for multiple channels').click();
    await panel.getByRole('checkbox', { name: /Test channel.*Protected/ }).check();
    const other = panel.getByRole('checkbox', { name: /Music/ });
    await other.check();
    await other.uncheck();
    state.error = 'Revision conflict';
    await button('Remove protection (1)').click();
    await panel.getByText(/Revision conflict/).waitFor();
    state.error = '';
    await button('Remove protection (1)').click();
    await button('Remove protection (0)').waitFor();
    assert.deepEqual(actions[0], {
      action: 'bulk_archive',
      archive: false,
      revision: 7,
      channels: [channel.channel_id],
    });
    assert.deepEqual(actions[1], actions[0]);
    await collectCoverage(page);
  });

  test('alpha channel preview retains unsaved membership and age filters after a failed request', async t => {
    const { page, panel, button, state, actions } = await policyPage(t);
    await page.goto(origin + '/channel/' + channel.channel_id + '/about/');
    await panel.getByLabel('Reusable profile').selectOption('gaming');
    await panel.getByLabel('Include members-only').check();
    await panel.getByText(/Requires authorized access/).waitFor();
    await panel.getByLabel('Published within (days)').fill('14');
    state.error = 'Preview unavailable';
    await button('Preview uploads').click();
    await panel.getByText(/Preview unavailable/).waitFor();
    state.error = '';
    await button('Preview uploads').click();
    await panel.getByText('Old video', { exact: true }).waitFor();
    assert.deepEqual(
      actions.map(a => a.action),
      ['preview', 'preview'],
    );
    assert.deepEqual(actions[1], actions[0]);
    assert.equal(actions[0].rules.members, true);
    assert.equal(actions[0].rules.days, 14);
    assert.equal(actions[0].rules.limit, 5);
    assert.equal(state.overwrites, undefined);
    assert.deepEqual(state.book.links, {});
    await collectCoverage(page);
  });

  test('alpha partial channel inventories keep queue requests bound to the selected page and upload', async t => {
    const { page, requests, panel, urlRoot } = await inventoryPage(t);
    const pages = [];
    await page.route('**' + urlRoot + '*', route => {
      if (route.request().method() === 'POST') return send(route, {}, 202);
      const number = Number(new URL(route.request().url()).searchParams.get('page'));
      pages.push(number);
      const rows = Array.from({ length: number === 1 ? 25 : 1 }, (_, i) => ({
        state: 'unqueued',
        tab: 'videos',
        title: 'Clip ' + number + '-' + i,
        id: String(25 * (number - 1) + i).padStart(11, '0'),
      }));
      return send(route, {
        running: false,
        failed: false,
        snapshot: {
          checked: '2026-01-01',
          counts: { unqueued: 26 },
          total: 26,
          percent: 0,
          issues: ['Shorts unavailable'],
          matches: 26,
          rows,
        },
      });
    });
    await page.goto(origin + '/channel/' + channel.channel_id);
    await panel.locator('summary').click();
    await panel.getByText('Shorts unavailable').waitFor();
    await button(panel, 'Next').click();
    const open = panel.getByRole('button', { name: /Download options · Clip 2-0/ });
    await open.click();
    const dialog = panel.getByRole('dialog');
    await button(dialog, 'Cancel').click();
    assert.equal(requests.length, 0);
    await open.click();
    await button(dialog, 'Add to queue').click();
    await panel.getByRole('link', { name: 'View request' }).waitFor();
    assert.deepEqual(requests, [
      {
        path: urlRoot + 'missing/00000000025/',
        query: { mode: 'queue', state: '', page: '2' },
        data: { ids: ['00000000025'] },
      },
    ]);
    assert.ok(await button(panel, 'Next').isDisabled());
    await button(panel, 'Previous').click();
    await panel.getByRole('button', { name: /Download options · Clip 1-0$/ }).waitFor();
    assert.deepEqual(pages, [1, 2, 1]);
    await button(panel, 'Rescan inventory').click();
    await panel.getByText(/Could not confirm the scan/).waitFor();
    assert.equal(requests.length, 1);
    await collectCoverage(page);
  });

  test('alpha cleanup discards invalid previews and will not repeat an unconfirmed deletion', async t => {
    const { page, panel, button, state } = await policyPage(t);
    const writes = [];
    await page.route('**/api/channel/' + channel.channel_id + '/cleanup/', route => {
      const body = route.request().postDataJSON();
      writes.push(body);
      if (writes.length === 1) return send(route, { rows: [] });
      if (body.action === 'delete') return send(route, { deleted: [] });
      return route.fallback();
    });
    await page.goto(origin + '/channel/' + channel.channel_id + '/about/');
    const cleanup = panel.locator('.cvp-cleanup');
    await cleanup.locator('summary').click();
    const types = cleanup.getByLabel('Videos', { exact: true });
    await types.check();
    await types.uncheck();
    assert.ok(await button('Preview cleanup').isDisabled());
    await types.check();
    await cleanup.getByLabel('Watched only').uncheck();
    await button('Preview cleanup').click();
    await cleanup.getByText(/preview files/).waitFor();
    assert.equal(await button('Review deletion').count(), 0);
    await button('Preview cleanup').click();
    const first = cleanup.getByRole('checkbox', { name: /First/ });
    await first.check();
    await first.uncheck();
    await cleanup.getByRole('checkbox', { name: /Second/ }).check();
    await button('Review deletion').click();
    await button('Permanently delete 1').click();
    await cleanup.getByText(/Check the library before retrying/).waitFor();
    assert.equal(await button('Permanently delete 1').count(), 0);
    assert.equal(await first.count(), 0);
    assert.equal(writes[1].watched_only, false);
    assert.deepEqual(writes[2], {
      action: 'delete',
      ids: [videos[1].youtube_id],
      token: 'review-id',
    });
    assert.equal(writes.length, 3);
    assert.deepEqual(state.cleanup, [writes[1]]);
    await collectCoverage(page);
  });

  test('alpha comment purge requires a current token and reports an empty index after a conflict', async t => {
    const { page, panel, button } = await policyPage(t);
    const requests = [];
    const record = { channel: channel.channel_name, records: 1, comments: 5, videos: 1 };
    await page.route('**/api/channel/' + channel.channel_id + '/comments/', route => {
      requests.push(route.request().postDataJSON());
      if (requests.length === 1) return send(route, record);
      if (requests.length === 2) return send(route, { ...record, token: 'expired' });
      if (requests.length === 3) return send(route, { error: 'Preview expired' }, 409);
      return send(route, { ...record, records: 0, comments: 0, videos: 0 });
    });
    await page.goto(origin + '/channel/' + channel.channel_id + '/about/');
    await button('Comments').click();
    await button('Preview purge').click();
    await panel.getByText(/Preview unavailable/).waitFor();
    assert.equal(await button('Purge indexed comments').count(), 0);
    await button('Preview purge').click();
    await button('Purge indexed comments').click();
    await panel.getByText(/Preview expired/).waitFor();
    await button('Preview purge').click();
    await panel.getByText(/No indexed comments/).waitFor();
    assert.equal(await button('Purge indexed comments').count(), 0);
    assert.deepEqual(requests, [
      { action: 'preview' },
      { action: 'preview' },
      { action: 'purge', token: 'expired' },
      { action: 'preview' },
    ]);
    await collectCoverage(page);
  });

  test('alpha download history resets outcome and page when a recorded window replaces a day report', async t => {
    const window = {
      id: 19,
      zone: 'UTC',
      start: '2026-01-01T00:00:00Z',
      end: '2026-01-01T02:00:00Z',
    };
    const queries = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname !== '/api/stats/history/') return staff(route, url);
      const q = Object.fromEntries(url.searchParams);
      queries.push(q);
      const empty = q.window === '19';
      const item = {
        id: +q.page,
        provider: 'youtube',
        media_id: '11111111111',
        channel: 'Creator',
        title: 'Attempt ' + q.page,
        started: window.start,
        finished: window.end,
        media_size: 0,
        outcome: 'failed',
        reason: 'unavailable',
        retry: false,
      };
      const series = [0, 1].map(i => ({
        date:
          q.period === '1' ? String(Date.parse(window.start) + i * 3600000) : '2026-01-0' + (1 + i),
        count: 1,
        media_size: 0,
      }));
      return send(route, {
        window: empty ? window : null,
        windows: [window],
        series: empty ? [] : series,
        zone: 'UTC',
        page_size: 1,
        items: empty ? [] : [item],
        summary: {
          attempts: empty ? 0 : 2,
          failed: empty ? 0 : 2,
          unfinished: 0,
          saved: 0,
          retries: 0,
          media_size: 0,
        },
      });
    });
    await page.goto(origin + '/overview/?report=history');
    const scope = page.getByLabel('History period or download window');
    await page.getByText('Attempt 1', { exact: true }).waitFor();
    await scope.selectOption('p1');
    await page.getByLabel('Inspect hour').waitFor();
    await page.getByRole('button', { name: /Failed.*2/ }).click();
    await button(page, 'Next').click();
    await page.getByText('Attempt 2', { exact: true }).waitFor();
    await button(page, 'Previous').click();
    await page.getByText('Attempt 1', { exact: true }).waitFor();
    await button(page, 'Next').click();
    await page.getByText('Attempt 2', { exact: true }).waitFor();
    assert.deepEqual(queries.at(-1), { window: '0', period: '1', outcome: 'failed', page: '2' });
    await scope.selectOption('w19');
    await page.getByText('No attempts recorded for this period.').waitFor();
    assert.deepEqual(queries.at(-1), { window: '19', period: '7', outcome: 'attempts', page: '1' });
    assert.equal(await button(page, 'Next').count(), 0);
    await collectCoverage(page);
  });
}
