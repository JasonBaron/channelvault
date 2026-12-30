import assert from 'node:assert/strict';
import { test } from 'node:test';
import { collectCoverage } from './coverage.mjs';

import { button, send, staff } from './release.mjs';

export function libraryTests({ libraryPage, origin, channel, videos }) {
  async function open(t, path, intercept) {
    const { page } = await libraryPage(t, (route, url) => {
      return staff(route, url) ?? intercept(route, url, route.request().method());
    });
    await page.clock.install();
    await page.goto(origin + path);
    return page;
  }
  test('overview chart keeps video counts, bytes and accessible interval labels in sync', async t => {
    const start = Date.UTC(2026, 0, 1);
    const points = (length, step) =>
      Array.from({ length }, (_, i) => {
        const time = start + step * i;
        return {
          date: length === 24 ? String(time) : new Date(time).toISOString().slice(0, 10),
          count: i,
          media_size: i * 1024 ** 3,
        };
      });
    const activity = {
      zone: 'UTC',
      hours: points(24, 3600000),
      days: points(90, 86400000),
      window: { start: '23:00', end: '04:00', open: false, count: 2 },
      volume: null,
    };
    const page = await open(t, '/overview/', (route, url) => {
      if (url.pathname === '/api/stats/activity/') return send(route, activity);
    });
    const chart = page.locator('.dash-chart');
    const range = page.getByLabel('Activity range');
    await range.selectOption('7');
    await chart.getByText(/602 videos added/).waitFor();
    const slider = chart.getByRole('slider', { name: 'Inspect day' });
    await slider.press('Home');
    assert.match(await slider.getAttribute('aria-valuetext'), /83 videos/);
    await slider.press('ArrowRight');
    await chart
      .locator('.dash-readout')
      .getByText(/84 videos/)
      .waitFor();
    await button(chart, 'GiB').click();
    await chart.getByText(/602.0 GiB added/).waitFor();
    await chart.getByText(/Daily breakdown/).click();
    assert.equal(await chart.locator('tbody tr').count(), 7);
    await range.selectOption('1');
    const hour = chart.getByRole('slider', { name: 'Inspect hour' });
    assert.match(await hour.getAttribute('aria-valuetext'), /23 videos/);
    await hour.hover({ position: { x: 1, y: 3 } });
    await chart
      .locator('.dash-readout')
      .getByText(/0 videos/)
      .waitFor();
    await hour.press('ArrowRight');
    assert.match(await hour.getAttribute('aria-valuetext'), /1 video · 1.0 GiB/);
    assert.equal(await chart.locator('tbody tr').count(), 24);
    await button(chart, 'Videos').click();
    await chart.getByText(/276 videos added/).waitFor();
    await collectCoverage(page);
  });

  test('storage analysis resumes polling after an interruption without starting duplicate scans', async t => {
    const methods = [];
    let state = { status: 'interrupted' };
    const page = await open(t, '/overview/', (route, url, method) => {
      if (url.pathname !== '/api/stats/media-audit/') return;
      methods.push(method);
      if (method === 'POST') {
        state = { status: 'running' };
        return send(route, { status: 'queued' }, 202);
      }
      return state ? send(route, state) : send(route, {}, 503);
    });
    const panel = page.locator('.cv-audit');
    await panel.getByText(/Scan interrupted/).waitFor();
    await button(panel, 'Scan library').click();
    await panel.getByText(/Comparing library files/).waitFor();
    assert.ok(await button(panel, 'Scanning…').isDisabled());
    state = null;
    await page.clock.fastForward(5100);
    await panel.getByText(/reach the scanner/).waitFor();
    state = {
      status: 'complete',
      time: 1735689600,
      report: {
        files: 5,
        size: 5120,
        extra: 1,
        groups: 1,
        bytes: 1024,
        linked: 1,
        skipped: 0,
        examples: [{ paths: ['a.mp4', 'b.mp4'], size: 1024, copies: 2 }],
        largest: [{ path: 'c.mp4', size: 2048 }],
      },
    };
    await button(panel, 'Check status').click();
    await panel.getByText('Review matching files').click();
    assert.deepEqual(await panel.locator('details[open] code').allTextContents(), [
      'a.mp4',
      'b.mp4',
    ]);
    await panel.getByText('Largest files').click();
    await panel.getByText('c.mp4').waitFor();
    assert.ok(await button(panel, 'Scan again').isEnabled());
    assert.equal(methods.filter(method => method === 'POST').length, 1);
    await collectCoverage(page);
  });

  test('channel suggestions deduplicate the subscription log and reject a mismatched channel', async t => {
    const ids = [channel.channel_id, 'UC' + '2'.repeat(22), 'UC' + '3'.repeat(22)];
    const writes = [];
    let reads = 0;
    const page = await open(t, '/channel/', (route, url, method) => {
      if (url.pathname === '/api/channel/') {
        if (method === 'GET') return send(route, { data: [] });
        writes.push(route.request().postDataJSON());
        return send(route, { task_id: 'sub-job' });
      }
      if (url.pathname === '/api/task/history/' && url.searchParams.get('job') === 'sub-job') {
        reads++;
        if (reads === 1) return send(route, {}, 503);
        const events =
          reads === 2 ? [] : [...ids, ids[0], 'bad'].map(item => ({ stage: 'subscribed', item }));
        return send(route, { events });
      }
      if (url.pathname === '/api/channel/policies/' && url.searchParams.has('suggestion')) {
        const id = url.searchParams.get('suggestion');
        if (id === ids[2])
          return send(route, { channel: ids[0], name: 'Wrong result', matches: [] });
        return send(route, {
          channel: id,
          name: 'Example',
          matches:
            id === ids[0]
              ? []
              : [
                  { group: 'Music', reason: 'Tag' },
                  { group: 'News', reason: 'Category' },
                ],
          profile: id === ids[0] ? 'music' : null,
          profile_name: 'Music',
        });
      }
    });
    await button(page, 'Add channel').click();
    await page.getByLabel('Subscribe to channels').fill(ids.join('\n\n'));
    await page.getByLabel(/Scan these channels now/).check();
    await button(page, 'Subscribe and scan').click();
    const review = button(page, 'Review profile suggestions');
    await review.click();
    await page.getByText(/Could not read the subscription log/).waitFor();
    await review.click();
    await page.getByText(/No subscribed channels in this log/).waitFor();
    await review.click();
    await page.getByText(/Suggested profile · Music/).waitFor();
    const link = page.getByRole('link', { name: 'Review channel settings' });
    assert.equal(
      await link.getAttribute('href'),
      '/channel/' + ids[0] + '/about/#channel-settings',
    );
    const select = page.getByLabel('Channels in this job');
    assert.equal(await select.locator('option').count(), 3);
    await select.selectOption(ids[1]);
    await page.getByText(/Mixed categories/).waitFor();
    await select.selectOption(ids[2]);
    await page.getByText('Profile suggestion unavailable.').waitFor();
    assert.equal(await link.count(), 0);
    assert.deepEqual(writes, [
      {
        data: ids.map(channel_id => ({ channel_id, channel_subscribed: true })),
        scan: true,
        review: true,
      },
    ]);
    await collectCoverage(page);
  });
  test('dismissing Continue watching preserves the playlist and position in watch history', async t => {
    const [first, second] = videos;
    const writes = [];
    const entry = {
      id: first.youtube_id,
      title: first.title,
      playlist: 'PLtest',
      position: 12,
      duration: 30,
      last_played: 1735689600,
      available: true,
      finished: false,
    };
    const { page, settings } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/video/' && url.searchParams.get('watch') === 'continue')
        return send(route, {
          data: (writes.length === 2 ? [second] : videos).map(v => ({
            ...v,
            player: { ...v.player, position: 12, progress: 40, resume_playlist: entry.playlist },
          })),
        });
      if (url.pathname.endsWith('/progress/')) {
        writes.push([url.pathname, route.request().method(), route.request().postData()]);
        return writes.length === 1 ? send(route, {}, 503) : route.fulfill({ status: 204 });
      }
      if (url.pathname === '/api/video/history/') return send(route, { items: [entry], total: 1 });
    });
    settings.view_style_home = 'grid';
    await page.goto(origin + '/library/');
    const feature = page.getByRole('region', { name: 'Continue watching' });
    const resume = '/video/' + first.youtube_id + '?t=12&playlist=PLtest';
    assert.equal(await feature.getByRole('link', { name: 'Resume' }).getAttribute('href'), resume);
    await button(feature, 'Previous video').click();
    await feature.getByRole('heading', { name: second.title }).waitFor();
    await button(feature, 'Next video').click();
    const dismiss = button(feature, 'Remove First from Continue watching');
    await feature.hover();
    await dismiss.click();
    await feature.getByText(/Could not hide video/).waitFor();
    await dismiss.click();
    await feature.getByRole('heading', { name: second.title }).waitFor();
    assert.equal(await dismiss.count(), 0);
    assert.deepEqual(
      writes,
      Array(2).fill(['/api/video/' + first.youtube_id + '/progress/', 'PATCH', null]),
    );
    await button(page, 'Watch history').click();
    const dialog = page.getByRole('dialog', { name: 'Watch history' });
    assert.equal(await dialog.getByRole('link', { name: 'Resume' }).getAttribute('href'), resume);
    assert.equal(
      await dialog.getByRole('link', { name: 'Start over' }).getAttribute('href'),
      resume.replace('t=12', 't=0'),
    );
    await collectCoverage(page);
  });

  test('history retries on reopen, hides unavailable playback and resets pagination on filtering', async t => {
    const queries = [];
    const page = await open(t, '/library/', (route, url) => {
      if (url.pathname !== '/api/video/history/') return;
      const query = Object.fromEntries(url.searchParams);
      queries.push(query);
      if (queries.length === 1) return send(route, { error: 'Unavailable' }, 503);
      if (query.partial === 'true') return send(route, { items: [], total: 0 });
      const available = query.page === '1';
      return send(route, {
        items: [
          {
            id: videos[0].youtube_id,
            title: 'Recording',
            position: 0,
            duration: 30,
            last_played: 0,
            finished: true,
            playlist: '',
            available,
          },
        ],
        total: 2,
        more: available,
      });
    });
    const show = button(page, 'Watch history');
    const dialog = page.getByRole('dialog', { name: 'Watch history' });
    await show.click();
    await dialog.getByText(/Could not load watch history/).waitFor();
    await button(dialog, 'Close').click();
    await show.click();
    assert.equal(
      await dialog.getByRole('link', { name: 'Replay' }).getAttribute('href'),
      '/video/' + videos[0].youtube_id + '?t=0',
    );
    await button(dialog, 'Next').click();
    await dialog.getByText('Unavailable').waitFor();
    assert.equal(await dialog.getByRole('link').count(), 0);
    assert.ok(await button(dialog, 'Next').isDisabled());
    await dialog.getByLabel('In progress only').check();
    await dialog.getByText('No videos in progress.').waitFor();
    assert.deepEqual(queries.at(-1), { page: '1', partial: 'true' });
    await collectCoverage(page);
  });
  test('scheduled queue distinguishes priority from immediate download and rejects missing job IDs', async t => {
    const item = {
      ...videos[0],
      channel_name: channel.channel_name,
      channel_id: channel.channel_id,
      status: 'pending',
      duration: '1:00',
    };
    const actions = [];
    const page = await open(t, '/downloads/', (route, url) => {
      if (url.pathname === '/api/download/aggs/') return send(route, { buckets: [] });
      if (url.pathname === '/api/download/')
        return send(route, {
          data: [item],
          up_next: [],
          paginate: { current_page: 1, last_page: 1, total_hits: 1 },
        });
      if (url.pathname === '/api/download/' + item.youtube_id + '/') {
        actions.push(route.request().postDataJSON());
        if (actions.length === 1) return send(route, {}, 409);
        if (actions.length === 2) return send(route, {}, 202);
        return send(route, { task_id: 'queued-job', status: 'queued' }, 202);
      }
    });
    await button(page, 'Prioritize').click();
    await page.getByText(/prioritize this item/).waitFor();
    const now = button(page, 'Download now');
    await now.click();
    await page.getByText(/start this download/).waitFor();
    const job = page.getByRole('link', { name: 'Follow download in Jobs' });
    assert.equal(await job.count(), 0);
    await now.click();
    await page.getByText(/Queued after the current download/).waitFor();
    assert.match(await job.getAttribute('href'), /job=queued-job$/);
    assert.deepEqual(actions, [{ status: 'priority' }, { status: 'now' }, { status: 'now' }]);
    await collectCoverage(page);
  });
}
