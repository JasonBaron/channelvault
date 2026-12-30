// Run after npm run build. Only local build files and synthetic media are served.
import { assets, collectCoverage } from './coverage.mjs';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { test } from 'node:test';
import { chromium } from 'playwright-core';

const origin = 'https://cv.test';
const channel = {
  channel_id: 'UC' + '1'.repeat(22),
  channel_name: 'Test channel',
  channel_subscribed: true,
  channel_overwrites: {},
  channel_tags: [],
};
const channelPath = '/channel/' + channel.channel_id;
const videos = ['First', 'Second'].map((title, index) => ({
  title,
  channel,
  youtube_id: String(index + 1).repeat(11),
  vid_type: 'videos',
  stats: { view_count: 1 },
  player: { watched: false, duration: 30, duration_str: '0:30' },
  media_url: '/fixture-' + index + '.mp4',
  vid_thumb_url: '/art',
  streams: [],
  active: true,
  published: '2026-10-01',
  description: 'Test',
}));
const api = new Map(
  Object.entries({
    '/api/ping/': { response: 'pong', user: 1, version: 'trial' },
    '/api/user/me/': {
      stylesheet: 'midnight.css',
      page_size: 20,
      sort_by: 'published',
      sort_order: 'desc',
      view_style_home: 'list',
      grid_items: 3,
    },
    '/api/user/account/': { id: 1, is_staff: false, is_superuser: false, groups: [] },
    '/api/appsettings/config/': {
      downloads: {},
      subscriptions: {},
      application: { enable_cast: false },
    },
    '/api/appsettings/snapshot/': { snapshots: [] },
    '/api/notification/': [],
    ['/api' + channelPath + '/']: channel,
    ['/api' + channelPath + '/nav/']: {},
    ['/api' + channelPath + '/aggs/']: {
      total_items: { value: 2 },
      total_duration: { value_str: '60 s' },
      total_size: { value: 4096 },
    },
    '/api/video/': { data: videos },
    ...Object.fromEntries(videos.map(video => ['/api/video/' + video.youtube_id + '/', video])),
  }),
);
const files = new Map(
  readdirSync(assets, { recursive: true, withFileTypes: true })
    .filter(entry => entry.isFile())
    .map(entry => {
      const file = resolve(entry.parentPath, entry.name);
      return [file.slice(resolve(assets).length), file];
    }),
);
// Only use system or Homebrew installations, independent of the runner's PATH.
const ffmpeg = ['/usr/bin/ffmpeg', '/opt/homebrew/bin/ffmpeg', '/usr/local/bin/ffmpeg'].find(
  existsSync,
);
if (!ffmpeg) throw new Error('Install FFmpeg with the system package manager or Homebrew');
const clip = execFileSync(
  ffmpeg,
  [
    '-hide_banner',
    '-loglevel',
    'error',
    '-f',
    'lavfi',
    '-i',
    'color=c=blue:s=160x90:r=5',
    '-f',
    'lavfi',
    '-i',
    'anullsrc=r=44100:cl=mono',
    '-t',
    '30',
    '-c:v',
    'libx264',
    '-c:a',
    'aac',
    '-movflags',
    'frag_keyframe+empty_moov',
    '-f',
    'mp4',
    'pipe:1',
  ],
  { env: { PATH: '/usr/bin:/bin' } },
);

function respond(route) {
  const url = new URL(route.request().url());
  if (url.origin !== origin) return route.abort();
  const path = url.pathname;
  if (path.startsWith('/api/')) return route.fulfill({ json: api.get(path) ?? {} });
  if (videos.some(v => v.media_url === path))
    return route.fulfill({ body: clip, contentType: 'video/mp4' });
  if (path === '/art') return route.fulfill({ status: 204 });
  const asset = files.get(path) ?? files.get('/index.html');
  return route.fulfill({ path: asset });
}

