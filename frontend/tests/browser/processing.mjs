import assert from 'node:assert/strict';
import { test } from 'node:test';
import { collectCoverage } from './coverage.mjs';

const path = '/api/stats/processing/';
const policies = '/api/channel/policies/';
const button = (scope, name) => scope.getByRole('button', { name, exact: true });
const toggle = (page, name) => page.getByRole('switch', { name, exact: true });
const item = (page, title) => page.locator('.mp-item').filter({ hasText: title });

function snapshot() {
  const trial = (id, status, choice = 'auto') => ({
    id,
    video: id,
    title: 'Trial ' + id,
    status,
    choice,
    target: 25,
    cuts: [],
  });
  return {
    revision: 7,
    zone: 'UTC',
    open: false,
    paused: false,
    trials_enabled: true,
    profiles: { standard: 'Standard', custom: 'Custom' },
    groups: ['Gaming'],
    plan: {
      enabled: true,
      start: '23:00',
      end: '05:00',
      days: [0],
      devices: ['cpu', 'gpu', 'gone'],
      parallel: 2,
      groups: { Gaming: 'standard' },
    },
    devices: [
      { id: 'cpu', name: 'CPU', load: null, memory: null },
      { id: 'gpu', name: 'Encoder A', load: 42, memory: '2 GiB', driver: '580', status: 'passed' },
      { id: 'broken', name: 'Encoder B', load: 0, status: 'failed', detail: 'Driver missing' },
      { id: 'spare', name: 'Encoder C', load: 0, status: 'untested' },
    ],
    jobs: [
      trial('first', 'queued'),
      trial('second', 'queued', 'gone'),
      trial('third', 'held'),
      {
        ...trial('fourth', 'running'),
        device: 'gpu',
        cuts: [{ saved: 23, quality: 95, passed: true }],
      },
      {
        ...trial('fifth', 'failed'),
        message: 'Trial interrupted',
        cuts: [{ saved: 7, quality: 80, passed: false }],
      },
    ],
    previews: {
      enabled: true,
      jobs: ['queued', 'running', 'interrupted'].map(status => ({
        key: status,
        status,
        title: 'Preview ' + status,
        video: 'video-' + status,
      })),
    },
  };
}

