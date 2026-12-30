import { readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { collectCoverage } from './coverage.mjs';

const button = (page, name) => page.getByRole('button', { name, exact: true });
const live = 'https://www.youtube.com/live/-XaiF34Sbas';
const send = (route, json, status = 200) => route.fulfill({ json, status });

export function dashboardTests({ libraryPage, origin, videos, channel }) {
  async function open(t, path, intercept) {
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/user/account/')
        return send(route, { id: 1, is_staff: true, groups: [] });
      return intercept(route, url, route.request().method());
    });
    await page.goto(origin + path);
    return page;
  }

  test('job history keeps interrupted steps during refresh failures and exports only matching events', async t => {
    const job = {
      id: 'run-1',
      title: 'Overnight downloads',
      status: 'failed',
      started: '100',
      updated: '104',
      detail: 'Interrupted transfer',
      event_count: '5',
      percent: '',
      retry: '1',
    };
    const events = [
      { stage: 'start', at: 100, text: 'Started' },
      { stage: 'interrupted', at: 101, text: 'Worker interrupted' },
      { stage: 'retry', at: 104, text: 'Retry delayed' },
    ];
    let offline = false;
    const page = await open(t, '/jobs/?job=run-1', (route, url) => {
      if (url.pathname !== '/api/task/history/') return;
      if (offline) return send(route, { error: 'Temporarily offline' }, 503);
      assert.equal(url.searchParams.get('job'), 'run-1');
      return send(route, { jobs: [job], events });
    });
    await page.getByText(/2 older events expired/).waitFor();
    await button(page, 'Pause updates').click();
    await button(page, 'Issues & retries (2)').click();
    await button(page, 'Event log (3)').click();
    const entries = page.getByLabel('Events, newest first').getByRole('listitem');
    assert.match(await entries.first().innerText(), /Retry delayed/);
    await page.getByLabel('Search this log').fill('worker');
    assert.equal(await entries.count(), 1);
    const exported = page.waitForEvent('download');
    await button(page, 'Save log').click();
    const file = await exported;
    assert.equal(file.suggestedFilename(), 'channelvault-job-run-1.txt');
    const text = readFileSync(await file.path(), 'utf8');
    assert.match(text, /1 exported events/);
    assert.match(text, /Worker interrupted/);
    assert.doesNotMatch(text, /Retry delayed/);
    await page.getByLabel('Search this log').fill('missing');
    await page.getByText('No matches.').waitFor();
    assert.ok(await button(page, 'Save log').isDisabled());
    await page.getByLabel('Search this log').fill('');
    offline = true;
    await button(page, 'Resume updates').click();
    await page.getByText(/Could not refresh job history/).waitFor();
    assert.match(await entries.first().innerText(), /Retry delayed/);
    await page.getByLabel('Search jobs').fill('missing');
    await page.getByText('No matching jobs.').waitFor();
    await collectCoverage(page);
  });

  test('queue actions distinguish unfinished attempts from retries across history pages', async t => {
    let offline = true;
    const items = ['unfinished', 'saved'].map((outcome, i) => ({
      id: i + 1,
      provider: 'youtube',
      media_id: '11111111111',
      channel: 'Creator',
      title: 'Example attempt ' + i,
      started: '2026-01-01T00:00:00Z',
      finished: i ? '2026-01-01T00:01:00Z' : null,
      media_size: i * 1024,
      outcome,
      reason: '',
      retry: !!i,
    }));
    const report = {
      window: null,
      windows: [],
      series: [],
      zone: 'UTC',
      page_size: 1,
      summary: { attempts: 2, saved: 1, unfinished: 1, retries: 1, failed: 0, media_size: 1024 },
    };
    const page = await open(t, '/overview/?report=history', (route, url) => {
      if (url.pathname !== '/api/stats/history/') return;
      if (offline) return send(route, { error: 'Offline' }, 503);
      const { page, outcome } = Object.fromEntries(url.searchParams);
      const rows = outcome === 'attempts' ? items : items.filter(item => item.outcome === outcome);
      return send(route, { ...report, items: rows.slice(+page - 1, +page) });
    });
    await page.getByText(/History unavailable/).waitFor();
    offline = false;
    await button(page, 'Refresh history').click();
    await page.getByText('No final result', { exact: true }).waitFor();
    assert.ok(await button(page, 'Previous').isDisabled());
    await button(page, 'Next').click();
    await page.getByText('Saved · Retry').waitFor();
    assert.ok(await button(page, 'Next').isDisabled());
    const summary = decodeURIComponent(
      await page.getByRole('link', { name: 'Save summary' }).getAttribute('href'),
    );
    assert.match(summary, /Attempts: 2/);
    assert.match(summary, /Unfinished: 1/);
    assert.doesNotMatch(summary, /Example attempt|11111111111/);
    await page.getByRole('button', { name: /Unfinished.*1/ }).click();
    await page.getByText('Example attempt 0').waitFor();
    assert.equal(await button(page, 'Next').count(), 0);
    await page.getByRole('button', { name: /Failed.*0/ }).click();
    await page.getByText('No matches on this page.').waitFor();
    await collectCoverage(page);
  });

  test('queue actions verify saved quality and retain unsaved speed edits after a failed readback', async t => {
    const downloads = {
      format: null,
      format_sort: null,
      limit_speed: null,
      limit_percent: null,
      limit_reference_mbps: null,
      throttledratelimit: null,
    };
    const writes = [];
    const page = await open(t, '/settings/application/', (route, url, method) => {
      if (url.pathname === '/api/channel/policies/') return send(route, {}, 503);
      if (url.pathname !== '/api/appsettings/config/') return;
      if (method === 'POST') {
        const change = route.request().postDataJSON();
        writes.push(change);
        if (writes.length > 1) Object.assign(downloads, change.downloads);
      }
      return send(route, { downloads, subscriptions: {}, application: { enable_cast: false } });
    });
    await page.locator('#downloads summary').click();
    const quality = page.getByLabel('Download format', { exact: true });
    const cap = page.getByLabel('Download limit', { exact: true });
    const save = button(page, 'Save quality and speed');
    await quality.selectOption({ label: 'Maximum quality' });
    await page.getByLabel('Speed unit').selectOption({ label: 'KiB/s' });
    await cap.fill('1024');
    await save.click();
    await page.getByText(/verify the save/).waitFor();
    assert.equal(await cap.inputValue(), '1024');
    await save.click();
    await page.getByText('Saved and verified.', { exact: true }).waitFor();
    assert.ok(await save.isDisabled());
    assert.deepEqual(writes[0], writes[1]);
    assert.deepEqual(writes[1], {
      downloads: {
        format: 'bv*+ba/b',
        limit_speed: 1024,
        limit_percent: null,
        limit_reference_mbps: null,
      },
    });
    await quality.selectOption({ label: 'Audio only (AAC)' });
    await page.locator('#downloads').getByRole('button', { name: 'Cancel', exact: true }).click();
    assert.equal(await quality.inputValue(), 'Maximum quality');
    assert.equal(writes.length, 2);
    await collectCoverage(page);
  });

  test('overview disclosure buttons retain keyboard focus and preserve tab order', async t => {
    const page = await open(t, '/overview/', () => {});
    const videosButton = button(page, 'Download videos');
    const channelButton = button(page, 'Download channel');
    const focused = locator => locator.evaluate(el => el === document.activeElement);
    await videosButton.focus();
    await page.keyboard.press('Enter');
    await page.getByLabel('Video links or IDs').waitFor();
    assert.ok(await focused(videosButton));
    await page.keyboard.press('Tab');
    assert.ok(await focused(channelButton));
    await page.keyboard.press('Space');
    await page.getByLabel('YouTube channel').waitFor();
    assert.ok(await focused(channelButton));
    await page.keyboard.press('Tab');
    assert.ok(await focused(page.getByLabel('YouTube channel')));
    await page.keyboard.press('Shift+Tab');
    await page.keyboard.press('Enter');
    await page.getByLabel('YouTube channel').waitFor({ state: 'hidden' });
    assert.equal(await channelButton.getAttribute('aria-expanded'), 'false');
    await collectCoverage(page);
  });

  test('update checks use the selected channel and never start a deployment', async t => {
    let channel = 'develop';
    const writes = [];
    const path = '/api/appsettings/updates/';
    const page = await open(t, '/settings/application/', (route, url, method) => {
      if (url.pathname === '/api/channel/policies/') return send(route, {}, 503);
      if (method === 'POST') writes.push(url.pathname);
      if (url.pathname === '/api/appsettings/config/' && method === 'POST') {
        channel = route.request().postDataJSON().application.update_channel;
        return send(route, { application: { update_channel: channel } });
      }
      if (url.pathname !== path) return;
      const state = { default: 'develop', installed: 'cv-1.1-123456789abc', channel };
      if (channel === 'off') return send(route, { ...state, state: 'off' });
      if (channel === 'develop') return send(route, { ...state, state: 'pending' });
      return send(route, { ...state, state: 'ready', version: 'cv-4.1-123456789abc', run: 123 });
    });
    await page.locator('#updates summary').click();
    await page.getByText(/Waiting for GitHub checks/).waitFor();
    const select = page.getByLabel('Update channel', { exact: true });
    await select.selectOption('main');
    await button(page, 'Check now').click();
    const link = page.getByRole('link', { name: 'main · cv-4.1-123456789abc' });
    assert.equal(
      await link.getAttribute('href'),
      'https://github.com/JasonBaron/channelvault/actions/runs/123',
    );
    await select.selectOption('off');
    await page.getByText('Update checks are off.').waitFor();
    assert.ok(await button(page, 'Check now').isDisabled());
    assert.deepEqual(writes, ['/api/appsettings/config/', path, '/api/appsettings/config/']);
    await collectCoverage(page);
  });

  test('dashboard overview keeps quick downloads private to admins', async t => {
    const { page } = await libraryPage(t);
    await page.goto(origin + '/overview/');
    await page.getByRole('heading', { name: 'Library overview' }).waitFor();
    assert.equal(await button(page, 'Download videos').count(), 0);
    assert.equal(await button(page, 'Download channel').count(), 0);
    await collectCoverage(page);
  });

  test('dashboard overview selects only individual videos for immediate transfer', async t => {
    const writes = [];
    const page = await open(t, '/overview/', (route, url, method) => {
      if (method !== 'POST') return;
      writes.push(url.pathname + url.search);
      if (writes.length === 2) return send(route, { error: 'Already in the library.' }, 409);
      return send(route, { task_id: 'job 1', message: 'Download requested' }, 202);
    });
    await button(page, 'Download videos').click();
    const input = page.getByLabel('Video links or IDs');
    await input.fill(live + '\nhttps://youtube.com/playlist?list=PLtest');
    await button(page, 'Download now').click();
    await page.getByText(/Enter only video links/).waitFor();
    assert.deepEqual(writes, []);
    await input.fill(
      [live, live + '?list=PLtest', 'https://youtu.be/-XaiF34Sbas', videos[0].youtube_id].join(
        '\n',
      ),
    );
    await button(page, 'Download now').click();
    await page.getByText(/Already in the library/).waitFor();
    assert.deepEqual(writes, ['/api/download/-XaiF34Sbas/now/', '/api/download/11111111111/now/']);
    assert.equal(await input.inputValue(), videos[0].youtube_id);
    assert.equal(
      await page.getByRole('link', { name: 'View job' }).getAttribute('href'),
      '/jobs/?job=job%201',
    );
    await button(page, 'Close').click();
    assert.equal(await input.count(), 0);
    await collectCoverage(page);
  });

  test('dashboard overview keeps rejected requests and resets subscription consent', async t => {
    const writes = [];
    const page = await open(t, '/overview/', (route, url, method) => {
      if (method !== 'POST') return;
      writes.push(url.pathname);
      return send(route, { error: 'Try again later' }, 503);
    });
    await button(page, 'Download channel').click();
    const input = page.getByLabel('YouTube channel', { exact: true });
    for (const invalid of [
      'https://example.invalid/@bad',
      'https://youtube.com/@demo/videos/extra',
      'https://%',
    ]) {
      await input.fill(invalid);
      await button(page, 'Queue channel once').click();
      await page.getByText(/Enter one channel/).waitFor();
    }
    await input.fill('@demo');
    await page.getByLabel('Also subscribe to future uploads').check();
    await button(page, 'Close').click();
    await button(page, 'Download channel').click();
    await button(page, 'Queue channel once').click();
    await page.getByText('Try again later').waitFor();
    assert.equal(await input.inputValue(), '@demo');
    assert.deepEqual(writes, ['/api/download/']);
    await collectCoverage(page);
  });
  test('dashboard channel scan is one-time unless subscription is selected', async t => {
    const writes = [];
    const page = await open(t, '/overview/', (route, url, method) => {
      if (method !== 'POST') return;
      writes.push([url.pathname, route.request().postDataJSON()]);
      return send(route, { task_id: 'job' });
    });
    await button(page, 'Download channel').click();
    const input = page.getByLabel('YouTube channel', { exact: true });
    await input.fill(live);
    await button(page, 'Queue channel once').click();
    await page.getByText(/Enter one channel/).waitFor();
    assert.deepEqual(writes, []);
    await input.fill('https://www.youtube.com/@demo/videos');
    await button(page, 'Queue channel once').click();
    await page.getByText(/One-time channel scan requested/).waitFor();
    await input.fill('https://youtube.com/channel/' + channel.channel_id);
    await page.getByLabel('Also subscribe to future uploads').check();
    await button(page, 'Subscribe and scan').click();
    await page.getByText(/Subscription and upload scan/).waitFor();
    assert.deepEqual(writes, [
      ['/api/download/', { data: [{ youtube_id: '@demo', status: 'pending' }] }],
      [
        '/api/channel/',
        {
          data: [{ channel_id: channel.channel_id, channel_subscribed: true }],
          review: true,
          scan: true,
        },
      ],
    ]);
    assert.equal(await page.getByLabel('Also subscribe to future uploads').isChecked(), false);
    await collectCoverage(page);
  });

  test('dashboard catalog retries a failed load and preserves visibility across filters', async t => {
    const queries = [],
      created = [];
    const page = await open(t, '/playlist/', (route, url, method) => {
      if (url.pathname === '/api/playlist/custom/' && method === 'POST') {
        created.push(route.request().postDataJSON());
        return send(route, {});
      }
      if (url.pathname !== '/api/playlist/' || !url.searchParams.has('visibility')) return;
      queries.push(url.searchParams);
      return queries.length === 1
        ? send(route, {}, 503)
        : send(route, { data: [], hidden_rules: [] });
    });
    await button(page, 'Retry').click();
    await page.getByText(/Could not load playlists/).waitFor({ state: 'hidden' });
    assert.equal(queries.at(-1).get('subscribed'), 'true');
    const scope = page.getByLabel('Subscription status');
    await scope.selectOption('false');
    await page.waitForURL(/subscribed=false/);
    const hidden = page.waitForResponse(res => res.url().includes('/api/playlist/?visibility=all'));
    await button(page, 'Show hidden').click();
    await hidden;
    await page.getByText('No hidden playlists or channels.').waitFor();
    assert.equal(queries.at(-1).get('visibility'), 'all');
    assert.equal(queries.at(-1).get('subscribed'), 'false');
    await button(page, 'Add playlist').click();
    await page.getByLabel('Or create a custom playlist').fill('  Mix  ');
    await button(page, 'Create').click();
    await page.waitForURL(/subscribed=all/);
    assert.equal(await scope.inputValue(), 'all');
    assert.deepEqual(created, [{ playlist_name: 'Mix' }]);
    await button(page, 'Hide again').click();
    await page.waitForURL(url => !url.searchParams.has('hidden'));
    await collectCoverage(page);
  });

  test('dashboard up next retries stale edits without deleting the queued video', async t => {
    const item = {
      ...videos[0],
      channel_name: 'Creator',
      channel_id: channel.channel_id,
      status: 'pending',
      duration: '1:00',
      vid_type: 'videos',
    };
    const writes = [];
    const page = await open(t, '/downloads/', (route, url, method) => {
      if (url.pathname === '/api/download/aggs/') return send(route, { buckets: [] });
      if (url.pathname === '/api/download/')
        return send(route, {
          data: [item],
          up_next: writes.length < 3 ? [item] : [],
          paginate: { total_hits: 1, current_page: 1, last_page: 1 },
        });
      if (url.pathname === '/api/download/' + item.youtube_id + '/') {
        writes.push([method, route.request().postDataJSON()]);
        return route.fulfill({ status: [409, 503, 204][writes.length - 1] });
      }
    });
    for (const msg of [/Up next changed/, /confirm the change/, /still in the regular queue/]) {
      const details = page.locator('.cv-up-next details').first();
      await details.waitFor();
      if ((await details.getAttribute('open')) === null) await details.locator('summary b').click();
      await button(page, 'Remove from Up next').click();
      await page.locator('.cv-next-notice').filter({ hasText: msg }).waitFor();
      await page.locator('.cv-next-notice button').click();
    }
    await page.locator('.cv-up-next').waitFor({ state: 'hidden' });
    await page.getByRole('heading', { name: item.title, exact: true }).waitFor();
    assert.deepEqual(writes, Array(3).fill(['PATCH', { action: 'remove' }]));
    await collectCoverage(page);
  });

  test('dashboard downloads filter the queue and submit only selected options', async t => {
    const writes = [];
    const page = await open(t, '/downloads/', (route, url, method) => {
      if (url.pathname === '/api/download/aggs/') return send(route, { buckets: [] });
      if (url.pathname !== '/api/download/') return;
      if (method === 'POST') {
        writes.push([Object.fromEntries(url.searchParams), route.request().postDataJSON()]);
        return send(route, { task_id: 'job' });
      }
      return send(route, {
        data: [],
        window: { open: false, start: '23:00', end: '06:00', zone: 'UTC' },
        paginate: { total_hits: 0, current_page: 1, last_page: 1 },
      });
    });
    for (const [label, param] of [
      ['Needs attention', 'true'],
      ['Ready', 'false'],
      ['All pending', null],
    ]) {
      await button(page, label).click();
      await page.waitForFunction(
        value => new URL(location.href).searchParams.get('error') === value,
        param,
      );
      assert.equal(await button(page, label).getAttribute('aria-pressed'), 'true');
    }
    await page.locator('.cv-add').click();
    await page.getByRole('checkbox', { name: 'Fast add', exact: true }).click();
    await page.getByPlaceholder(/Enter at least one/).fill('one\n\ntwo');
    await button(page, 'Add to queue').click();
    await page.getByPlaceholder(/Enter at least one/).waitFor({ state: 'hidden' });
    assert.deepEqual(writes, [
      [
        { flat: 'true' },
        {
          data: [
            { youtube_id: 'one', status: 'pending' },
            { youtube_id: 'two', status: 'pending' },
          ],
        },
      ],
    ]);
    await collectCoverage(page);
  });

  test('dashboard playlist retries missing video requests and keeps the saved order on rejection', async t => {
    const playlist = {
      playlist_id: 'PLtest',
      playlist_type: 'regular',
      playlist_channel_id: channel.channel_id,
      playlist_name: 'Series',
      playlist_last_refresh: '2026-12-15T00:00:00Z',
      playlist_subscribed: false,
      playlist_sort_order: 'top',
      playlist_entries: videos.map((v, i) => ({
        ...v,
        idx: i,
        downloaded: !i,
        availability: i ? 'missing' : 'saved',
      })),
    };
    const writes = [];
    let attempts = 0;
    const page = await open(t, '/playlist/PLtest', (route, url, method) => {
      if (url.pathname === '/api/playlist/PLtest/missing/') {
        attempts++;
        return attempts === 1
          ? send(route, { error: 'No queue available' }, 503)
          : send(route, { count: 1, task_id: 'missing' }, 202);
      }
      if (url.pathname === '/api/channel/' + channel.channel_id + '/') return send(route, channel);
      if (url.pathname !== '/api/playlist/PLtest/') return;
      if (method === 'POST') {
        const body = route.request().postDataJSON();
        writes.push(body);
        if (writes.length === 1) return send(route, { error: 'Changed' }, 409);
        Object.assign(playlist, body);
      }
      return send(route, playlist);
    });
    await button(page, 'Reverse order').click();
    await page.getByText(/Could not verify the change/).waitFor();
    await button(page, 'Reverse order').click();
    await button(page, 'Original order').waitFor();
    assert.deepEqual(writes, [
      { playlist_sort_order: 'bottom' },
      { playlist_sort_order: 'bottom' },
    ]);
    await page.getByText('Playlist details').click();
    const missing = button(page, 'Download missing (1)');
    await missing.click();
    await page.getByText(/No queue available/).waitFor();
    await missing.click();
    await page.getByText(/Checking 1 missing video/).waitFor();
    assert.ok(await missing.isDisabled());
    assert.ok(await button(page, 'Shuffle').isDisabled());
    await collectCoverage(page);
  });
}