// A DOM query alone misses autoplay from a discarded Suspense render.
function monitor(mode) {
  if (location.origin !== 'https://cv.test') return;
  localStorage.setItem('channelvault.player', mode);
  window.players = [];
  window.detached = [];
  const create = Document.prototype.createElement;
  Document.prototype.createElement = function (...args) {
    const element = create.apply(this, args);
    if (element instanceof HTMLMediaElement) {
      window.players.push(element);
      for (const event of ['play', 'playing'])
        element.addEventListener(event, () => {
          if (!element.isConnected) window.detached.push(event);
        });
    }
    return element;
  };
}

async function assertPlaying(page, index) {
  await page.waitForFunction(
    path =>
      window.players.some(
        p => p.isConnected && p.currentSrc.includes(path) && !p.paused && p.currentTime > 0.15,
      ),
    videos[index].media_url,
  );
  assert.deepEqual(await page.evaluate(() => window.detached), [], 'media started before mount');
  assert.equal(await page.evaluate(() => window.players.filter(p => !p.paused).length), 1);
}

for (const mode of ['enhanced', 'native']) {
  test(
    mode + ' playback belongs to one mounted player across reload, tabs and selection',
    { timeout: 45000 },
    async t => {
      const browser = await chromium.launch({
        channel: 'chrome',
        args: ['--autoplay-policy=no-user-gesture-required'],
      });
      t.after(() => browser.close());
      const context = await browser.newContext();
      context.setDefaultTimeout(9000);
      const errors = [];
      context.on('page', p => p.on('pageerror', e => errors.push(e.message)));
      await context.route('**/*', respond);
      await context.addInitScript(monitor, mode);
      const first = await context.newPage();
      const url = origin + channelPath + '?videoId=' + videos[0].youtube_id;
      await first.goto(url);
      await assertPlaying(first, 0);
      await collectCoverage(first);
      await first.reload();
      await assertPlaying(first, 0);
      const second = await context.newPage();
      await second.goto(url);
      await assertPlaying(second, 0);
      await first.waitForFunction(() => window.players.every(p => p.paused), null, {
        polling: 100,
      });
      await second.locator('.video-thumb').last().click();
      await assertPlaying(second, 1);
      await second.locator('[title="Close player"]').click();
      await second.waitForFunction(
        () =>
          !document.querySelector('video') &&
          window.players.every(p => p.paused && !p.autoplay && !p.getAttribute('src')),
      );
      assert.deepEqual(errors, []);
      await collectCoverage(first);
      await collectCoverage(second);
    },
  );
}

