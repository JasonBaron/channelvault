import assert from 'node:assert/strict';
import { test } from 'node:test';
import { collectCoverage } from './coverage.mjs';

const button = (scope, name) => scope.getByRole('button', { name, exact: true });
const send = (route, json, status = 200) => route.fulfill({ json, status });
function staff(route, url) {
  if (url.pathname === '/api/user/account/')
    return send(route, { id: 1, is_staff: true, groups: [] });
}

export function continuityTests({ libraryPage, origin, videos, channel, monitor, assertPlaying }) {
  const first = videos[0];
  const path = '/video/' + first.youtube_id;

  async function player(t, extra, progress) {
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api' + path + '/') return send(route, { ...first, ...extra });
      if (/\/(nav|similar|comment)\/$/.test(url.pathname)) return send(route, []);
      if (url.pathname === '/api' + path + '/progress/' && route.request().method() === 'POST')
        return progress?.(route, route.request().postDataJSON()) ?? send(route, { watched: false });
      if (url.pathname.endsWith('.vtt'))
        return route.fulfill({
          contentType: 'text/vtt',
          body: 'WEBVTT\n\n00:00:01.000 --> 00:00:10.000\nTest\n',
        });
    });
    await page.addInitScript(monitor, 'native');
    await page.goto(origin + path);
    await page.locator('video').evaluate(v => v.play());
    await assertPlaying(page, 0);
    return page;
  }

  test('continuity keeps one player through shortcuts, captions, chapter selection and reload', async t => {
    const page = await player(t, {
      chapters: [
        { startTime: 0, text: 'Intro' },
        { startTime: 14, text: 'Main' },
      ],
      subtitles: ['en', 'fr'].map(lang => ({
        name: lang,
        lang,
        media_url: '/' + lang + '.vtt',
        source: 'auto',
      })),
    });
    const media = page.locator('video');
    const key = k => page.keyboard.press(k);
    await key('p');
    await page.waitForFunction(() => document.querySelector('video').paused);
    await media.evaluate(v => {
      v.currentTime = 7;
      v.volume = 0.4;
      v.textTracks[1].mode = 'showing';
    });
    await key('ArrowRight');
    assert.equal(await media.evaluate(v => v.currentTime), 12);
    await key('ArrowLeft');
    assert.equal(await media.evaluate(v => v.currentTime), 7);
    await key('c');
    assert.equal(await media.evaluate(v => v.textTracks[1].mode), 'hidden');
    await key('c');
    assert.equal(await media.evaluate(v => v.textTracks[1].mode), 'showing');
    await key('m');
    await page.waitForFunction(() => document.querySelector('video').muted);
    await key('m');
    await key('>');
    await page.waitForFunction(() => localStorage.playerSpeed === '1.25');
    await key('<');
    await page.waitForFunction(() => localStorage.playerSpeed === '1');
    await key('>');
    await key('=');
    assert.equal(await media.evaluate(v => v.playbackRate), 1);
    await key('t');
    await page.locator('.player-wrapper.theater-mode').waitFor();
    await key('Escape');
    await page.locator('.player-wrapper.theater-mode').waitFor({ state: 'hidden' });
    const chapters = page.getByLabel('Jump to chapter');
    await chapters.focus();
    await key('p');
    assert.equal(await media.evaluate(v => v.paused), true);
    await chapters.selectOption('14');
    await assertPlaying(page, 0);
    assert.ok(await media.evaluate(v => v.currentTime >= 14 && !v.muted));
    await chapters.blur();
    await key('>');
    await page.waitForFunction(() => localStorage.playerSpeed === '1.25');
    await collectCoverage(page);
    await page.reload();
    await media.evaluate(v => v.play());
    await assertPlaying(page, 0);
    assert.deepEqual(await media.evaluate(v => [v.volume, v.playbackRate]), [0.4, 1.25]);
    await collectCoverage(page);
  });

  test('continuity skips only flagged sponsor segments and retires the notice', async t => {
    const page = await player(t, {
      sponsorblock: {
        is_enabled: true,
        segments: [
          { UUID: 'a', actionType: 'skip', segment: [5, 9] },
          { UUID: 'b', actionType: 'mute', segment: [12, 16] },
        ],
      },
    });
    const media = page.locator('video');
    await media.evaluate(v => {
      v.pause();
      v.currentTime = 5.1;
    });
    const skipped = page.getByText(/Skipped sponsor segment/);
    await skipped.waitFor();
    assert.equal(await media.evaluate(v => v.currentTime), 9);
    await media.evaluate(v => {
      v.currentTime = 12.1;
      return new Promise(resolve => v.addEventListener('seeked', () => resolve(), { once: true }));
    });
    assert.equal(await media.evaluate(v => v.currentTime), 12.1);
    await media.evaluate(v => {
      v.currentTime = 21;
    });
    await skipped.waitFor({ state: 'hidden' });
    await collectCoverage(page);
  });

  test('page hide saves one early checkpoint and later playback recovers from a failed save', async t => {
    const writes = [];
    const page = await player(t, {}, (route, body) => {
      writes.push(body);
      return writes.length === 1
        ? send(route, { error: 'retry' }, 503)
        : send(route, { watched: true });
    });
    const checkpoint = () =>
      page.waitForResponse(r => r.url().endsWith('/progress/') && r.request().method() === 'POST');
    const media = page.locator('video');
    const failed = checkpoint();
    await media.evaluate(v => {
      v.currentTime = 4;
      window.dispatchEvent(new PageTransitionEvent('pagehide'));
      v.currentTime = 7;
      window.dispatchEvent(new PageTransitionEvent('pagehide'));
      window.dispatchEvent(new PageTransitionEvent('pagehide'));
    });
    assert.equal((await failed).status(), 503);
    const retried = checkpoint();
    await media.evaluate(v => {
      v.currentTime = 19;
      v.dispatchEvent(new Event('timeupdate'));
    });
    assert.equal((await retried).status(), 200);
    assert.equal(writes.length, 2);
    assert.ok(writes[0].position >= 7 && writes[0].position < 8);
    assert.ok(writes[1].position >= 19 && writes[1].position < 21);
    assert.ok(writes.every(body => !body.ended));
    await assertPlaying(page, 0);
    await collectCoverage(page);
  });

  test('continuity serializes completion behind a delayed failed checkpoint', async t => {
    const writes = [];
    const checkpoint = Promise.withResolvers();
    const page = await player(t, {}, (route, body) => {
      writes.push(body);
      if (writes.length === 1)
        return checkpoint.promise.then(() =>
          route.fulfill({ status: 503, json: { error: 'retry' } }),
        );
      return send(route, { watched: !!body.ended });
    });
    const media = page.locator('video');
    const saved = page.waitForRequest(r => r.url().endsWith('/progress/') && r.method() === 'POST');
    await media.evaluate(v => {
      v.currentTime = 12;
    });
    await saved;
    await media.evaluate(v => {
      v.currentTime = v.duration - 0.35;
    });
    await page.waitForFunction(() => document.querySelector('video')?.ended);
    assert.equal(writes.length, 1);
    assert.ok(writes[0].position >= 12 && writes[0].position < 20 && !writes[0].ended);
    const final = page.waitForResponse(
      r => r.url().endsWith('/progress/') && r.request().postDataJSON()?.ended,
    );
    checkpoint.resolve();
    await final;
    assert.equal(writes.filter(w => w.ended).length, 1);
    assert.ok(writes.at(-1).ended && writes.at(-1).position >= 29.9);
    await collectCoverage(page);
  });

  const items = videos.map(video => ({
    ...video,
    channel_name: channel.channel_name,
    channel_id: channel.channel_id,
    status: 'pending',
    duration: '0:30',
  }));
  const [one, two] = items.map(row => row.youtube_id);
  async function queue(t, snapshot, write) {
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/user/account/')
        return send(route, { id: 1, is_staff: true, groups: [] });
      if (url.pathname === '/api/download/aggs/')
        return send(route, {
          buckets: [
            { key: ['Creator', channel.channel_id], doc_count: 2 },
            { key: ['Other', 'other'], doc_count: 1 },
          ],
        });
      if (!url.pathname.startsWith('/api/download/')) return;
      const req = route.request();
      if (req.method() !== 'GET') return write(route, url, req);
      const data = snapshot(url);
      return send(route, {
        ...data,
        paginate: { total_hits: data.data.length, current_page: 1, last_page: 1 },
      });
    });
    await page.goto(origin + '/downloads/');
    return page;
  }

  test('continuity refreshes the schedule revision before retry and blocks moves with errors', async t => {
    const writes = [];
    const page = await queue(
      t,
      () => ({
        data: [items[0], { ...items[1], message: 'Unavailable' }],
        scheduled: {
          revision: writes.length + 1,
          first: writes.length === 1 ? [one] : [],
          last: [],
        },
      }),
      (route, url, req) => {
        writes.push([url.pathname, req.method(), req.postDataJSON()]);
        return route.fulfill({ status: writes.length === 1 ? 409 : 204 });
      },
    );
    const group = page.getByRole('group', { name: 'Move First', exact: true });
    await button(group, 'Move to top').click();
    await page.getByText(/Queue changed. Check the refreshed list/).waitFor();
    await group.getByText('First #1').waitFor();
    assert.ok(await button(group, 'Move up').isDisabled());
    await button(group, 'Restore automatic order').click();
    await page.getByText('Scheduled order updated.').waitFor();
    await group.getByText('First #1').waitFor({ state: 'hidden' });
    const batch = page.getByRole('group', { name: 'downloads actions' });
    await batch.getByLabel(/Select page/).check();
    await batch.getByLabel('Bulk downloads').selectOption('Move to bottom');
    await batch.getByText(/Clear errors or deselect/).waitFor();
    assert.ok(await button(batch, 'Apply').isDisabled());
    await page.getByLabel('Select Second', { exact: true }).uncheck();
    await button(batch, 'Apply').click();
    await batch.getByText(/1 processed/).waitFor();
    assert.deepEqual(
      writes,
      ['top', 'auto', 'bottom'].map((action, i) => [
        '/api/download/order/',
        'POST',
        { ids: [one], action, revision: i + 1 },
      ]),
    );
    await collectCoverage(page);
  });

  test('continuity removes pinned videos from Up next without deleting their pending downloads', async t => {
    const writes = [];
    const page = await queue(
      t,
      () => ({
        data: items,
        up_next: writes.length === 0 ? items : writes.length === 1 ? [...items].reverse() : [],
      }),
      (route, url, req) => {
        writes.push([url.pathname, req.method(), req.postDataJSON()]);
        return route.fulfill({ status: 204 });
      },
    );
    const pinned = page.locator('.cv-up-next');
    await button(
      pinned.getByRole('group', { name: 'Move Second', exact: true }),
      'Move up',
    ).click();
    await pinned.locator('li').first().getByLabel('Select Second', { exact: true }).waitFor();
    const batch = pinned.getByRole('group', { name: 'Up next actions', exact: true });
    await batch.getByLabel(/Select all/).check();
    await batch.getByLabel('Bulk Up next').selectOption('Remove from Up next');
    await button(batch, 'Apply').click();
    await pinned.waitFor({ state: 'hidden' });
    await page.getByText(/These videos stay in the regular queue/).waitFor();
    for (const item of items)
      await page.getByRole('heading', { name: item.title, exact: true }).waitFor();
    assert.deepEqual(writes, [
      ['/api/download/' + two + '/', 'PATCH', { action: 'before', anchor: one }],
      ['/api/download/order/', 'PATCH', { ids: [two, one], action: 'remove' }],
    ]);
    await collectCoverage(page);
  });

  test('continuity cancels a bulk removal and stops at the first rejected item on confirmation', async t => {
    const writes = [];
    const rows = [...items, { ...items[0], youtube_id: '33333333333', title: 'Third' }];
    const page = await queue(
      t,
      () => ({ data: writes.length ? rows.slice(1) : rows }),
      (route, url, req) => {
        writes.push([req.method(), url.pathname]);
        return route.fulfill({ status: writes.length === 1 ? 204 : 409 });
      },
    );
    const batch = page.getByRole('group', { name: 'downloads actions' });
    await batch.getByLabel(/Select page/).check();
    await batch.getByLabel('Bulk downloads').selectOption('Remove from queue');
    const dialog = page.getByRole('dialog');
    await button(batch, 'Review').click();
    await button(dialog, 'Cancel').click();
    await dialog.waitFor({ state: 'hidden' });
    assert.deepEqual(writes, []);
    await button(batch, 'Review').click();
    await button(dialog, 'Remove from queue').click();
    await batch.getByText(/Stopped after 1 of 3/).waitFor();
    await batch.getByLabel('Select page (2)').waitFor();
    assert.equal(await page.locator('input[name=selected-item]:checked').count(), 0);
    assert.deepEqual(
      writes,
      [one, two].map(id => ['DELETE', '/api/download/' + id + '/']),
    );
    await collectCoverage(page);
  });

  test('continuity invalidates removal confirmation on browser back, text search and failed loads', async t => {
    const writes = [];
    const page = await queue(
      t,
      () => ({ data: [] }),
      (route, url, req) => {
        writes.push([req.method(), url.pathname]);
        return route.fulfill({ status: 204 });
      },
    );
    await button(page, 'Show Advanced').click();
    const advanced = page.locator('.settings-group').filter({ hasText: 'Bulk actions' });
    const forget = button(advanced, 'Forget');
    const confirm = button(advanced, 'Forget all matching items');
    await page.locator('#channel_filter').selectOption(channel.channel_id);
    await page.waitForURL(url => url.searchParams.has('channel'));
    await forget.click();
    await confirm.waitFor();
    await page.goBack();
    await page.waitForURL(url => !url.searchParams.has('channel'));
    await forget.waitFor();
    assert.equal(await confirm.count(), 0);
    await forget.click();
    await confirm.waitFor();
    await page.getByLabel('Search the download queue').fill('one');
    await page.getByText(/Clear the text search/).waitFor();
    assert.equal(await confirm.count(), 0);
    await button(advanced, 'Clear').click();
    await forget.waitFor();
    assert.equal(await confirm.count(), 0);
    await page.route('**/api/download/?*', route =>
      route.fulfill({ status: 503, json: { error: 'Unavailable' } }),
    );
    await button(page, 'Ready').click();
    await page.getByText(/Some information could not load/).waitFor();
    assert.equal(await button(advanced, 'Clear Errors').count(), 0);
    assert.deepEqual(writes, []);
    await collectCoverage(page);
  });

  test('continuity preserves pending filters and waits for the matching queue before bulk edits', async t => {
    const writes = [];
    const page = await queue(
      t,
      () => ({ data: [] }),
      (route, url, req) => {
        writes.push([req.method(), Object.fromEntries(url.searchParams), req.postDataJSON()]);
        return route.fulfill({ status: 204 });
      },
    );
    await button(page, 'Show Advanced').click();
    const advanced = page.locator('.settings-group').filter({ hasText: 'Bulk actions' });
    await button(advanced, 'Forget').click();
    await button(advanced, 'Forget all matching items').waitFor();
    // Hold the route loader and then the list itself. The controls must be safe during both waits.
    const navigation = Promise.withResolvers();
    const listing = Promise.withResolvers();
    await page.route('**/api/ping/', async route => {
      await navigation.promise;
      await route.fallback();
    });
    await page.route('**/api/download/?*', async route => {
      if (route.request().method() === 'GET') {
        await listing.promise;
      }
      await route.fallback();
    });
    try {
      await page.locator('#channel_filter').selectOption(channel.channel_id);
      await page.locator('#vid_type_filter').selectOption('streams');
      await button(page, 'Needs attention').click();
      assert.equal(await button(advanced, 'Clear Errors').count(), 0);
      assert.equal(await button(advanced, 'Forget all matching items').count(), 0);
      const request = page.waitForRequest(
        r => r.method() === 'GET' && r.url().includes('/api/download/?'),
      );
      navigation.resolve();
      await page.waitForURL(url => url.searchParams.get('error') === 'true');
      const location = new URL(page.url());
      assert.equal(location.searchParams.get('channel'), channel.channel_id);
      assert.equal(location.searchParams.get('vid-type'), 'streams');
      const url = new URL((await request).url());
      assert.equal(url.searchParams.get('channel'), channel.channel_id);
      assert.equal(url.searchParams.get('vid_type'), 'streams');
      assert.equal(url.searchParams.get('error'), 'true');
      assert.equal(await button(advanced, 'Clear Errors').count(), 0);
      assert.deepEqual(writes, []);
    } finally {
      navigation.resolve();
      listing.resolve();
    }
    await page.getByText(/Bulk removal is unavailable/).waitFor();
    assert.equal(await button(advanced, 'Forget').count(), 0);
    const saved = page.waitForResponse(
      r => r.request().method() === 'PATCH' && r.url().includes('/api/download/'),
    );
    await button(advanced, 'Clear Errors').click();
    await saved;
    assert.deepEqual(writes, [
      [
        'PATCH',
        { filter: 'pending', channel: channel.channel_id, vid_type: 'streams', error: 'true' },
        { status: 'clear_error' },
      ],
    ]);
    await collectCoverage(page);
  });

  test('watch history recovers from HTTP errors and malformed responses on reopen', async t => {
    const responses = [
      [503, { detail: 'Unavailable' }],
      [500, { items: [], total: 0 }],
      [200, { items: {} }],
      [200, { items: [], total: 0 }],
    ];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname !== '/api/video/history/') return;
      const [status, data] = responses.shift();
      return send(route, data, status);
    });
    await page.goto(origin + '/library/');
    const dialog = page.getByRole('dialog', { name: 'Watch history' });
    for (let i = 0; i < 3; i++) {
      await button(page, 'Watch history').click();
      await dialog.getByRole('alert').filter({ hasText: 'Could not load watch history' }).waitFor();
      assert.equal(await dialog.getByRole('link').count(), 0);
      await button(dialog, 'Close').click();
    }
    await button(page, 'Watch history').click();
    await dialog.getByText('No playback history yet.').waitFor();
    assert.deepEqual(responses, []);
    await collectCoverage(page);
  });

  test('rejected download settings keep the edit available until a successful retry', async t => {
    const downloads = { sleep_interval: 30, add_metadata: false };
    const writes = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/channel/policies/') return send(route, {}, 503);
      if (url.pathname !== '/api/appsettings/config/') return staff(route, url);
      if (route.request().method() === 'POST') {
        const change = route.request().postDataJSON();
        writes.push(change);
        if (writes.length === 1) return send(route, { error: 'Try later' }, 503);
        if (writes.length === 2) return send(route, { sleep_interval: ['Invalid'] }, 400);
        if (writes.length === 3) return send(route, { error: 'Rejected' });
        Object.assign(downloads, change.downloads);
      }
      return send(route, { downloads, subscriptions: {}, application: { enable_cast: false } });
    });
    await page.goto(origin + '/settings/application/');
    await page.locator('#downloads summary').click();
    const field = page.locator('input[name="downloads.sleep_interval"]');
    const panel = field.locator('..');
    await field.fill('45');
    for (let i = 0; i < 3; i++) {
      await button(panel, 'Update').click();
      await panel.getByRole('alert').waitFor();
      assert.equal(await panel.getByRole('status').count(), 0);
      assert.equal(await field.inputValue(), '45');
    }
    await button(panel, 'Update').click();
    await panel.getByText('Saved', { exact: true }).waitFor();
    await button(panel, 'Update').waitFor({ state: 'hidden' });
    assert.equal(await field.inputValue(), '45');
    assert.deepEqual(writes, Array(4).fill({ downloads: { sleep_interval: 45 } }));
    await collectCoverage(page);
  });

  test('failed toggle changes keep the confirmed value and show a save notice', async t => {
    const writes = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/channel/policies/') return send(route, {}, 503);
      if (url.pathname !== '/api/appsettings/config/') return staff(route, url);
      if (route.request().method() === 'POST') {
        writes.push(route.request().postDataJSON());
        return send(route, { detail: 'Unavailable' }, 503);
      }
      return send(route, {
        downloads: { add_metadata: false },
        subscriptions: {},
        application: { enable_cast: false },
      });
    });
    await page.goto(origin + '/settings/application/');
    await page.locator('#metadata summary').click();
    const toggle = page.locator('input[name="downloads.add_metadata"]');
    await toggle.press('Space');
    await page.getByText(/Could not confirm the settings change/).waitFor();
    assert.equal(await toggle.isChecked(), false);
    assert.deepEqual(writes, [{ downloads: { add_metadata: true } }]);
    await collectCoverage(page);
  });
}
