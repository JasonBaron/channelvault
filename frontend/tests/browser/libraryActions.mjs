import assert from 'node:assert/strict';
import { test } from 'node:test';
import { collectCoverage } from './coverage.mjs';
import { button, send, staff } from './release.mjs';

async function bulk(page, group, title, action, review = false) {
  const bar = page.getByRole('group', { name: group + ' actions' });
  await page.getByLabel('Select ' + title, { exact: true }).check();
  await bar.getByLabel('Bulk ' + group).selectOption({ label: action });
  await button(bar, review ? 'Review' : 'Apply').click();
  if (review) {
    const dialog = page.getByRole('dialog');
    await dialog.getByText(title, { exact: true }).waitFor();
    await button(dialog, action).click();
  }
  await bar.getByText(action + ' · 1 processed').waitFor();
}

export function libraryActionTests({
  libraryPage,
  origin,
  channel,
  videos,
  monitor,
  assertPlaying,
}) {
  test('alpha login handles downtime, rejects bad credentials and sends the chosen session preference', async t => {
    const attempts = [];
    let offline = true;
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/ping/' && attempts.length < 2)
        return offline ? route.abort() : send(route, {}, 403);
      if (url.pathname === '/api/user/login/') {
        attempts.push(route.request().postDataJSON());
        return attempts.length === 1
          ? send(route, { error: 'Invalid login' }, 400)
          : route.fulfill({ status: 204 });
      }
    });
    await page.clock.install();
    await page.goto(origin + '/login/');
    await page.clock.fastForward(1100);
    await button(page, 'Login').waitFor({ state: 'hidden' });
    offline = false;
    await page.clock.fastForward(1100);
    await page.locator('[name=username]').fill('tester');
    const password = page.locator('[name=password]');
    await password.fill('incorrect');
    await button(page, 'Login').click();
    await page.getByText('Invalid login', { exact: false }).waitFor();
    await password.fill('fixture');
    await page.locator('[name=remember_me]').check();
    await button(page, 'Login').click();
    await page.waitForURL(url => url.pathname !== '/login/');
    assert.deepEqual(attempts, [
      { username: 'tester', password: 'incorrect', remember_me: 'off' },
      { username: 'tester', password: 'fixture', remember_me: 'on' },
    ]);
    await collectCoverage(page);
  });

  test('removed channel keeps its saved inventory and an admin can resume scans', async t => {
    const row = {
      ...channel,
      channel_last_refresh: 1700000000000,
      channel_subs: 40,
      channel_scan_suspended: true,
      channel_subscribed: true,
      inventory: { saved: 7, queued: 0, ignored: 0, media_size: 2048 },
    };
    const updates = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/channel/') return send(route, { data: [row] });
      if (
        route.request().method() === 'POST' &&
        url.pathname === '/api/channel/' + row.channel_id + '/'
      ) {
        updates.push(route.request().postDataJSON());
        row.channel_scan_suspended = false;
        return send(route, row);
      }
      return staff(route, url);
    });
    await page.goto(origin + '/channel/');
    await page.getByText(/Scans suspended/).waitFor();
    await page.getByText(/7 saved/).waitFor();
    await button(page, 'Resume scans').click();
    await page.getByText(/Scans suspended/).waitFor({ state: 'hidden' });
    await button(page, 'Unsubscribe').waitFor();
    await page.getByText(/7 saved/).waitFor();
    assert.deepEqual(updates, [{ channel_subscribed: true }]);
    await collectCoverage(page);
  });

  test('alpha channel inventory distinguishes unknown totals and scopes subscription and reindex requests', async t => {
    const recent = { ...channel, channel_subs: 40, channel_last_refresh: 1700000000000 };
    const rows = [
      {
        ...recent,
        inventory: {
          saved: 3,
          media_size: 2048,
          last_download_ms: 1700000000000,
          queued: 2,
          ignored: 1,
        },
      },
      ...['Empty', 'Unknown', 'Legacy'].map((name, i) => ({
        ...recent,
        channel_name: name,
        channel_id: 'UC' + String(i + 2).repeat(22),
        inventory: [{ saved: 0, queued: 0 }, {}, undefined][i],
      })),
    ];
    const calls = [];
    const { page } = await libraryPage(t, (route, url) => {
      const path = url.pathname;
      if (path === '/api/channel/') return send(route, { data: rows });
      if (
        route.request().method() === 'POST' &&
        (path.startsWith('/api/channel/') || path === '/api/refresh/')
      ) {
        const body = route.request().postDataJSON();
        calls.push([path, body]);
        const target = rows.find(c => path === '/api/channel/' + c.channel_id + '/');
        if (target) Object.assign(target, body);
        return send(route, target || { task_id: 'reindex' });
      }
      return staff(route, url);
    });
    await page.goto(origin + '/channel/');
    await page.getByText(/3 saved .*2 queued .*1 ignored .*Last download/).waitFor();
    await page.getByText('Library totals unavailable').waitFor();
    const empty = page.locator('.channel-item').filter({ hasText: 'Empty' });
    await empty.getByText('Review download options').waitFor();
    await button(empty, 'Unsubscribe').click();
    await button(empty, 'Subscribe').click();
    await button(empty, 'Unsubscribe').waitFor();
    await bulk(page, 'channels', 'Legacy', 'Unsubscribe', true);
    await bulk(page, 'channels', 'Legacy', 'Subscribe');
    await bulk(page, 'channels', 'Legacy', 'Reindex');
    const endpoint = i => '/api/channel/' + rows[i].channel_id + '/';
    assert.deepEqual(calls, [
      [endpoint(1), { channel_subscribed: false }],
      [endpoint(1), { channel_subscribed: true }],
      [endpoint(3), { channel_subscribed: false }],
      [endpoint(3), { channel_subscribed: true }],
      ['/api/refresh/', { channel: [rows[3].channel_id] }],
    ]);
    await collectCoverage(page);
  });

  test('alpha layouts keep the old choice on failed save and reserve cinema for the library', async t => {
    let fail = true;
    const { page, update } = await libraryPage(t, (route, url) => {
      if (fail && url.pathname === '/api/user/me/' && route.request().method() === 'POST')
        return send(route, {}, 503);
    });
    await page.goto(origin + '/library/');
    const layout = page.getByRole('group', { name: 'Library layout' });
    const choose = name => button(layout, name + ' view').click();
    await choose('Table');
    await page.getByText(/Could not save the layout/).waitFor();
    assert.equal(await button(layout, 'List view').getAttribute('aria-pressed'), 'true');
    fail = false;
    await update(() => choose('Cinema'), { view_style_home: 'grid' });
    await layout.locator('[aria-label="Cinema view"][aria-pressed=true]').waitFor();
    await choose('Grid');
    await layout.locator('[aria-label="Grid view"][aria-pressed=true]').waitFor();
    await update(() => choose('Table'), { view_style_home: 'table' });
    await page.locator('.video-list.table').waitFor();
    await collectCoverage(page);
    await page.goto(origin + '/downloads/');
    const queue = page.getByRole('group', { name: 'Downloads layout' });
    await update(() => button(queue, 'List view').click(), { view_style_downloads: 'list' });
    assert.equal(await button(queue, 'Cinema view').count(), 0);
    await collectCoverage(page);
  });

  test('alpha playlist actions leave custom lists out of subscription and visibility changes', async t => {
    const regular = {
      playlist_channel_id: channel.channel_id,
      playlist_thumbnail: '/art',
      playlist_last_refresh: '2026-12-15T00:00:00Z',
      playlist_entries: [],
      playlist_id: 'PLone',
      playlist_type: 'regular',
      playlist_name: 'Series',
      playlist_channel: 'Owner',
      playlist_subscribed: true,
      playlist_counts: { downloaded: 2, total: 4, watched: 1, unwatched: 1 },
    };
    const custom = {
      ...regular,
      playlist_counts: undefined,
      playlist_id: 'custom',
      playlist_type: 'custom',
      playlist_name: 'Mine',
    };
    const calls = [];
    const { page, update } = await libraryPage(t, (route, url) => {
      const path = url.pathname;
      if (path === '/api/playlist/')
        return send(route, { data: [regular, custom], hidden_rules: [] });
      if (path.startsWith('/api/playlist/') && route.request().method() === 'POST') {
        const body = route.request().postDataJSON();
        calls.push([path, body]);
        if (path === '/api/playlist/PLone/') Object.assign(regular, body);
        return send(route, { task_id: 'accepted' });
      }
      return staff(route, url);
    });
    await page.goto(origin + '/playlist/');
    await page.getByText('2/4 downloaded').waitFor();
    await page.getByText('Download counts unavailable').waitFor();
    assert.equal(await page.getByLabel('Select Mine').count(), 0);
    const row = page.locator('.playlist-item').filter({ hasText: 'Series' });
    await button(row, 'Unsubscribe').click();
    await button(row, 'Subscribe').click();
    await button(row, 'Unsubscribe').waitFor();
    await bulk(page, 'playlists', 'Series', 'Hide');
    await bulk(page, 'playlists', 'Series', 'Restore visibility');
    await bulk(page, 'playlists', 'Series', 'Download missing');
    assert.deepEqual(calls.slice(0, 4), [
      ['/api/playlist/PLone/', { playlist_subscribed: false }],
      ['/api/playlist/PLone/', { playlist_subscribed: true }],
      [
        '/api/playlist/visibility/',
        { kind: 'playlist', target: 'PLone', playlist: 'PLone', hide: true },
      ],
      ['/api/playlist/visibility/', { kind: 'playlist', target: 'PLone', hide: false }],
    ]);
    assert.deepEqual(
      calls.slice(4).map(([path]) => path),
      ['/api/playlist/PLone/missing/'],
    );
    const layout = page.getByRole('group', { name: 'Playlists layout' });
    await update(() => button(layout, 'Grid view').click(), { view_style_playlist: 'grid' });
    await collectCoverage(page);
  });

  test('alpha threaded comments keep replies hidden until requested and seek on the same player', async t => {
    const common = {
      comment_timestamp: 1700000000,
      comment_author: 'Creator',
      comment_id: 'top',
      comment_text: 'At 0:12',
      comment_author_is_uploader: true,
      comment_likecount: 3,
      comment_is_favorited: true,
    };
    const reply = {
      ...common,
      comment_author: 'Viewer',
      comment_author_is_uploader: false,
      comment_id: 'reply',
      comment_text: 'Another view',
      comment_likecount: 0,
      comment_is_favorited: false,
    };
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname.endsWith('/comment/'))
        return send(route, [{ ...common, comment_replies: [reply] }]);
      if (/\/(similar|nav)\/$/.test(url.pathname)) return send(route, []);
    });
    await page.addInitScript(monitor, 'native');
    await page.goto(origin + '/video/' + videos[0].youtube_id);
    const thread = page.locator('#comments-list');
    assert.equal(await thread.locator('.comment-highlight').innerText(), 'Creator');
    const toggle = thread.getByRole('button', { name: /1 replies/ });
    assert.equal(await thread.getByText('Another view').count(), 0);
    await toggle.click();
    await thread.getByText('Another view').waitFor();
    await button(thread, '0:12').click();
    await page.waitForFunction(
      () => Math.abs(document.querySelector('video').currentTime - 12) < 1,
    );
    await toggle.click();
    await thread.getByText('Another view').waitFor({ state: 'detached' });
    assert.equal(await page.locator('video').count(), 1);
    await collectCoverage(page);
  });

  async function detail(t, intercept, preference = 'ask') {
    const playlist = {
      playlist_id: 'PLtest',
      playlist_name: 'Series',
      playlist_type: 'regular',
      playlist_channel: channel.channel_name,
      playlist_channel_id: channel.channel_id,
      playlist_thumbnail: '/art',
      playlist_sort_order: 'top',
      playlist_last_refresh: '2026-12-15T00:00:00Z',
      playlist_entries: [
        { ...videos[0], idx: 0, availability: 'saved', downloaded: true },
        { ...videos[1], idx: 1, availability: 'missing', downloaded: false },
        {
          ...videos[0],
          idx: 2,
          availability: 'queued',
          downloaded: false,
          title: 'Waiting',
          youtube_id: '33333333333',
        },
        {
          ...videos[0],
          idx: 3,
          availability: 'excluded',
          downloaded: false,
          title: 'Excluded',
          youtube_id: '44444444444',
        },
      ],
    };
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/playlist/PLtest/') return send(route, playlist);
      if (url.pathname === '/api/playlist/') return send(route, { data: [] });
      if (/\/(nav|similar|comment)\/$/.test(url.pathname)) return send(route, []);
      return intercept(route, url) ?? staff(route, url);
    });
    await page.addInitScript(
      mode => localStorage.setItem('channelvault.missing', mode),
      preference,
    );
    await page.addInitScript(monitor, 'native');
    await page.clock.install();
    await page.goto(origin + '/playlist/PLtest');
    await page.locator('.cv-missing summary').click();
    return page;
  }

  test('alpha playlist refresh distinguishes scope and requires an acknowledged job', async t => {
    const writes = [];
    const page = await detail(t, (route, url) => {
      if (url.pathname !== '/api/refresh/') return;
      writes.push([url.search, route.request().postDataJSON()]);
      return send(route, writes.length === 1 ? {} : { task_id: 'job' + writes.length });
    });
    const open = button(page, 'Reindex');
    const dialog = page.getByRole('dialog', { name: 'Reindex playlist' });
    await open.click();
    await button(dialog, 'Cancel').click();
    assert.equal(writes.length, 0);
    await open.click();
    await button(dialog, 'Full refresh').click();
    await dialog.getByRole('alert').waitFor();
    for (const action of ['Full refresh', 'Playlist only', 'Saved videos only (1)']) {
      if (writes.length > 1) await open.click();
      await button(dialog, action).click();
      await dialog.waitFor({ state: 'hidden' });
      await page.locator('a[href$="?job=job' + writes.length + '"]').waitFor();
    }
    assert.deepEqual(writes, [
      ['?extract_videos=true', { playlist: ['PLtest'] }],
      ['?extract_videos=true', { playlist: ['PLtest'] }],
      ['', { playlist: ['PLtest'] }],
      ['', { video: [videos[0].youtube_id] }],
    ]);
    await collectCoverage(page);
  });

  test('alpha missing selections exclude queued and restricted entries and require a job ID', async t => {
    const writes = [];
    const page = await detail(t, (route, url) => {
      if (!url.pathname.includes('/missing/')) return;
      writes.push([url.pathname, url.search, route.request().postDataJSON()]);
      return send(route, writes.length === 1 ? {} : { task_id: 'ready' }, 202);
    });
    const missing = page.locator('.cv-missing');
    assert.equal(await missing.locator('[name=selected-item]').count(), 1);
    assert.equal(await button(missing, 'Download options · Excluded').count(), 0);
    await button(missing, 'Queued · Download now').click();
    const dialog = page.getByRole('dialog');
    assert.equal(await button(dialog, 'Add to queue').count(), 0);
    await button(dialog, 'Cancel').click();
    await button(missing, 'Download options · Second').click();
    await button(dialog, 'Add to queue').click();
    await dialog.getByRole('alert').waitFor();
    await button(dialog, 'Cancel').click();
    await bulk(page, 'missing videos', 'Second', 'Add to queue');
    await missing.getByText('Requested · View job').waitFor();
    assert.deepEqual(writes, [
      ['/api/playlist/PLtest/missing/' + videos[1].youtube_id + '/', '?mode=queue', null],
      ['/api/playlist/PLtest/missing/', '?mode=selected', { ids: [videos[1].youtube_id] }],
    ]);
    await collectCoverage(page);
  });

  for (const result of ['saved', 'unavailable', 'timeout', 'cancel']) {
    test('alpha download and play handles ' + result + ' without duplicate requests', async t => {
      const requests = [];
      const page = await detail(
        t,
        (route, url) => {
          if (!url.pathname.includes('/missing/')) return;
          requests.push([route.request().method(), url.pathname, url.search]);
          if (requests.length === 1) return send(route, { task_id: 'download' }, 202);
          return send(route, { availability: requests.length === 2 ? 'queued' : result });
        },
        'now',
      );
      const next = page.getByRole('button', { name: /Second · Download and play/ });
      await next.click();
      const stop = button(page, 'Stop waiting');
      await stop.waitFor();
      if (result === 'cancel') await stop.click();
      if (result === 'timeout' || result === 'cancel') {
        await page.clock.fastForward(1801000);
        if (result === 'timeout')
          await page
            .getByRole('alert')
            .filter({ hasText: /Stopped waiting after/ })
            .waitFor();
        await stop.waitFor({ state: 'hidden' });
        assert.equal(requests.length, 1);
      } else {
        const tick = async () => {
          const polled = page.waitForResponse(
            r => r.url().includes('/missing/') && r.request().method() === 'GET',
          );
          await page.clock.fastForward(5100);
          await (await polled).finished();
        };
        await tick();
        await page.getByText(/Waiting for Second/).waitFor();
        await tick();
        if (result === 'saved') {
          await page.waitForURL(origin + '/video/' + videos[1].youtube_id);
          await assertPlaying(page, 1);
        } else
          await page
            .getByRole('alert')
            .filter({ hasText: /Could not confirm playback/ })
            .waitFor();
        assert.equal(requests.length, 3);
      }
      const path = '/api/playlist/PLtest/missing/' + videos[1].youtube_id + '/';
      assert.deepEqual(requests[0], ['POST', path, '?mode=now']);
      for (const poll of requests.slice(1)) assert.deepEqual(poll, ['GET', path, '']);
      if (result !== 'saved') assert.equal(new URL(page.url()).pathname, '/playlist/PLtest');
      await collectCoverage(page);
    });
  }

  async function downloads(
    t,
    { ignored = false, pinned = false, fail = false, filtered = false } = {},
  ) {
    const calls = [];
    const rows = videos.map(v => ({
      ...v,
      channel_name: channel.channel_name,
      channel_id: channel.channel_id,
      status: ignored ? 'ignore' : 'pending',
      duration: '0:30',
      channel_indexed: true,
      message: fail ? 'Membership required' : undefined,
    }));
    const { page } = await libraryPage(t, (route, url) => {
      const path = url.pathname;
      if (path === '/api/download/aggs/')
        return send(route, {
          buckets: [{ key: [channel.channel_name, channel.channel_id], doc_count: 2 }],
        });
      if (!path.startsWith('/api/download/')) return staff(route, url);
      const req = route.request();
      if (req.method() === 'GET')
        return send(route, {
          data: rows,
          up_next: pinned ? rows : [],
          scheduled: { revision: 7, first: [], last: [] },
          paginate: { total_hits: 2, current_page: 1, last_page: 1 },
        });
      calls.push([req.method(), path, Object.fromEntries(url.searchParams), req.postDataJSON()]);
      if (fail && calls.length === 1) return send(route, { error: 'Cannot confirm' }, 503);
      return send(route, {}, 200);
    });
    const query = new URLSearchParams({ ignored: String(ignored) });
    if (filtered) {
      query.set('channel', channel.channel_id);
      query.set('vid-type', 'streams');
    }
    await page.goto(origin + '/downloads/?' + query);
    return { page, calls };
  }

  for (const ignored of [true, false]) {
    test(
      'alpha filtered ' +
        (ignored ? 'ignored' : 'pending') +
        ' changes and removal send the exact displayed scope',
      async t => {
        const { page, calls } = await downloads(t, { ignored, filtered: true });
        await button(page, 'Show Advanced').click();
        const group = page.locator('.settings-group').filter({ hasText: 'Bulk actions' });
        const scope = {
          filter: ignored ? 'ignore' : 'pending',
          channel: channel.channel_id,
          vid_type: 'streams',
        };
        const expected = [];
        for (const [name, status] of ignored
          ? [['Add to Queue', 'pending']]
          : [
              ['Prioritize', 'priority'],
              ['Ignore', 'ignore'],
            ]) {
          const saved = page.waitForResponse(
            r => r.request().method() === 'PATCH' && r.url().includes('/api/download/'),
          );
          await button(group, name).click();
          await saved;
          expected.push(['PATCH', '/api/download/', scope, { status }]);
        }
        await button(group, 'Forget').click();
        await button(group, 'Cancel').click();
        assert.deepEqual(calls, expected);
        await button(group, 'Forget').click();
        const removed = page.waitForResponse(r => r.request().method() === 'DELETE');
        await button(group, 'Forget all matching items').click();
        await removed;
        assert.deepEqual(calls, [...expected, ['DELETE', '/api/download/', scope, null]]);
        await collectCoverage(page);
      },
    );
  }

  for (const pinned of [false, true]) {
    test(
      'alpha ' +
        (pinned ? 'immediate' : 'scheduled') +
        ' moves preserve the selected ID and ordering mode',
      async t => {
        const { page, calls } = await downloads(t, { pinned });
        const container = pinned ? page.locator('.cv-up-next') : page;
        const moves = [
          ['Move up', 'up'],
          ['Move down', 'down'],
          ['Move to top', 'top'],
          ['Move to bottom', 'bottom'],
        ];
        if (!pinned) moves.push(['Restore automatic order', 'auto']);
        for (const [name] of moves)
          await bulk(container, pinned ? 'Up next' : 'downloads', 'Second', name);
        assert.deepEqual(
          calls,
          moves.map(([, action]) => [
            pinned ? 'PATCH' : 'POST',
            '/api/download/order/',
            {},
            { ids: [videos[1].youtube_id], action, ...(pinned ? {} : { revision: 7 }) },
          ]),
        );
        await collectCoverage(page);
      },
    );
  }

  test('alpha pending download actions show failed priority and permit individual retry', async t => {
    const { page, calls } = await downloads(t, { fail: true });
    const row = page.locator('#dl-' + videos[0].youtube_id);
    await button(row, 'Prioritize').click();
    await row.getByRole('alert').waitFor();
    await button(row, 'Prioritize').click();
    await row.getByRole('alert').waitFor({ state: 'hidden' });
    for (const name of ['Ignore', 'Delete']) {
      const sent = page.waitForResponse(
        r => r.request().method() !== 'GET' && r.url().includes('/api/download/'),
      );
      await button(row, name).click();
      await sent;
    }
    const path = '/api/download/' + videos[0].youtube_id + '/';
    assert.deepEqual(calls, [
      ...['priority', 'priority', 'ignore'].map(status => ['POST', path, {}, { status }]),
      ['DELETE', path, {}, null],
    ]);
    await collectCoverage(page);
  });

  test('alpha restoring ignored rows uses pending status and forget only deletes the selected record', async t => {
    const { page, calls } = await downloads(t, { ignored: true });
    const row = page.locator('#dl-' + videos[1].youtube_id);
    await bulk(page, 'downloads', 'First', 'Add to queue');
    for (const action of ['Add to queue', 'Forget']) {
      const sent = page.waitForResponse(
        r => r.request().method() !== 'GET' && r.url().includes('/api/download/'),
      );
      await button(row, action).click();
      await sent;
    }
    const path = i => '/api/download/' + videos[i].youtube_id + '/';
    assert.deepEqual(calls, [
      ['POST', path(0), {}, { status: 'pending' }],
      ['POST', path(1), {}, { status: 'pending' }],
      ['DELETE', path(1), {}, null],
    ]);
    await collectCoverage(page);
  });

  test('alpha player handles refused fullscreen, closes help and resumes after a keyboard pause', async t => {
    const { page } = await libraryPage(t, (route, url) => {
      if (/\/(similar|comment|nav)\/$/.test(url.pathname)) return send(route, []);
    });
    await page.addInitScript(monitor, 'native');
    await page.addInitScript(() => {
      let fullscreen = null;
      Object.defineProperty(document, 'fullscreenElement', { get: () => fullscreen });
      Element.prototype.requestFullscreen = async function () {
        if (!window.allowFullscreen) throw Error('refused');
        fullscreen = this;
      };
      document.exitFullscreen = async () => {
        throw Error('refused');
      };
    });
    await page.clock.install();
    await page.goto(origin + '/video/' + videos[0].youtube_id);
    await page.locator('video').evaluate(v => v.play());
    await assertPlaying(page, 0);
    const key = name => page.keyboard.press(name);
    await key('p');
    await page.waitForFunction(() => document.querySelector('video').paused);
    await key('Escape');
    await key('c');
    await key('?');
    await page.getByText('Show help', { exact: true }).waitFor();
    await page.clock.fastForward(3100);
    await page.getByText('Show help', { exact: true }).waitFor({ state: 'hidden' });
    await key('f');
    await page.getByText('Unable to enter fullscreen').waitFor();
    assert.equal(await page.evaluate(() => document.fullscreenElement === null), true);
    await page.evaluate(() => {
      window.allowFullscreen = true;
    });
    await key('f');
    await page.waitForFunction(() => !!document.fullscreenElement);
    await key('f');
    await page.getByText('Unable to exit fullscreen').waitFor();
    assert.ok(
      await page.locator('video').evaluate(video => document.fullscreenElement?.contains(video)),
    );
    assert.equal(await page.locator('video').evaluate(video => video.paused), true);
    await key('p');
    await assertPlaying(page, 0);
    await collectCoverage(page);
  });

  for (const filtered of [true, false]) {
    test(
      'alpha channel pagination keeps subscriptions scoped on ' +
        (filtered ? 'filtered' : 'plain') +
        ' pages',
      async t => {
        const seen = [];
        const { page, settings } = await libraryPage(t, (route, url) => {
          if (url.pathname !== '/api/channel/') return;
          const n = Number(url.searchParams.get('page') || 0);
          assert.equal(url.searchParams.get('filter'), filtered ? 'subscribed' : null);
          if (seen.at(-1) !== n) seen.push(n);
          return send(route, {
            data: [
              {
                ...channel,
                channel_name: 'Page ' + n,
                channel_last_refresh: 1700000000000,
                channel_subs: 12,
              },
            ],
            paginate: {
              total_hits: 120,
              current_page: n,
              prev_pages: n > 2 ? [2] : [],
              next_pages: n < 3 ? [n === 2 ? 3 : 2] : [],
              last_page: 6,
              max_hits: filtered,
              params: filtered ? 'filter=subscribed' : '',
            },
          });
        });
        settings.show_subed_only = filtered ? true : null;
        await page.goto(origin + '/channel/');
        const title = n => page.getByRole('link', { name: 'Page ' + n, exact: true }).waitFor();
        const click = name => page.getByRole('link', { name, exact: true }).click();
        await title(0);
        await page.keyboard.press('ArrowLeft');
        await page.keyboard.press('ArrowRight');
        await title(2);
        await page.keyboard.press('ArrowLeft');
        await title(0);
        await click('2');
        await title(2);
        await click('3');
        await title(3);
        await click('2');
        await title(2);
        await click(filtered ? 'Max (6)' : 'Last (6)');
        await title(6);
        await click('First');
        await title(0);
        assert.deepEqual(seen, [0, 2, 0, 2, 3, 2, 6, 0]);
        await collectCoverage(page);
      },
    );
  }

  test('alpha missing download batches handle empty results, job rejection and repeat submission', async t => {
    const writes = [];
    const page = await detail(t, (route, url) => {
      if (url.pathname !== '/api/playlist/PLtest/missing/') return;
      writes.push([route.request().method(), url.search]);
      if (writes.length === 1) return route.fulfill({ status: 204 });
      if (writes.length === 2) return send(route, { error: 'Playlist unavailable' }, 409);
      return send(route, { task_id: 'accepted', count: 1 }, 202);
    });
    const start = button(page, 'Download missing (1)');
    for (const text of [
      'No missing videos to queue in the indexed playlist.',
      'Playlist unavailable',
      'Checking 1 missing video.',
    ]) {
      await start.click();
      await page.getByText(text, { exact: false }).first().waitFor();
    }
    assert.equal(await start.isDisabled(), true);
    assert.deepEqual(writes, [
      ['POST', ''],
      ['POST', ''],
      ['POST', ''],
    ]);
    await collectCoverage(page);
  });

  test('alpha playlist actions confirm saved state before changing controls', async t => {
    const writes = [];
    const path = '/api/playlist/PLtest/';
    const playlist = {
      playlist_id: 'PLtest',
      playlist_name: 'Series',
      playlist_type: 'regular',
      playlist_channel: channel.channel_name,
      playlist_channel_id: channel.channel_id,
      playlist_description: 'Test collection',
      playlist_subscribed: false,
      playlist_sort_order: 'top',
      playlist_thumbnail: '/art',
      playlist_last_refresh: '2026-12-15T00:00:00Z',
      playlist_entries: videos.map((v, idx) => ({
        ...v,
        idx,
        watched: false,
        availability: 'saved',
        downloaded: true,
      })),
    };
    const { page } = await libraryPage(t, (route, url) => {
      const req = route.request();
      if (url.pathname === '/api/playlist/') return send(route, { data: [] });
      if (url.pathname === path || url.pathname === '/api/watched/') {
        if (req.method() === 'POST') {
          const data = req.postDataJSON();
          writes.push(data);
          if (writes.length === 1) return send(route, {}, 409);
          if (url.pathname === path) Object.assign(playlist, data);
          else for (const entry of playlist.playlist_entries) entry.watched = data.is_watched;
        }
        return send(route, playlist);
      }
      if (/\/(nav|comment|similar)\/$/.test(url.pathname)) return send(route, []);
      return staff(route, url);
    });
    await page.goto(origin + '/playlist/PLtest');
    const group = page.getByRole('group', { name: 'Playlist actions' });
    await button(group, 'Subscribe').click();
    await page.getByText(/Could not verify the change/).waitFor();
    await button(group, 'Subscribe').click();
    await button(group, 'Unsubscribe').waitFor();
    await button(group, 'Mark as watched').click();
    await button(group, 'Mark as unwatched').click();
    await button(group, 'Mark as watched').waitFor();
    assert.deepEqual(writes, [
      { playlist_subscribed: true },
      { playlist_subscribed: true },
      { id: 'PLtest', is_watched: true },
      { id: 'PLtest', is_watched: false },
    ]);
    await button(group, 'Shuffle').click();
    await page.waitForURL(url => videos.some(v => url.pathname === '/video/' + v.youtube_id));
    await page
      .getByRole('navigation', { name: 'Playlist playback' })
      .getByText(/1 of 2/)
      .waitFor();
    await collectCoverage(page);
  });

  test('alpha browser preferences survive reload and invalid ratings IDs disable sharing', async t => {
    const { page } = await libraryPage(t, staff);
    await page.goto(origin + '/settings/user/');
    const preferences = [
      ['Start page on this browser', 'library'],
      ['Video controls on this browser', 'native'],
      ['Video actions on this browser', 'icons'],
      ['Missing playlist videos on this browser', 'queue'],
    ];
    for (const [name, value] of preferences) await page.getByLabel(name).selectOption(value);
    const client = page.getByLabel('YouTube ratings (optional)');
    const example = '12345-browser_test.apps.googleusercontent.com';
    await client.fill(example);
    await collectCoverage(page);
    await page.reload();
    for (const [name, value] of preferences)
      assert.equal(await page.getByLabel(name).inputValue(), value);
    assert.equal(await client.inputValue(), example);
    await client.fill('invalid');
    await page.getByText('Invalid client ID. YouTube sharing is off.').waitFor();
    assert.equal(
      await page.evaluate(() => localStorage.getItem('channelvault.youtubeClient')),
      null,
    );
    await collectCoverage(page);
  });

  test('alpha playlist dates distinguish publication, local creation and saved upload ranges', async t => {
    const day = '2024-02-29';
    const records = [
      { playlist_published: day, playlist_updated: '2025-01-02' },
      { playlist_type: 'custom', playlist_published: day, playlist_updated: day },
      { playlist_published: '2025-02-29', first_saved_upload: day, last_saved_upload: day },
      { first_saved_upload: day, last_saved_upload: '2025-01-02' },
      { playlist_published: 'unknown', playlist_updated: '2025-14-31' },
    ].map((row, i) => ({
      playlist_type: 'regular',
      playlist_name: 'List ' + i,
      playlist_id: 'PL' + i,
      playlist_last_refresh: '2026-01-01T00:00:00Z',
      playlist_channel: 'Uploader',
      playlist_channel_id: channel.channel_id,
      playlist_entries: [],
      ...row,
    }));
    const { page } = await libraryPage(t, (route, url) =>
      url.pathname === '/api/playlist/'
        ? send(route, { data: records, hidden_rules: [] })
        : staff(route, url),
    );
    await page.goto(origin + '/playlist/');
    const [first, last] = await page.evaluate(() =>
      [new Date(2024, 1, 29), new Date(2025, 0, 2)].map(d => d.toLocaleDateString()),
    );
    const row = i => page.locator('.playlist-item').filter({ hasText: 'List ' + i });
    await row(0)
      .getByText('Published · ' + first, { exact: true })
      .waitFor();
    await row(0)
      .getByText('Updated on YouTube · ' + last, { exact: true })
      .waitFor();
    await row(1)
      .getByText('Created · ' + first, { exact: true })
      .waitFor();
    assert.equal(
      await row(1)
        .getByText(/Updated on YouTube/)
        .count(),
      0,
    );
    await row(2)
      .getByText('Saved video published · ' + first, { exact: true })
      .waitFor();
    await row(3)
      .getByText('Saved video dates · ' + first + ' – ' + last, { exact: true })
      .waitFor();
    await row(4).getByText('Playlist date unavailable').waitFor();
    await collectCoverage(page);
  });
}