test('admins can adjust retention, opt in, export totals and clear counters', async t => {
  const browser = await chromium.launch({ channel: 'chrome' });
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(6000);
  const samples = [];
  const enabled = { api: false, browser: false, player: false };
  const metrics = { enabled, hours: 24, totals: { api: 3, api_ms: 150, unsafe: 'PRIVATE' } };
  const endpoint = '/api/stats/performance/';
  await page.route('**/*', route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === '/api/channel/policies/')
      return route.fulfill({ status: 503, json: { error: 'Unavailable' } });
    if (path === '/api/user/account/')
      return route.fulfill({ json: { id: 1, is_staff: true, groups: [] } });
    if (path === endpoint + 'sample/') {
      if (request.method() === 'POST') {
        samples.push(request.postDataJSON());
        return route.fulfill({ status: 204 });
      }
      return route.fulfill({ json: enabled });
    }
    if (path !== endpoint) return respond(route);
    if (request.method() === 'PATCH') {
      const change = request.postDataJSON();
      if (change.group) enabled[change.group] = change.enabled;
      else metrics.hours = change.hours;
    }
    if (request.method() === 'DELETE') metrics.totals = { api: 0, api_ms: 0 };
    return route.fulfill({ json: metrics });
  });
  await page.goto(origin + '/settings/application/');
  const panel = page.locator('#performance');
  await panel.locator('summary').click();
  await panel.locator('select').selectOption('168');
  await panel.locator('[name=monitor-browser]').click();
  await panel.locator('[name=monitor-browser]:checked').waitFor();
  await panel.locator('[name=monitor-player]').click();
  await panel.locator('[name=monitor-player]:checked').waitFor();
  await panel.locator('[name=monitor-api]').click();
  await panel.locator('[name=monitor-api]:checked').waitFor();
  assert.equal(metrics.hours, 168);
  assert.equal(enabled.api, true);
  assert.equal(enabled.player, true);
  assert.equal(enabled.browser, true);
  async function exportReport() {
    const ready = page.waitForEvent('download');
    await panel.getByText('Export JSON').click();
    const file = await ready;
    return JSON.parse(readFileSync(await file.path(), 'utf8'));
  }
  const shared = await exportReport();
  assert.equal(shared.retentionHours, 168);
  assert.equal(shared.totals.api, 3);
  assert.doesNotMatch(JSON.stringify(shared), /PRIVATE|build|exportedAt/);
  await panel.locator('[name=anonymize-report]').uncheck();
  assert.ok((await exportReport()).exportedAt);
  page.once('dialog', d => d.dismiss());
  await panel.locator('select').selectOption('1');
  assert.equal(metrics.hours, 168);
  page.once('dialog', d => d.accept());
  await panel.getByText('Clear counters').click();
  await panel.getByText('Counters cleared.').waitFor();
  assert.equal(metrics.totals.api, 0);
  assert.equal(enabled.browser, true);
  await collectCoverage(page);
  await page.goto(origin + channelPath + '?videoId=' + videos[0].youtube_id);
  await page.waitForFunction(() => document.querySelector('video')?.readyState >= 2);
  const received = page.waitForResponse(
    r =>
      r.url().endsWith('/sample/') &&
      r.request().method() === 'POST' &&
      r.request().postDataJSON().event === 'media_error',
  );
  await page.evaluate(() => document.querySelector('video').dispatchEvent(new Event('error')));
  await received;
  assert.ok(samples.some(s => s.event === 'media_error'));
  assert.ok(samples.some(s => s.event === 'page_load'));
  assert.ok(samples.every(s => Object.keys(s).every(k => ['event', 'ms'].includes(k))));
  await collectCoverage(page);
});

test('live stats poll only while expanded and recover after counter resets', async t => {
  const browser = await chromium.launch({ channel: 'chrome' });
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(6000);
  let step = 0;
  await page.route('**/*', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/user/account/')
      return route.fulfill({ json: { id: 1, is_staff: true, groups: [] } });
    if (path !== '/api/stats/performance/live/') return respond(route);
    step++;
    if (step === 4) return route.fulfill({ status: 503, json: { error: 'Unavailable' } });
    const n = step === 3 ? 0 : step;
    return route.fulfill({
      json: {
        playing: step === 1 ? null : 2,
        seconds: step * 5,
        sent: n * 1000000,
        memory: 1073741824,
        limit: step === 1 ? null : 2147483648,
        cpu_us: n * 2000000,
      },
    });
  });
  await page.clock.install();
  await page.goto(origin + '/overview/');
  const panel = page.locator('.cv-live');
  await panel.locator('summary').click();
  await panel.getByText('Enable Player performance', { exact: false }).waitFor();
  assert.equal(step, 1);
  for (const label of [
    '40.0%',
    'Unavailable',
    'Live stats unavailable. Retrying…',
    'Measuring…',
    '1.60 Mbps',
  ]) {
    await page.clock.fastForward(5000);
    await panel.getByText(label, { exact: true }).first().waitFor();
  }
  await panel.getByText('Limit 2.0 GiB').waitFor();
  await panel.locator('summary').click();
  await panel.locator('.cv-live-readings').waitFor({ state: 'detached' });
  await page.clock.fastForward(10000);
  assert.equal(step, 6);
  await collectCoverage(page);
});