export function processingTests({ libraryPage, origin }) {
  async function open(t, data, intercept = () => undefined) {
    const writes = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/user/account/')
        return route.fulfill({ json: { id: 1, is_staff: true, groups: [] } });
      if (url.pathname !== path && url.pathname !== policies) return;
      const body = route.request().method() === 'POST' ? route.request().postDataJSON() : undefined;
      if (body) writes.push([url.pathname, body]);
      return intercept(route, url, body) ?? route.fulfill({ json: body ? {} : data });
    });
    await page.clock.install();
    await page.goto(origin + '/processing/');
    await page.getByRole('heading', { name: 'Media processing', exact: true }).waitFor();
    return { page, writes };
  }

  test('processing denies viewers before requesting queue details', async t => {
    const requests = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === path) {
        requests.push(route.request().method());
        return route.fulfill({ status: 403, json: { error: 'Denied' } });
      }
    });
    await page.goto(origin + '/processing/');
    await page.getByText('Administrator access required.').waitFor();
    assert.deepEqual(requests, []);
    await collectCoverage(page);
  });

  test('processing retains the queue during a failed refresh and recovers on the next poll', async t => {
    const data = snapshot();
    data.trials_enabled = false;
    data.plan.devices = ['gpu'];
    data.plan.enabled = false;
    data.gpu_warning = 'CPU only mode';
    let fail = false;
    const { page, writes } = await open(t, data, (route, url, body) => {
      if (fail) return route.fulfill({ status: 503, json: { error: 'Queue unavailable' } });
      if (body?.action === 'pause') data.paused = body.paused;
    });
    await page.getByText('CPU only mode').waitFor();
    await item(page, 'Preview queued')
      .getByText(/CPU disabled/)
      .waitFor();
    assert.equal(await page.getByText(/Trial queue/).count(), 0);
    await button(page, 'Pause new starts').click();
    await button(page, 'Resume queue').waitFor();
    fail = true;
    await page.clock.fastForward(10000);
    await page.getByText('Refresh failed. Queue unavailable').waitFor();
    assert.ok(await button(page, 'Resume queue').isVisible());
    data.gpu_warning = 'Hardware refreshed';
    fail = false;
    await page.clock.fastForward(10000);
    await page.getByText('Hardware refreshed').waitFor();
    assert.equal(await page.getByText(/Refresh failed/).count(), 0);
    await button(page, 'Resume queue').click();
    await button(page, 'Pause new starts').waitFor();
    assert.deepEqual(writes, [
      [path, { action: 'pause', paused: true }],
      [path, { action: 'pause', paused: false }],
    ]);
    await collectCoverage(page);
  });

  test('processing preserves search and prevents a trial when a selected encoder disappears', async t => {
    const data = snapshot();
    let unavailable = true;
    const { page, writes } = await open(t, data, (route, url, body) => {
      if (url.pathname === policies)
        return route.fulfill({ status: 409, json: { error: 'Policy changed' } });
      if (url.searchParams.has('q')) {
        if (unavailable)
          return route.fulfill({ status: 503, json: { error: 'Search unavailable' } });
        return route.fulfill({
          json: {
            revision: 3,
            rows: [
              { video: 'clip', channel: 'one', name: 'Channel', group: 'Gaming', title: 'Clip' },
            ],
          },
        });
      }
    });
    await page.locator('summary').filter({ hasText: 'Choose a library video' }).click();
    const query = page.getByLabel('Search library');
    await query.fill('clip');
    await query.press('Enter');
    await page.getByText('Search unavailable').waitFor();
    assert.equal(await query.inputValue(), 'clip');
    unavailable = false;
    await query.press('Enter');
    page.once('dialog', d => d.accept());
    await button(page, 'Apply Standard…').click();
    await page.getByText('Policy changed').waitFor();
    const encoder = page.getByRole('combobox', { name: 'Encoder' });
    await encoder.selectOption('gpu');
    data.devices = data.devices.filter(d => d.id !== 'gpu');
    await page.clock.fastForward(10000);
    await encoder
      .locator('option:checked')
      .filter({ hasText: 'Device unavailable' })
      .waitFor({ state: 'attached' });
    assert.ok(await button(page, 'Queue trial').isDisabled());
    await encoder.selectOption('auto');
    assert.ok(await button(page, 'Queue trial').isEnabled());
    assert.deepEqual(writes, [
      [policies, { action: 'apply', channels: ['one'], profile: 'standard', revision: 3 }],
    ]);
    await collectCoverage(page);
  });

  test('processing planner validates devices, times and days and keeps edits after a conflict', async t => {
    const data = snapshot();
    let conflict = true;
    const { page, writes } = await open(t, data, (route, url, body) => {
      if (body && conflict) return route.fulfill({ status: 409, json: { error: 'Plan changed' } });
      if (body) data.plan = body.plan;
    });
    await button(page, 'Overnight Planner').click();
    await page.getByText('1 waiting for unavailable devices.').waitFor();
    const save = button(page, 'Save plan');
    assert.ok(await toggle(page, 'Use Encoder B').isDisabled());
    await toggle(page, 'Use Offline GPU · gone').click();
    await toggle(page, 'Use Encoder A').click();
    await toggle(page, 'Use CPU').click();
    assert.ok(await save.isDisabled());
    await toggle(page, 'Use Encoder C').click();
    await toggle(page, 'Use CPU').click();
    await page.getByLabel('Parallel jobs').selectOption('2');
    await button(page, 'Mon').click();
    assert.ok(await save.isDisabled());
    await button(page, 'Tue').click();
    await page.getByLabel('Start', { exact: true }).fill('05:00');
    await page.getByText('Choose two different times.').waitFor();
    assert.ok(await save.isDisabled());
    await page.getByLabel('End', { exact: true }).fill('09:00');
    await page.getByText('Show types and default profiles').click();
    await page.getByLabel('Gaming').selectOption('custom');
    await save.click();
    await page.getByText('Plan changed', { exact: true }).waitFor();
    const expected = [
      path,
      {
        action: 'save',
        revision: 7,
        plan: {
          enabled: true,
          start: '05:00',
          end: '09:00',
          days: [1],
          devices: ['spare', 'cpu'],
          parallel: 2,
          groups: { Gaming: 'custom' },
        },
      },
    ];
    assert.deepEqual(writes, [expected]);
    conflict = false;
    await button(page, 'Live Queue').click();
    await button(page, 'Overnight Planner *').click();
    await save.click();
    await page.getByText('Plan saved.').waitFor();
    assert.deepEqual(writes, [expected, expected]);
    await toggle(page, 'Schedule processing').click();
    await page.getByText(/Disabling the window/).waitFor();
    await button(page, 'Discard unsaved edits').click();
    assert.equal(await page.getByLabel('End', { exact: true }).inputValue(), '09:00');
    await collectCoverage(page);
  });

  test('processing queue distinguishes held and blocked trials and retries interrupted previews', async t => {
    const data = snapshot();
    const { page, writes } = await open(t, data, (route, url, body) => {
      if (body?.action === 'pause') data.paused = body.paused;
      if (body?.action === 'previews') data.previews.enabled = body.enabled;
      if (body?.action === 'test-encoders')
        return route.fulfill({ json: { message: 'Encoders checked' } });
    });
    await item(page, 'Trial second')
      .getByText(/Device unavailable/)
      .waitFor();
    assert.equal(await page.getByLabel('Clips scored').getAttribute('value'), '1');
    await page.getByText(/Recent results/).click();
    await item(page, 'Trial fifth')
      .getByText(/80 VMAF · Review/)
      .waitFor();
    await button(item(page, 'Trial first'), 'Hold').click();
    await button(item(page, 'Trial third'), 'Resume').click();
    await button(item(page, 'Trial second'), 'Remove').click();
    await button(page, 'Pause new starts').click();
    await button(page, 'Resume queue').click();
    await button(item(page, 'Preview queued'), 'Remove').click();
    await page.getByText(/Preview history/).click();
    await button(page, 'Retry').click();
    await toggle(page, 'Timeline previews').click();
    await page.getByText(/Turning this on/).waitFor();
    await button(page, 'Test GPU encoders').click();
    await page.getByText('Encoders checked').waitFor();
    assert.deepEqual(
      writes,
      [
        { action: 'hold', id: 'first' },
        { action: 'resume', id: 'third' },
        { action: 'cancel', id: 'second' },
        { action: 'pause', paused: true },
        { action: 'pause', paused: false },
        { action: 'preview-remove', key: 'queued' },
        { action: 'preview-add', video: 'video-interrupted' },
        { action: 'previews', enabled: false },
        { action: 'test-encoders' },
      ].map(body => [path, body]),
    );
    await collectCoverage(page);
  });

  test('processing search protects archives and sends the selected profile, target and encoder', async t => {
    const row = {
      video: 'clip',
      title: 'Clip',
      channel: 'one',
      name: 'Channel',
      group: 'Gaming',
      source: 'tag',
    };
    const queries = [];
    const { page, writes } = await open(t, snapshot(), (route, url, body) => {
      if (url.pathname === policies) row.assigned = true;
      if (!body && url.searchParams.has('q')) {
        const q = url.searchParams.get('q');
        queries.push(q);
        return route.fulfill({
          json: {
            revision: 42,
            rows: q ? [row, { ...row, video: 'archive', protected: true, title: 'Locked' }] : [],
          },
        });
      }
    });
    await button(page, '35%').click();
    await page.getByText(/Choose a library video.*35%/).click();
    await button(page, 'Show recent').click();
    await page.getByText('No matching videos.').waitFor();
    await page.getByLabel('Search library').fill('Music & games');
    await page.getByLabel('Search library').press('Enter');
    const locked = item(page, 'Locked');
    await locked.getByText('Archive protected').waitFor();
    assert.equal(await locked.getByRole('button').count(), 0);
    const apply = button(page, 'Apply Standard…');
    page.once('dialog', d => d.dismiss());
    await apply.click();
    assert.deepEqual(writes, []);
    page.once('dialog', d => d.accept());
    await apply.click();
    await apply.waitFor({ state: 'detached' });
    assert.deepEqual(queries, ['', 'Music & games', 'Music & games']);
    await page.getByRole('combobox', { name: 'Encoder' }).selectOption('gpu');
    await button(page, 'Queue previews').click();
    await button(page, 'Queue trial').click();
    await page.getByText('Trial queued.').waitFor();
    assert.deepEqual(writes, [
      [policies, { action: 'apply', channels: ['one'], profile: 'standard', revision: 42 }],
      [path, { action: 'preview-add', video: 'clip' }],
      [path, { action: 'add', video: 'clip', target: 35, device: 'gpu' }],
    ]);
    await collectCoverage(page);
  });
}
