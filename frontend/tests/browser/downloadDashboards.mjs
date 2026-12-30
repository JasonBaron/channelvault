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