test('maintenance requires confirmation and reports only verified outcomes', async t => {
  const browser = await chromium.launch({ channel: 'chrome' });
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(7000);
  const actions = [];
  const backups = '/api/appsettings/backup/';
  const scan = '/api/appsettings/rescan-filesystem/';
  const snapshots = '/api/appsettings/snapshot/';
  const filename = 'ta_backup-20261228.zip';
  let status = 400;
  await page.route('**/*', route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === '/api/user/account/')
      return route.fulfill({ json: { id: 1, is_staff: true, groups: [] } });
    if (path === '/api/appsettings/config/')
      return route.fulfill({ json: { ...api.get(path), application: { enable_snapshot: true } } });
    if (path === '/api/channel/policies/')
      return route.fulfill({ status: 503, json: { error: 'Unavailable' } });
    if (path === backups) return route.fulfill({ json: [{ filename }] });
    if (path === scan && request.method() === 'GET')
      return route.fulfill({ json: { new: 2, missing: 50 } });
    if (path === snapshots)
      return route.fulfill({
        json: {
          snapshots: [
            { state: 'FAILED', id: 'bad' },
            { state: 'SUCCESS', id: 'saved' },
          ],
        },
      });
    if (
      [snapshots + 'saved/', backups + filename + '/', scan].includes(path) &&
      request.method() === 'POST'
    ) {
      actions.push(path);
      return route.fulfill({
        status,
        json: status === 400 ? { error: 'rejected' } : { accepted: true, task_id: 'task' },
      });
    }
    return respond(route);
  });
  const dialogs = [];
  let accept = false;
  page.on('dialog', async dialog => {
    dialogs.push(dialog.message());
    if (accept) await dialog.accept();
    else await dialog.dismiss();
  });
  await page.goto(origin + '/settings/actions/');
  const restore = page.getByRole('button', { name: 'Restore', exact: true });
  const rescan = page.getByRole('button', { name: 'Rescan filesystem' });
  await restore.click();
  assert.ok(dialogs[0].includes(filename));
  const preview = page.waitForEvent('dialog');
  await rescan.click();
  await preview;
  assert.match(dialogs[1], /2 new videos and 50 missing/);
  assert.deepEqual(actions, []);
  accept = true;
  const failure = page.waitForEvent('dialog', d => d.type() === 'alert');
  await restore.click();
  assert.match((await failure).message(), /Could not confirm/);
  status = 200;
  await restore.click();
  await page.getByText(/Restore queued/).waitFor();
  await rescan.click();
  await page.getByText(/Scan queued/).waitFor();
  assert.deepEqual(actions, [backups + filename + '/', backups + filename + '/', scan]);
  await collectCoverage(page);
  await page.goto(origin + '/settings/application/');
  await page.locator('#snapshots summary').click();
  assert.ok(await restore.first().isDisabled());
  status = 400;
  accept = false;
  await restore.last().click();
  assert.equal(actions.length, 3);
  accept = true;
  await restore.last().click();
  await page.getByText(/Restore could not be confirmed/).waitFor();
  status = 200;
  await restore.last().click();
  await page.getByText(/Snapshot restored/).waitFor();
  assert.deepEqual(actions.slice(3), [snapshots + 'saved/', snapshots + 'saved/']);
  await collectCoverage(page);
});
for (const mode of ['enhanced', 'native']) {
  test(mode + ' mini player preserves the mounted video while browsing and expanding', async t => {
    const browser = await chromium.launch({
      channel: 'chrome',
      args: ['--autoplay-policy=no-user-gesture-required'],
    });
    t.after(() => browser.close());
    const page = await browser.newPage();
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    page.setDefaultTimeout(7000);
    await page.route('**/*', respond);
    await page.addInitScript(monitor, mode);
    await page.goto(origin + channelPath + '?videoId=' + videos[0].youtube_id);
    await assertPlaying(page, 0);
    await page.evaluate(() => {
      window.initial = document.querySelector('video');
      window.initialTime = window.initial.currentTime;
    });
    await page.locator('.cv-rail a[href="/search/"]:visible').click();
    await page.locator('.cv-mini video').waitFor();
    await page.waitForFunction(() => window.initial.currentTime > window.initialTime + 0.15);
    await assertPlaying(page, 0);
    await page.setViewportSize({ width: 390, height: 844 });
    const rect = await page.locator('.cv-mini').boundingBox();
    assert.ok(rect.x >= 0 && rect.x + rect.width <= 390 && rect.y + rect.height <= 844);
    await page.getByRole('link', { name: 'Expand player · First' }).click();
    await page.locator('.cv-mini').waitFor({ state: 'detached' });
    assert.equal(
      await page.evaluate(() => window.initial === document.querySelector('video')),
      true,
    );
    await page.goBack();
    await page.getByRole('button', { name: 'Close mini player' }).click();
    await page.waitForFunction(() => window.initial.paused && !window.initial.hasAttribute('src'));
    assert.deepEqual(errors, []);
    await collectCoverage(page);
  });
}

