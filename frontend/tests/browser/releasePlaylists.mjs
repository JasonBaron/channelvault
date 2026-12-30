import assert from 'node:assert/strict';
import { test } from 'node:test';
import { collectCoverage } from './coverage.mjs';

import { button, send, staff } from './release.mjs';

export function playlistTests({ libraryPage, origin, channel, videos, monitor, audioClip }) {
  const channelApi = '/api/channel/' + channel.channel_id + '/';
  const catalog = origin + '/channel/' + channel.channel_id + '/playlist/';
  const playlist = {
    playlist_id: 'PLtest',
    playlist_type: 'regular',
    playlist_name: 'Series',
    playlist_channel: channel.channel_name,
    playlist_channel_id: channel.channel_id,
    playlist_last_refresh: '2026-12-15T00:00:00Z',
    playlist_subscribed: false,
    playlist_sort_order: 'top',
    playlist_thumbnail: '/art',
    playlist_entries: videos.map((v, idx) => ({
      ...v,
      idx,
      availability: idx ? 'missing' : 'saved',
      downloaded: !idx,
    })),
    playlist_counts: { downloaded: 1, total: 2, watched: 0, unwatched: 1 },
  };
  test('channel catalog keeps pagination scoped and resets it for subscription changes', async t => {
    const requests = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname !== '/api/playlist/') return;
      const query = Object.fromEntries(url.searchParams);
      requests.push(query);
      const n = Number(query.page || 0);
      return send(route, {
        data: [
          { ...playlist, playlist_name: 'Series ' + (n || 1) + ' ' + (query.subscribed ?? 'all') },
        ],
        hidden_rules: [],
        paginate: {
          current_page: n,
          total_hits: 60,
          prev_pages: n > 2 ? [2] : [],
          next_pages: n === 0 ? [2, 3] : n === 2 ? [3] : [],
          last_page: 3,
          params: 'channel=' + channel.channel_id,
        },
      });
    });
    await page.goto(catalog);
    const title = name => page.getByRole('heading', { name, exact: true }).waitFor();
    await title('Series 1 all');
    assert.equal(await button(page, 'Scan playlists').count(), 0);
    await page.getByRole('link', { name: '2', exact: true }).click();
    await title('Series 2 all');
    await page.keyboard.press('ArrowRight');
    await title('Series 3 all');
    await page.keyboard.press('ArrowLeft');
    await title('Series 2 all');
    const scope = page.getByLabel('Subscription status');
    for (const value of ['true', 'false', 'all']) {
      await scope.selectOption(value);
      await title('Series 1 ' + value);
      assert.equal(requests.at(-1).page, undefined);
    }
    assert.ok(
      requests.every(
        q => q.channel === channel.channel_id && q.counts === 'true' && q.visibility === 'visible',
      ),
    );
    await page.getByRole('heading', { name: 'Series 1 all' }).click();
    await page.waitForURL('**/playlist/PLtest*');
    await collectCoverage(page);
  });

  test('channel catalog restores hidden playlists only after acknowledgement', async t => {
    const writes = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/playlist/visibility/') {
        writes.push(route.request().postDataJSON());
        return writes.length === 1 ? send(route, {}, 409) : route.fulfill({ status: 204 });
      }
      if (url.pathname === '/api/playlist/') {
        const hidden = writes.length < 2;
        return send(route, {
          data: hidden && url.searchParams.get('visibility') !== 'all' ? [] : [playlist],
          hidden_rules: hidden ? [{ kind: 'playlist', target: 'PLtest', label: 'Series' }] : [],
        });
      }
    });
    await page.goto(catalog);
    await button(page, 'Show hidden (1)').click();
    await page.getByRole('heading', { name: 'Series' }).waitFor();
    await button(page, 'Restore').click();
    await page.getByText(/Could not change visibility/).waitFor();
    await button(page, 'Restore').click();
    await button(page, 'Hide again').click();
    await button(page, 'Show hidden').waitFor();
    assert.equal(await button(page, 'Restore').count(), 0);
    const restore = { kind: 'playlist', target: playlist.playlist_id, hide: false };
    assert.deepEqual(writes, [restore, restore]);
    await collectCoverage(page);
  });

  test('channel catalog tracks a delayed scan, reports interruption and refreshes on retry', async t => {
    const submissions = [];
    let polls = 0;
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === channelApi && route.request().method() === 'POST') {
        submissions.push(route.request().postDataJSON());
        if (submissions.length === 1) return send(route, {}, 503);
        return send(route, { task_id: 'scan-' + submissions.length }, 202);
      }
      if (url.pathname.startsWith('/api/task/by-id/scan-')) {
        polls++;
        if (polls === 1) return send(route, {}, 404);
        return send(route, { status: polls === 2 ? 'REVOKED' : 'SUCCESS' });
      }
      if (url.pathname === '/api/playlist/')
        return send(route, { data: polls === 3 ? [playlist] : [] });
      return staff(route, url);
    });
    await page.clock.install();
    await page.goto(catalog);
    const scan = button(page, 'Scan playlists');
    await scan.click();
    await page.getByText(/Could not confirm the playlist scan/).waitFor();
    await scan.click();
    const job = page.getByRole('link', { name: 'View job log' });
    assert.match(await job.getAttribute('href'), /job=scan-2$/);
    assert.ok(await button(page, 'Scanning…').isDisabled());
    const tick = async (ms, id) => {
      const response = page.waitForResponse('**/api/task/by-id/scan-' + id + '/');
      await page.clock.fastForward(ms);
      await (await response).finished();
    };
    await tick(4100, 2);
    await tick(7100, 2);
    await page.getByText(/Playlist scan interrupted/).waitFor();
    await scan.click();
    await button(page, 'Scanning…').waitFor();
    await tick(4100, 3);
    await page.getByRole('heading', { name: 'Series' }).waitFor();
    assert.ok(await scan.isEnabled());
    assert.deepEqual(submissions, Array(3).fill({ scan_playlists: true }));
    await collectCoverage(page);
  });
  test('activity shows stream progress, retries failed stop requests and recovers after an outage', async t => {
    const transfer = {
      phase: 'transfer',
      downloaded: 1024,
      total: 4096,
      estimated: true,
      speed: 512,
      eta: 6,
      title: 'Recording',
      channel: 'Series',
      steps: { transfer: 5, prepare: 1 },
    };
    const download = {
      id: 'queue-job',
      title: 'Queue',
      group: 'download:run',
      api_stop: true,
      transfer,
      messages: [],
    };
    const scan = {
      id: 'catalog-job',
      title: 'Playlist discovery',
      group: 'playlist',
      api_stop: true,
      progress: 0.5,
      messages: ['Scanning playlist'],
    };
    let notices = [download, scan];
    const stops = [];
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/notification/')
        return notices ? send(route, notices) : send(route, {}, 503);
      if (url.pathname.startsWith('/api/task/by-id/') && route.request().method() === 'POST') {
        stops.push([url.pathname, route.request().postDataJSON()]);
        return stops.length % 2 ? send(route, {}, 503) : route.fulfill({ status: 204 });
      }
      return staff(route, url);
    });
    await page.clock.install();
    await page.goto(catalog);
    await button(page, 'Activity · 25.0%').click();
    const panel = page.getByRole('dialog', { name: 'Activity' });
    const stream = panel.getByRole('progressbar', { name: 'Current stream' });
    assert.equal(await stream.getAttribute('value'), '25');
    await panel.getByText(/of about 4 KiB/).waitFor();
    await panel.getByText('00:06 left in stream').waitFor();
    await panel.getByText('Steps', { exact: true }).click();
    assert.deepEqual(await panel.getByRole('listitem').allTextContents(), [
      '+1s · Checking formats',
      '+5s · Downloading (now)',
    ]);
    const stop = button(panel, 'Stop after this video');
    await stop.click();
    await panel.getByText(/confirm the stop request/).waitFor();
    await stop.click();
    await panel.getByText(/current video can finish/).waitFor();
    assert.equal(await stop.count(), 0);
    const stopScan = button(panel, 'Stop task');
    await stopScan.click();
    await panel.getByText(/Could not stop the task/).waitFor();
    await stopScan.click();
    assert.ok(await button(panel, 'Stop requested').isDisabled());
    assert.deepEqual(
      stops,
      ['queue-job', 'queue-job', 'catalog-job', 'catalog-job'].map(id => [
        '/api/task/by-id/' + id + '/',
        { command: 'stop' },
      ]),
    );
    notices = null;
    await page.clock.fastForward(1100);
    await panel.getByText(/Updates unavailable/).waitFor();
    assert.equal(await stream.count(), 0);
    notices = [];
    await page.clock.fastForward(5100);
    await panel.getByText('No current tasks.').waitFor();
    await button(panel, 'Close activity').click();
    await button(page, 'Activity · Idle').waitFor();
    await collectCoverage(page);
  });

  test('playlist deletion cancels safely and requires a fresh preview after a stale token', async t => {
    const operations = [];
    let token = 0;
    const { page } = await libraryPage(t, (route, url) => {
      if (url.pathname === '/api/playlist/PLtest/') return send(route, playlist);
      if (url.pathname === '/api/playlist/') return send(route, { data: [] });
      if (url.pathname === '/api/playlist/PLtest/remove/') {
        const body = route.request().postDataJSON();
        operations.push(body);
        if (body.action === 'preview')
          return send(route, {
            token: 'revision-' + ++token,
            name: 'Series',
            entries: 2,
            saved: 1,
            subscribed: true,
          });
        return token === 2
          ? send(route, { error: 'Playlist has changed' }, 409)
          : route.fulfill({ status: 204 });
      }
      return staff(route, url);
    });
    await page.goto(origin + '/playlist/PLtest');
    const preview = button(page, 'Delete playlist');
    const group = page.getByRole('group', { name: 'Confirm playlist deletion' });
    await preview.click();
    await group.getByText(/ends the playlist subscription/).waitFor();
    await button(group, 'Cancel').click();
    assert.deepEqual(operations, [{ action: 'preview' }]);
    await preview.click();
    await button(group, 'Delete playlist only').click();
    await page.getByText('Playlist has changed').waitFor();
    await preview.click();
    await button(group, 'Delete playlist only').click();
    await page.waitForURL(origin + '/playlist/');
    assert.deepEqual(operations, [
      { action: 'preview' },
      { action: 'preview' },
      { action: 'remove', token: 'revision-2' },
      { action: 'preview' },
      { action: 'remove', token: 'revision-3' },
    ]);
    await collectCoverage(page);
  });
  for (const action of ['Resume audio', 'Listen all', 'Play all']) {
    test(
      'playlist ' + action + ' skips unavailable entries and keeps the requested playback mode',
      async t => {
        const [first, second] = videos;
        const audio = audioClip();
        const requested = [];
        const saved = videos.map(v => ({ ...v, availability: 'saved', downloaded: true }));
        const missing = {
          ...playlist.playlist_entries[1],
          youtube_id: '33333333333',
          title: 'Offline',
        };
        const { page } = await libraryPage(t, (route, url) => {
          if (url.pathname === '/api/playlist/PLtest/')
            return send(route, {
              ...playlist,
              playlist_entries: [saved[0], missing, saved[1]],
              resume: {
                video: second.youtube_id,
                position: 2,
                seconds: 8,
                audio: true,
                shuffled: false,
              },
            });
          if (/\/(nav|similar|comment)\/$/.test(url.pathname)) return send(route, []);
          if (url.pathname.endsWith('/audio/')) {
            requested.push(url.pathname);
            return route.fulfill({ body: audio, contentType: 'audio/mp4' });
          }
          return staff(route, url);
        });
        await page.addInitScript(monitor, 'native');
        await page.goto(origin + '/playlist/PLtest');
        const actions = page.getByRole('group', { name: 'Playlist actions' });
        const resume = action === 'Resume audio';
        const listening = action !== 'Play all';
        const start = resume
          ? actions.getByRole('button', { name: /Resume audio · 2 of 2/ })
          : button(actions, action);
        await start.click();
        const controls = page.getByRole('navigation', { name: 'Playlist playback' });
        const check = async (item, position) => {
          await page.waitForURL(origin + '/video/' + item.youtube_id);
          await controls.getByText(new RegExp(position + ' of 2')).waitFor();
          await page.waitForFunction(
            ({ listening, path }) => {
              const v = document.querySelector('video');
              return (
                v &&
                v.readyState >= 2 &&
                (listening ? v.currentSrc.startsWith('blob:') : v.currentSrc.includes(path))
              );
            },
            { listening, path: item.media_url },
          );
          assert.equal(await page.locator('video').count(), 1);
          assert.equal(
            await page.evaluate(() => window.players.filter(p => !p.paused).length <= 1),
            true,
          );
        };
        if (!resume) {
          await check(first, 1);
          await button(controls, 'Stop autoplay').click();
          await button(controls, 'Start autoplay').click();
          await button(controls, 'Next').click();
        }
        await check(second, 2);
        assert.ok(await button(controls, 'Next').isDisabled());
        if (resume) assert.ok(await page.locator('video').evaluate(v => v.currentTime >= 7.9));
        const expected = resume ? [second] : listening ? videos : [];
        assert.deepEqual(
          requested,
          expected.map(v => '/api/video/' + v.youtube_id + '/audio/'),
        );
        await collectCoverage(page);
      },
    );
  }
}
