import assert from 'node:assert/strict';
import { test } from 'node:test';
import { collectCoverage } from './coverage.mjs';

import { button, send, staff } from './release.mjs';

export function settingsTests({ libraryPage, origin, channelPath }) {
  async function settings(t, intercept) {
    const downloads = {
      format: null,
      format_sort: null,
      limit_speed: null,
      limit_percent: null,
      limit_reference_mbps: null,
      throttledratelimit: null,
      pot_provider_url: null,
      autodelete_days: null,
    };
    const writes = [];
    const subscriptions = {};
    const { page } = await libraryPage(t, (route, url) => {
      const path = url.pathname;
      if (path === '/api/user/account/') return send(route, { id: 1, is_staff: true, groups: [] });
      if (path === '/api/channel/policies/') return send(route, {}, 503);
      if (path === '/api/appsettings/config/') {
        if (route.request().method() === 'POST') {
          const change = route.request().postDataJSON();
          writes.push(change);
          Object.assign(downloads, change.downloads);
          Object.assign(subscriptions, change.subscriptions);
        }
        return send(route, { downloads, subscriptions, application: { enable_cast: false } });
      }
      return intercept(route, path, route.request().method());
    });
    await page.clock.install();
    await page.goto(origin + '/settings/application/');
    return { page, writes };
  }

  test('page help follows navigation without exposing IDs, searches or playback state', async t => {
    const { page } = await libraryPage(t, staff);
    const link = page.locator('aside').getByRole('link', { name: /^Page help/ });
    await page.goto(origin + '/library/?q=private-query#personal');
    await link.waitFor();
    const guide = new URL(await link.getAttribute('href'));
    assert.equal(guide.origin, 'https://github.com');
    assert.match(
      guide.pathname,
      /^\/JasonBaron\/channelvault\/blob\/(?:develop|[a-f0-9]{12})\/docs\/help\/library\.md$/,
    );
    assert.equal(guide.search + guide.hash, '');
    assert.equal(await link.getAttribute('target'), '_blank');
    assert.match(await link.getAttribute('rel'), /noreferrer/);
    const directory = new URL('.', guide);
    await page.locator('aside a[href="/search/"]').click();
    // The URL changes before React commits the new screen and its sidebar.
    await page.getByRole('heading', { name: 'Search', exact: true }).waitFor();
    assert.equal(await link.getAttribute('href'), new URL('search.md', directory).href);
    await page.goto(origin + channelPath + '?filter=private');
    await link.waitFor();
    assert.equal(await link.getAttribute('href'), new URL('channels.md', directory).href);
    await page.setViewportSize({ width: 375, height: 740 });
    await button(page, 'Open navigation').click();
    const mobile = page
      .getByRole('dialog', { name: 'Navigation' })
      .getByRole('link', { name: /^Page help/ });
    await mobile.waitFor();
    assert.equal(await mobile.getAttribute('href'), new URL('channels.md', directory).href);
    await collectCoverage(page);
  });

  test('settings help opens the matching section without submitting changes', async t => {
    const { page, writes } = await settings(t, () => undefined);
    const panel = page.locator('#subscriptions');
    await panel.locator('summary').click();
    const guide = panel.getByRole('link', { name: /^Subscription Scan help/ });
    await guide.waitFor();
    assert.match(await guide.getAttribute('href'), /\/application\.md#subscription-scan$/);
    assert.equal(await guide.getAttribute('target'), '_blank');
    assert.match(await guide.getAttribute('rel'), /noreferrer/);
    await page.locator('#downloads summary').click();
    const downloadHelp = page.getByRole('link', { name: /^Downloads help/ });
    assert.match(await downloadHelp.getAttribute('href'), /\/application\.md#downloads$/);
    assert.deepEqual(writes, []);
    await collectCoverage(page);
  });

  test('playlist refresh windows persist separately and reset without changing page size', async t => {
    const { page, writes } = await settings(t, () => undefined);
    const panel = page.locator('#subscriptions');
    await panel.locator('summary').click();
    const subscribed = panel.getByLabel('Subscribed playlists (hours)');
    const other = panel.getByLabel('Other channel playlists (hours)');
    for (const [field, hours] of [
      [subscribed, '2'],
      [other, '24'],
    ]) {
      await field.fill(hours);
      await button(panel, 'Update').click();
      await button(panel, 'Update').waitFor({ state: 'hidden' });
    }
    await page.reload();
    await panel.locator('summary').click();
    assert.equal(await subscribed.inputValue(), '2');
    assert.equal(await other.inputValue(), '24');
    const row = panel
      .locator('.settings-box-wrapper')
      .filter({ has: page.locator('#playlist-hours') });
    await button(row, 'Reset').click();
    await button(row, 'Reset').waitFor({ state: 'hidden' });
    assert.equal(await subscribed.inputValue(), '');
    assert.equal(await other.inputValue(), '24');
    assert.deepEqual(writes, [
      { subscriptions: { playlist_refresh_hours: 2 } },
      { subscriptions: { channel_playlist_refresh_hours: 24 } },
      { subscriptions: { playlist_refresh_hours: null } },
    ]);
    await collectCoverage(page);
  });

  test('bandwidth samples reject invalid measurements and retain the verified cap across failed retests', async t => {
    const samples = [
      [429, {}],
      [200, { mbps: 100, samples_mbps: [100] }],
      [200, { mbps: 100, samples_mbps: [90, 110] }],
      [502, { error: 'Sample 2 failed.' }],
    ];
    const { page, writes } = await settings(t, (route, path, method) => {
      if (path !== '/api/appsettings/speed-test/') return;
      assert.equal(method, 'POST');
      const [status, body] = samples.shift();
      return send(route, body, status);
    });
    const panel = page.locator('#downloads');
    await panel.locator('summary').click();
    await panel.getByLabel('Speed unit').selectOption('%');
    await panel.getByLabel('Download limit', { exact: true }).fill('25');
    await panel.getByText(/Test server speed once/).waitFor();
    const run = button(panel, 'Test server speed');
    await run.click();
    await panel.getByText('Wait one minute between server tests.').waitFor();
    await run.click();
    await panel.getByText(/invalid speed test result/).waitFor();
    await run.click();
    await panel.getByText('100 Mbps average').waitFor();
    await panel.getByText(/Next speed test available/).waitFor();
    assert.equal(await run.count(), 0);
    assert.deepEqual(writes, []);
    await button(panel, 'Save 25% limit').click();
    await panel.getByText('Saved and verified.').waitFor();
    await page.clock.fastForward(61000);
    await run.click();
    await panel.getByText(/Sample 2 failed.*Previous result retained/).waitFor();
    await panel.getByText('100 Mbps average').waitFor();
    assert.deepEqual(writes, [
      { downloads: { limit_speed: 3051, limit_percent: 25, limit_reference_mbps: 100 } },
    ]);
    await collectCoverage(page);
  });

  test('cookie import clears the editor after success and separates validation from revocation', async t => {
    const actions = [];
    let state = { cookie_enabled: false };
    const { page } = await settings(t, (route, path, method) => {
      if (path !== '/api/appsettings/cookie/') return;
      if (method === 'GET') return send(route, state);
      actions.push([method, route.request().postData()]);
      if (actions.length === 1) return send(route, {}, 400);
      if (method === 'DELETE') {
        state = { cookie_enabled: false };
        return route.fulfill({ status: 204 });
      }
      state = { cookie_enabled: true, status: method === 'POST' };
      return send(route, state);
    });
    const panel = page.locator('#cookie');
    await panel.locator('summary').click();
    const field = panel.getByLabel('YouTube cookies in Netscape format');
    await button(panel, 'Import cookies').click();
    const save = button(panel, 'Save cookies');
    assert.ok(await save.isDisabled());
    await field.fill('dummy input');
    await save.click();
    await panel.getByText(/Could not verify the new cookies/).waitFor();
    await button(panel, 'Cancel').click();
    await button(panel, 'Import cookies').click();
    assert.equal(await field.inputValue(), '');
    await field.fill('synthetic fixture');
    await save.click();
    await panel.getByText(/Validation failed/).waitFor();
    await button(panel, 'Update cookies').click();
    assert.equal(await field.inputValue(), '');
    await button(panel, 'Cancel').click();
    await button(panel, 'Validate').click();
    await panel.getByText(/Validation passed/).waitFor();
    await button(panel, 'Revoke').click();
    await panel.getByText('Cookies disabled').waitFor();
    assert.deepEqual(
      actions.map(([method, body]) => [method, body && JSON.parse(body)]),
      [
        ['PUT', { cookie: 'dummy input' }],
        ['PUT', { cookie: 'synthetic fixture' }],
        ['POST', null],
        ['DELETE', null],
      ],
    );
    await collectCoverage(page);
  });

  test('experimental switches require the requested state in the response', async t => {
    const flags = {
      takeout_preview: { label: 'Compare exports', enabled: false },
      compression_trials: { label: 'Compression trials', enabled: true },
    };
    const writes = [];
    const { page } = await settings(t, (route, path, method) => {
      if (path !== '/api/appsettings/features/') return;
      if (method === 'PATCH') {
        const change = route.request().postDataJSON();
        writes.push(change);
        if (writes.length > 1) flags[change.key].enabled = change.enabled;
      }
      return send(route, flags);
    });
    await page.getByText('Experimental features', { exact: true }).click();
    const toggle = page.getByRole('switch', { name: 'Compare exports' });
    await toggle.click();
    await page.getByText(/Could not confirm the change/).waitFor();
    assert.equal(await toggle.isChecked(), false);
    await toggle.click();
    await page.getByText(/Available in Settings/).waitFor();
    const trials = page.getByRole('switch', { name: /Compression trials/ });
    await trials.click();
    await page.getByText('Disabled.', { exact: true }).waitFor();
    await trials.click();
    await page.getByText(/Waiting trials can resume/).waitFor();
    assert.ok(await toggle.isChecked());
    assert.deepEqual(writes, [
      { key: 'takeout_preview', enabled: true },
      { key: 'takeout_preview', enabled: true },
      { key: 'compression_trials', enabled: false },
      { key: 'compression_trials', enabled: true },
    ]);
    await collectCoverage(page);
  });
  test('retention changes require confirmation and verified settings before showing success', async t => {
    const downloads = { autodelete_days: null };
    const writes = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/channel/policies/') return send(route, {}, 503);
      if (url.pathname !== '/api/appsettings/config/') return staff(route, url);
      if (route.request().method() === 'POST') {
        const change = route.request().postDataJSON();
        writes.push(change);
        if (writes.length > 1) Object.assign(downloads, change.downloads);
      }
      return send(route, { downloads, subscriptions: {}, application: { enable_cast: false } });
    });
    await page.goto(origin + '/settings/application/');
    await page.locator('#downloads summary').click();
    const panel = page.locator('.cv-cleanup');
    const toggle = panel.getByRole('switch');
    const days = panel.getByLabel('Days after watching');
    const review = button(panel, 'Review changes');
    await toggle.click();
    await days.fill('0');
    assert.ok(await review.isDisabled());
    await days.fill('30');
    await review.click();
    const dialog = page.getByRole('dialog', { name: 'Enable automatic deletion?' });
    await dialog.getByText(/at least 30 days ago/).waitFor();
    await page.keyboard.press('Escape');
    await dialog.waitFor({ state: 'hidden' });
    await button(panel, 'Cancel').click();
    assert.equal(await toggle.getAttribute('aria-checked'), 'false');
    assert.deepEqual(writes, []);
    await toggle.click();
    await days.fill('14');
    const confirm = async () => {
      await review.click();
      await button(dialog, 'Confirm and save').click();
    };
    await confirm();
    await panel.getByText(/Could not verify/).waitFor();
    assert.equal(await panel.getByRole('status').count(), 0);
    await confirm();
    await panel.getByText('Cleanup settings saved.').waitFor();
    await toggle.click();
    await button(panel, 'Save changes').click();
    await panel.getByText('Cleanup settings saved.').waitFor();
    assert.deepEqual(
      writes,
      [14, 14, null].map(autodelete_days => ({ downloads: { autodelete_days } })),
    );
    await collectCoverage(page);
  });

  test('Takeout comparison keeps exports local and handles partial failures, pagination and clearing', async t => {
    const requests = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/appsettings/features/')
        return send(route, { takeout_preview: { enabled: true } });
      if (url.pathname === '/api/stats/takeout/') {
        requests.push([route.request().method(), url.search, route.request().postData()]);
        return requests.length === 1
          ? send(route, {}, 503)
          : send(route, { states: { 11111111111: 'Watched', 22222222222: 'Saved' } });
      }
      return staff(route, url);
    });
    await page.goto(origin + '/settings/actions/');
    await page.getByText('Compare YouTube history and playlists').click();
    const file = (name, body) => ({
      name,
      mimeType: name.endsWith('.csv') ? 'text/csv' : 'application/json',
      buffer: Buffer.from(body),
    });
    const files = page.getByLabel('Choose exports');
    const csv = file(
      'series.csv',
      [
        'Video ID',
        '11111111111',
        '11111111111',
        '22222222222',
        'invalid',
        ...Array.from({ length: 18 }, (_, n) => String(n).padStart(11, '0')),
      ].join('\n'),
    );
    await files.setInputFiles(csv);
    await page.getByText(/Preview unavailable/).waitFor();
    const history = file(
      'watch-history.json',
      JSON.stringify(
        Array(2).fill({
          titleUrl: 'https://youtu.be/11111111111',
          title: 'Watched Sample recording',
        }),
      ),
    );
    await files.setInputFiles([csv, history, file('broken.json', '{')]);
    const section = page.locator('.cv-takeout');
    await section.getByText(/broken.json/).waitFor();
    await section.getByText(/1 unique videos.*1 repeat plays/).waitFor();
    const report = section.locator('section').filter({ hasText: 'series.csv' });
    await report.getByText(/21 playlist positions.*1 repeated entries.*1 skipped/).waitFor();
    await report.getByText('Review individual videos').click();
    const rows = report.locator('.cv-match');
    assert.equal(await rows.count(), 20);
    await button(report, 'Next').click();
    assert.equal(await rows.count(), 1);
    assert.ok(await button(report, 'Next').isDisabled());
    await button(report, 'Previous').click();
    await button(report, 'Next').click();
    await button(report, 'Watched 2').click();
    assert.equal(await rows.count(), 2);
    await button(report, 'Outside library 18').click();
    assert.equal(await rows.count(), 18);
    await button(section, 'Clear preview').click();
    assert.equal(await section.locator('section, [role=alert]').count(), 0);
    assert.deepEqual(requests, Array(2).fill(['GET', '', null]));
    await collectCoverage(page);
  });
  test('download schedule verifies an overnight window, switches to cron and confirms removal', async t => {
    let current = [];
    const writes = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/task/schedule/') return send(route, current);
      if (url.pathname === '/api/task/schedule/download_pending/') {
        const req = route.request();
        if (req.method() === 'DELETE') {
          writes.push('DELETE');
          current = [];
          return route.fulfill({ status: 204 });
        }
        const body = req.postDataJSON();
        writes.push(body);
        if (writes.length > 1)
          current = [{ name: 'download_pending', config: {}, timezone: 'UTC', ...body }];
        return send(route, {});
      }
      return staff(route, url);
    });
    await page.goto(origin + '/settings/scheduling/');
    const panel = page.locator('.cv-schedule');
    const mode = panel.getByLabel('Mode');
    const save = button(panel, 'Save schedule');
    await mode.selectOption('daily');
    await panel.getByLabel('Start', { exact: true }).fill('22:15');
    await panel.getByLabel('End', { exact: true }).fill('22:15');
    assert.ok(await save.isDisabled());
    await panel.getByLabel('End', { exact: true }).fill('06:00');
    await panel.getByText(/Ends the next day/).waitFor();
    await save.click();
    await panel.getByText(/verify the schedule/).waitFor();
    await save.click();
    await panel.getByText(/Daily from 22:15 to 06:00 the next day/).waitFor();
    await mode.selectOption('cron');
    await panel.getByText(/remove the current daily window/).waitFor();
    await panel.getByLabel('Minute, hour, weekday').fill('  30 7 *  ');
    await save.click();
    await panel.getByText(/30 7 . .start only/).waitFor();
    const remove = button(panel, 'Remove schedule');
    page.once('dialog', d => d.dismiss());
    await remove.click();
    assert.equal(writes.length, 3);
    page.once('dialog', d => d.accept());
    await remove.click();
    await panel.getByText(/Saved schedule Off/).waitFor();
    const windowChange = {
      schedule: '15 22 *',
      config: { window: { start: '22:15', end: '06:00' } },
    };
    assert.deepEqual(writes, [windowChange, windowChange, { schedule: '30 7 *' }, 'DELETE']);
    await collectCoverage(page);
  });
}