test('mini player advances the playlist without navigating the page being browsed', async t => {
  const browser = await chromium.launch({
    channel: 'chrome',
    args: ['--autoplay-policy=no-user-gesture-required'],
  });
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(7000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.addInitScript(monitor, 'native');
  await page.route('**/*', route => {
    const path = new URL(route.request().url()).pathname;
    if (path === '/api/playlist/PLtest/')
      return route.fulfill({
        json: {
          playlist_id: 'PLtest',
          playlist_name: 'Series',
          playlist_entries: videos.map(v => ({ ...v, downloaded: true, availability: 'saved' })),
        },
      });
    if (path.endsWith('/similar/') || path.endsWith('/nav/') || path.endsWith('/comment/'))
      return route.fulfill({ json: [] });
    return respond(route);
  });
  await page.goto(origin + '/video/' + videos[0].youtube_id + '?playlist=PLtest');
  await assertPlaying(page, 0);
  await page.evaluate(() => {
    window.initial = document.querySelector('video');
  });
  await page.locator('.cv-rail a[href="/search/"]:visible').click();
  await page.locator('.cv-mini video').waitFor();
  assert.equal(await page.evaluate(() => window.initial === document.querySelector('video')), true);
  await page.evaluate(() => {
    window.initial.playbackRate = 12;
  });
  await assertPlaying(page, 1);
  assert.equal(new URL(page.url()).pathname, '/search/');
  await page.evaluate(() => {
    window.nextVideo = document.querySelector('video');
  });
  await page.getByRole('link', { name: 'Expand player · Second' }).click();
  await page.getByRole('navigation', { name: 'Playlist playback' }).getByText('2 of 2').waitFor();
  assert.equal(
    await page.evaluate(() => window.nextVideo === document.querySelector('video')),
    true,
  );
  assert.deepEqual(errors, []);
  await collectCoverage(page);
});

test('failed inline playback shows a dismissible notice without server details', async t => {
  const browser = await chromium.launch({ channel: 'chrome' });
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(7000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.addInitScript(monitor, 'native');
  const id = videos[0].youtube_id;
  await page.route('**/*', route =>
    new URL(route.request().url()).pathname === '/api/video/' + id + '/'
      ? route.fulfill({ status: 400, json: { error: 'PRIVATE' } })
      : respond(route),
  );
  await page.goto(origin + channelPath + '?videoId=' + id);
  const notice = page.locator('.cv-request-notice');
  await notice.waitFor();
  assert.doesNotMatch(await page.locator('body').innerText(), /PRIVATE/);
  await notice.getByRole('button', { name: 'Dismiss' }).click();
  await notice.waitFor({ state: 'detached' });
  assert.equal(await page.locator('video').count(), 0);
  assert.deepEqual(errors, []);
  await collectCoverage(page);
});
