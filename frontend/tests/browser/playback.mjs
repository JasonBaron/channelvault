// Run after npm run build. Only local build files and synthetic media are served.
import { assets, collectCoverage } from './coverage.mjs';
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, readdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { test } from 'node:test';
import { processingTests } from './processing.mjs';
import { dashboardTests } from './downloadDashboards.mjs';
import { settingsTests } from './releaseSettings.mjs';
import { libraryTests } from './releaseLibrary.mjs';
import { libraryActionTests } from './libraryActions.mjs';
import { adminRecoveryTests } from './adminRecovery.mjs';
import { playlistTests } from './releasePlaylists.mjs';
import { videoTests } from './releasePlayback.mjs';
import { continuityTests } from './continuity.mjs';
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

// Chromium needs range responses for the synthetic file to be seekable.
function serveClip(route) {
  const range = /^bytes=(\d+)-(\d*)$/.exec(route.request().headers().range ?? '');
  const headers = { 'Accept-Ranges': 'bytes' };
  if (!range) return route.fulfill({ headers, body: clip, contentType: 'video/mp4' });
  const start = Number(range[1]);
  const end = Math.min(Number(range[2] || clip.length - 1), clip.length - 1);
  if (start > end)
    return route.fulfill({ status: 416, headers: { 'Content-Range': 'bytes */' + clip.length } });
  return route.fulfill({
    status: 206,
    headers: { ...headers, 'Content-Range': 'bytes ' + start + '-' + end + '/' + clip.length },
    body: clip.subarray(start, end + 1),
    contentType: 'video/mp4',
  });
}

function respond(route) {
  const url = new URL(route.request().url());
  if (url.origin !== origin) return route.abort();
  const path = url.pathname;
  if (path.startsWith('/api/')) return route.fulfill({ json: api.get(path) ?? {} });
  if (videos.some(v => v.media_url === path)) return serveClip(route);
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

function playlistResponse(route, path) {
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
}

test('leaving saves playback and ending bookmarks the next item before autoplay', async t => {
  const [first, second] = videos;
  const path = '/video/' + first.youtube_id;
  const completion = Promise.withResolvers();
  const { page } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api' + path + '/progress/' && route.request().method() === 'POST') {
      if (route.request().postDataJSON().ended)
        return completion.promise.then(() => route.fulfill({ json: { watched: true } }));
      return route.fulfill({ json: { watched: false } });
    }
    if (url.pathname === '/api/playlist/PLtest/resume/') return route.fulfill({ status: 204 });
    return playlistResponse(route, url.pathname);
  });
  await page.addInitScript(monitor, 'native');
  await page.goto(origin + path + '?playlist=PLtest');
  const media = page.locator('video');
  await media.evaluate(v => v.play());
  await assertPlaying(page, 0);
  const saved = page.waitForRequest(r => r.url().endsWith('/progress/') && r.method() === 'POST');
  await media.evaluate(v => {
    v.currentTime = 7;
    window.dispatchEvent(new PageTransitionEvent('pagehide'));
  });
  const progress = (await saved).postDataJSON();
  assert.equal(progress.playlist_id, 'PLtest');
  assert.ok(progress.position >= 7 && progress.position < 8 && !progress.ended);
  const bookmark = page.waitForRequest(
    r =>
      r.url().endsWith('/PLtest/resume/') &&
      r.method() === 'POST' &&
      r.postDataJSON().video === second.youtube_id,
  );
  try {
    await media.evaluate(v => {
      v.currentTime = v.duration - 0.4;
    });
    const next = (await bookmark).postDataJSON();
    assert.equal(next.seconds, 0);
    assert.equal(next.position, 1);
    assert.ok(await media.evaluate(v => v.ended));
  } finally {
    completion.resolve();
  }
  await assertPlaying(page, 1);
  await collectCoverage(page);
});

test('watched replay reopens at the saved position unless the playlist link specifies a time', async t => {
  const video = videos[1];
  const path = '/video/' + video.youtube_id;
  const player = { ...video.player, watched: true };
  const { page } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api' + path + '/') return route.fulfill({ json: { ...video, player } });
    if (url.pathname === '/api' + path + '/progress/' && route.request().method() === 'POST') {
      const body = route.request().postDataJSON();
      player.position = body.position;
      return route.fulfill({ json: player });
    }
    return playlistResponse(route, url.pathname);
  });
  await page.addInitScript(monitor, 'native');
  const open = async suffix => {
    await page.goto(origin + path + '?playlist=PLtest' + suffix);
    await page.locator('video').evaluate(v => v.play());
    await assertPlaying(page, 1);
    return page.locator('video').evaluate(v => v.currentTime);
  };
  await open('');
  const saved = page.waitForResponse(
    r => r.url().endsWith('/progress/') && r.request().postDataJSON()?.position >= 12,
  );
  await page.locator('video').evaluate(v => {
    v.currentTime = 12;
  });
  const body = (await saved).request().postDataJSON();
  assert.equal(body.playlist_id, 'PLtest');
  assert.ok(!body.ended);
  const resumed = await open('');
  assert.ok(resumed >= 11.9 && resumed < 16, 'reopened at ' + resumed);
  const explicit = await open('&t=3');
  assert.ok(explicit >= 2.9 && explicit < 7, 'explicit start at ' + explicit);
  await collectCoverage(page);
});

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
    return playlistResponse(route, path) ?? respond(route);
  });
  await page.goto(origin + '/video/' + videos[0].youtube_id + '?playlist=PLtest');
  await assertPlaying(page, 0);
  const controls = page.getByRole('navigation', { name: 'Playlist playback' });
  await controls.getByRole('button', { name: 'Next' }).click();
  await assertPlaying(page, 1);
  await controls.getByRole('button', { name: 'Previous' }).click();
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

processingTests({ libraryPage, origin });

dashboardTests({ libraryPage, origin, videos, channel });

async function libraryPage(t, intercept) {
  const browser = await chromium.launch({ channel: 'chrome' });
  t.after(() => browser.close());
  const page = await browser.newPage();
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  const settings = {
    ...api.get('/api/user/me/'),
    view_style_downloads: 'grid',
    view_style_channel: 'list',
    show_ignored_only: false,
    file_size_unit: 'binary',
    show_help_text: true,
    hide_watched: null,
    vid_type_filter: null,
  };
  await page.route('**/*', route => {
    const req = route.request();
    const url = new URL(req.url());
    const custom = intercept?.(route, url);
    if (custom) return custom;
    if (url.pathname === '/api/user/me/') {
      if (req.method() === 'POST') Object.assign(settings, req.postDataJSON());
      return route.fulfill({ json: settings });
    }
    return respond(route);
  });
  t.after(() => assert.deepEqual(errors, []));
  async function update(action, body) {
    const saved = page.waitForResponse(
      r => r.url() === origin + '/api/user/me/' && r.request().method() === 'POST',
    );
    await action();
    const response = await saved;
    assert.deepEqual(response.request().postDataJSON(), body);
    await response.finished();
  }
  return { page, settings, update };
}

test('user settings round trip and failed save preserve the previous value', async t => {
  let fail = false;
  const { page, settings, update } = await libraryPage(t, (route, url) => {
    if (fail && url.pathname === '/api/user/me/' && route.request().method() === 'POST')
      return route.fulfill({ status: 400, json: { error: 'PRIVATE' } });
  });
  await page.goto(origin + '/settings/user/');
  const size = page.getByLabel('Archive view page size');
  // Base copies the loader result into the store after the first render.
  // Wait for the account value instead of reading the initial page size of 12.
  const waitForPageSize = expected =>
    page.waitForFunction(
      value => document.querySelector('#id_page_size')?.value === value,
      expected,
    );
  await waitForPageSize('20');
  await size.fill('36');
  await page.getByRole('button', { name: 'Cancel', exact: true }).click();
  assert.equal(await size.inputValue(), '20');
  await size.fill('48');
  const save = page.getByRole('button', { name: 'Update', exact: true });
  await update(() => save.click(), { page_size: 48 });
  await save.waitFor({ state: 'detached' });
  await update(() => page.getByLabel('Theme', { exact: true }).selectOption('dark.css'), {
    stylesheet: 'dark.css',
  });
  await page.waitForFunction(() => localStorage.getItem('stylesheet') === 'dark.css');
  await update(() => page.getByLabel('Show help text').click(), { show_help_text: false });
  const units = page.getByLabel('File size units');
  await update(() => units.selectOption('metric'), { file_size_unit: 'metric' });
  await collectCoverage(page);
  await page.reload();
  assert.equal(settings.page_size, 48);
  await waitForPageSize('48');
  assert.equal(await size.inputValue(), '48');
  assert.equal(await page.getByLabel('Show help text').isChecked(), false);
  assert.equal(await units.inputValue(), 'metric');
  fail = true;
  await update(() => units.selectOption('binary'), { file_size_unit: 'binary' });
  const alert = page.getByRole('alert').filter({ hasText: 'Could not confirm' });
  await alert.waitFor();
  assert.doesNotMatch(await alert.innerText(), /PRIVATE/);
  assert.equal(settings.file_size_unit, 'metric');
  assert.equal(await units.inputValue(), 'metric');
  await collectCoverage(page);
});

test('channel picker retries, pages, cancels drafts and applies library filters', async t => {
  let calls = 0;
  const id = channel.channel_id;
  const other = 'UC' + '2'.repeat(22);
  const { page, update } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api/video/filters/channels/') {
      if (++calls === 1) return route.fulfill({ status: 503, json: {} });
      return route.fulfill({
        json:
          url.searchParams.get('after') === 'second'
            ? { channels: [{ id: other, name: 'Other owner' }], after: null }
            : { channels: [{ id, name: 'First owner' }], after: 'second' },
      });
    }
  });
  await page.goto(origin + '/library/');
  const trigger = page.getByRole('button', { name: /Filter by channel/ });
  const search = page.getByRole('searchbox', { name: 'Search channels' });
  await trigger.click();
  await page.getByRole('button', { name: /Could not load channels/ }).click();
  await search.fill('OTHER');
  await page.getByLabel('Other owner').check();
  await search.press('Escape');
  assert.equal(await trigger.getAttribute('aria-expanded'), 'false');
  assert.ok(await trigger.evaluate(e => e === document.activeElement));
  await trigger.click();
  assert.equal(await page.getByLabel('Other owner').isChecked(), false);
  await page.getByLabel('First owner').check();
  await page.getByLabel('Other owner').check();
  await page.getByRole('button', { name: /Apply · 2 selected/ }).click();
  await page.waitForURL(url => url.searchParams.getAll('channel').length === 2);
  assert.deepEqual(new URL(page.url()).searchParams.getAll('channel'), [id, other]);
  await trigger.click();
  await page.getByLabel('Other owner').uncheck();
  await page.getByRole('button', { name: /Apply · 1 selected/ }).click();
  await page.waitForURL(url => url.searchParams.getAll('channel').length === 1);
  await trigger.click();
  await page.getByRole('group', { name: 'Library channels' }).getByText('All channels').click();
  await page.waitForURL(url => !url.searchParams.has('channel'));
  await page.getByAltText('icon filter').click();
  for (const [field, property, value] of [
    ['Watched status', 'hide_watched', 'true'],
    ['Video type', 'vid_type_filter', 'shorts'],
  ]) {
    const input = page.getByLabel(field);
    await update(() => input.selectOption(value), { [property]: value === 'true' ? true : value });
    await update(() => input.selectOption(''), { [property]: null });
  }
  await page.getByAltText('sort-icon').click();
  await update(() => page.locator('#sort').selectOption('downloaded'), { sort_by: 'downloaded' });
  await update(() => page.locator('#sort-order').selectOption('asc'), { sort_order: 'asc' });
  await collectCoverage(page);
});

test('timestamp buttons seek with the keyboard and keep markup inert', async t => {
  const video = videos[0];
  const { page } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api/video/' + video.youtube_id + '/')
      return route.fulfill({
        json: {
          ...video,
          description: '0:09 Intro\n0:00:17 More 9:59 https://example.com/test <b>Text</b>',
        },
      });
    if (/\/(similar|nav|comment)\/$/.test(url.pathname)) return route.fulfill({ json: [] });
  });
  await page.goto(origin + '/video/' + video.youtube_id);
  await page.waitForFunction(() => document.querySelector('video')?.readyState >= 1);
  for (const [text, seconds] of [
    ['0:09', 9],
    ['0:00:17', 17],
  ]) {
    await page.getByRole('button', { name: text, exact: true }).press('Enter');
    await page.waitForFunction(
      s => Math.abs(document.querySelector('video').currentTime - s) < 1,
      seconds,
    );
  }
  await page.getByRole('button', { name: '9:59' }).click();
  assert.ok(await page.locator('video').evaluate(el => el.currentTime < 25));
  const link = page.getByRole('link', { name: 'https://example.com/test' });
  assert.equal(await link.getAttribute('rel'), 'noopener noreferrer');
  assert.match(await page.locator('body').innerText(), /<b>Text<\/b>/);
  await collectCoverage(page);
});

test('download form switches expose their states and search leaves focus alone', async t => {
  const { page, update } = await libraryPage(t);
  await page.goto(origin + '/downloads/');
  await update(() => page.getByAltText('grid plus row').click(), { grid_items: 4 });
  await update(() => page.getByAltText('grid minus row').click(), { grid_items: 3 });
  await update(() => page.getByRole('button', { name: 'Ignored', exact: true }).click(), {
    show_ignored_only: true,
  });
  await page.locator('.cv-add').click();
  for (const name of ['Fast add', 'Re-download', 'Auto download']) {
    const box = page.getByRole('checkbox', { name, exact: true });
    const checked = await box.isChecked();
    await box.click();
    assert.equal(await box.isChecked(), !checked);
    assert.equal(await box.evaluate(e => e.labels[0].textContent), checked ? 'Off' : 'On');
  }
  await collectCoverage(page);
  await page.goto(origin + '/search/');
  assert.equal(
    await page.getByLabel('Search library').evaluate(e => document.activeElement === e),
    false,
  );
  await collectCoverage(page);
});

test('channel layouts and column count persist across reloads', async t => {
  const { page, update } = await libraryPage(t);
  await page.goto(origin + channelPath);
  const view = async value =>
    update(() => page.getByAltText(value + ' view', { exact: true }).click(), {
      view_style_home: value,
    });
  await view('grid');
  await page.locator('.video-list.grid.grid-3').waitFor();
  await collectCoverage(page);
  await page.reload();
  await page.locator('.video-list.grid.grid-3').waitFor();
  await view('table');
  await page.locator('.video-list.table').waitFor();
  await view('list');
  await page.locator('.video-list.list').waitFor();
  await collectCoverage(page);
});

test('metadata controls save both subtitle modes and comment order', async t => {
  const downloads = {
    subtitle: 'en',
    subtitle_source: 'user',
    comment_max: 5,
    comment_sort: 'top',
  };
  const changes = [];
  const { page } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api/channel/policies/') return route.fulfill({ status: 503, json: {} });
    if (url.pathname === '/api/user/account/')
      return route.fulfill({ json: { id: 1, is_staff: true, groups: [] } });
    if (url.pathname === '/api/appsettings/config/') {
      if (route.request().method() === 'POST') {
        const change = route.request().postDataJSON().downloads;
        changes.push(change);
        Object.assign(downloads, change);
      }
      return route.fulfill({ json: { ...api.get(url.pathname), downloads } });
    }
  });
  await page.goto(origin + '/settings/application/');
  await page.locator('#subtitles summary').click();
  const toggle = page.getByRole('checkbox', { name: 'Enable auto generated subtitles' });
  for (const value of [true, false]) {
    await toggle.click();
    await page.waitForFunction(
      v => document.querySelector('[name="subtitle_source"]')?.checked === v,
      value,
    );
  }
  await page.locator('#comments summary').click();
  await page.locator('select[name="downloads.comment_sort"]').selectOption('new');
  await page.waitForFunction(
    () => document.querySelector('[name="downloads.comment_sort"]').value === 'new',
  );
  assert.deepEqual(changes, [
    { subtitle_source: 'auto' },
    { subtitle_source: 'user' },
    { comment_sort: 'new' },
  ]);
  await collectCoverage(page);
});

test('playlist fallback starts at a timestamp and respects autoplay through the last item', async t => {
  const { page } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api/playlist/unavailable/')
      return route.fulfill({ status: 404, json: { error: 'missing' } });
    if (url.pathname.endsWith('/nav/')) {
      const first = url.pathname.includes(videos[0].youtube_id);
      return route.fulfill({
        json: [
          {
            playlist_meta: {
              playlist_id: 'PLtest',
              playlist_name: 'Series',
              current_idx: first ? 0 : 1,
            },
            playlist_next: first
              ? { youtube_id: videos[1].youtube_id, title: 'Second', idx: 1, vid_thumb: '/art' }
              : null,
          },
        ],
      });
    }
    if (/\/(similar|comment)\/$/.test(url.pathname)) return route.fulfill({ json: [] });
  });
  await page.addInitScript(monitor, 'native');
  await page.goto(origin + '/video/' + videos[0].youtube_id + '?playlist=unavailable&t=4');
  await page.getByText(/Playlist unavailable/).waitFor();
  // Wait for the source and initial seek before clicking below the player.
  await page.waitForFunction(() => {
    const video = document.querySelector('video');
    return video?.readyState >= 2 && !video.seeking && video.currentTime >= 3.9;
  });
  const autoplay = page.getByRole('checkbox', { name: /Autoplay/ });
  await autoplay.check();
  await autoplay.uncheck();
  await autoplay.check();
  async function finish() {
    await page.locator('video').evaluate(el => {
      el.currentTime = el.duration - 0.4;
      return el.play();
    });
  }
  await finish();
  await page.waitForURL(url => url.pathname.includes(videos[1].youtube_id));
  await assertPlaying(page, 1);
  await finish();
  await page.waitForFunction(() => document.querySelector('video')?.ended);
  assert.ok(page.url().includes(videos[1].youtube_id));
  await collectCoverage(page);
});

test('the archive name fits desktop and mobile with the original home and source links', async t => {
  const { page } = await libraryPage(t);
  await page.goto(origin + '/about/');
  await page.getByRole('heading', { name: 'About ChannelVault by JeTreL Labs' }).waitFor();
  assert.equal(
    await page.getByRole('link', { name: 'ChannelVault on GitHub' }).getAttribute('href'),
    'https://github.com/JasonBaron/channelvault',
  );
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 820 });
    const home = page.locator('.cv-brand:visible').first();
    await home.waitFor();
    assert.equal(await home.getAttribute('href'), '/');
    assert.equal(await home.locator('small').innerText(), 'by JeTreL Labs');
    assert.ok(await home.evaluate(el => el.scrollWidth <= el.clientWidth + 1));
  }
  await collectCoverage(page);
});

test('login help permits a manual copy if the clipboard is unavailable', async t => {
  const { page } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api/ping/') return route.abort();
  });
  await page.clock.install();
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: { writeText: () => Promise.reject(new Error('denied')) },
    });
  });
  await page.goto(origin + '/login/');
  await page.locator('#id_username').waitFor();
  await page.getByRole('heading', { name: 'ChannelVault by JeTreL Labs', exact: true }).waitFor();
  await page.clock.runFor(12000);
  await page.getByRole('button', { name: /TA_HOST/ }).click();
  await page.getByText(/Could not copy/).waitFor();
  await collectCoverage(page);
});

test('an expired session redirects once even when logout is denied', async t => {
  let attempts = 0;
  const { page } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api/video/filters/channels/')
      return route.fulfill({ status: 401, json: {} });
    if (url.pathname === '/api/user/logout/') {
      attempts++;
      return route.fulfill({ status: 403, json: {} });
    }
    // Keep the document in place to observe the rejected logout.
    if (url.pathname === '/login/') return route.fulfill({ status: 204 });
  });
  await page.goto(origin + '/library/');
  const redirected = page.waitForRequest(origin + '/login/');
  const warning = page.waitForEvent('console', {
    predicate: message => message.text().includes('Could not confirm logout.'),
  });
  await page.getByRole('button', { name: /Filter by channel/ }).click();
  await Promise.all([redirected, warning]);
  assert.equal(attempts, 1);
  await collectCoverage(page);
});

function audioClip() {
  return execFileSync(
    ffmpeg,
    [
      '-loglevel',
      'error',
      '-i',
      'pipe:0',
      '-vn',
      '-c:a',
      'copy',
      '-movflags',
      'frag_keyframe+empty_moov',
      '-f',
      'mp4',
      'pipe:1',
    ],
    { input: clip, env: { PATH: '/usr/bin:/bin' } },
  );
}

test('playlist audio retries, resumes at the paused position and falls back to video', async t => {
  const audio = audioClip();
  let exports = 0;
  const { page } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api/user/account/')
      return route.fulfill({ json: { id: 1, is_staff: true, groups: [] } });
    if (url.pathname.endsWith('/audio/')) {
      assert.equal(route.request().method(), 'POST');
      if (++exports === 2) return route.fulfill({ body: audio, contentType: 'audio/mp4' });
      return route.fulfill({ status: 503, json: { error: 'Track unavailable' } });
    }
    return playlistResponse(route, url.pathname);
  });
  await page.addInitScript(monitor, 'native');
  await page.goto(origin + '/video/' + videos[0].youtube_id + '?playlist=PLtest');
  const click = name => page.getByRole('button', { name, exact: true }).click();
  const video = page.locator('video');
  await video.evaluate(el => {
    el.pause();
    el.currentTime = 8;
  });
  const atPosition = async () => {
    await page.waitForFunction(() => {
      const player = document.querySelector('video');
      return player?.readyState >= 2 && Math.abs(player.currentTime - 8) < 0.5;
    });
    assert.ok(await video.evaluate(el => el.paused));
    assert.equal(await page.evaluate(() => window.players.filter(p => !p.paused).length), 0);
  };
  await atPosition();
  await click('Listen');
  await page.getByText('Track unavailable').waitFor();
  await click('Retry audio');
  await atPosition();
  assert.ok(await video.evaluate(el => el.currentSrc.startsWith('blob:')));
  await click('Back to video');
  await atPosition();
  await click('Listen');
  await page.getByText('Track unavailable').waitFor();
  await click('Switch to video');
  await atPosition();
  assert.ok(await video.evaluate(el => el.currentSrc.includes('fixture-0.mp4')));
  assert.equal(exports, 3);
  await collectCoverage(page);
});

async function policyPage(t) {
  const base = {
    days: 0,
    published_from: '',
    limit: 0,
    saved_limit: 0,
    videos: true,
    shorts: true,
    streams: true,
    members: false,
    skip_watched: false,
    include: '',
    exclude: '',
    playlists: '',
    minimum: 0,
    maximum: 0,
    format: '',
    retention: null,
    schedule: { mode: 'global', start: '23:00', end: '07:00' },
  };
  const gaming = { name: 'Gaming', rules: { ...base, limit: 5 } };
  const book = {
    revision: 7,
    inventory: { saved: 10, queued: 2 },
    profiles: { gaming },
    originals: {},
    zone: 'UTC',
    window: { start: '21:00', end: '07:00' },
    links: {},
    retention: { mode: 'forever', value: 0, protect: true },
    base,
  };
  const rows = [
    ...videos.map(v => ({ id: v.youtube_id, title: v.title, reason: 'New', date: 1700000000 })),
    { id: 'abcdefghijk', title: 'Old video', reason: 'Saved', size: 2048 },
  ];
  const actions = [];
  const state = { book, actions, accept: true, cleanup: [], comments: [] };
  const { page } = await libraryPage(t, (route, url) => {
    const request = route.request();
    const send = json => route.fulfill({ json });
    if (url.pathname === '/api/user/account/') return send({ id: 1, is_staff: true, groups: [] });
    if (url.pathname === '/api' + channelPath + '/' && request.method() === 'GET')
      return send({ ...channel, channel_last_refresh: 1700000000 });
    if (url.pathname === '/api' + channelPath + '/' && request.method() === 'POST') {
      state.overwrites = request.postDataJSON().channel_overwrites;
      return send({});
    }
    if (url.pathname === '/api' + channelPath + '/cleanup/') {
      const payload = request.postDataJSON();
      state.cleanup.push(payload);
      if (payload.action === 'delete') return send({ deleted: payload.ids });
      return send({
        limit: 1,
        token: 'review-id',
        rows: videos.map(v => ({
          id: v.youtube_id,
          title: v.title,
          bytes: 4096,
          downloaded: 1700000000,
          watched: true,
          type: 'videos',
          tracks: 'video',
        })),
      });
    }
    if (url.pathname === '/api' + channelPath + '/comments/') {
      state.comments.push(request.postDataJSON());
      return send({
        channel: channel.channel_name,
        records: 2,
        comments: 10,
        videos: 2,
        token: 'comment-id',
      });
    }
    if (url.pathname === '/api/refresh/') {
      state.reindex = { query: url.search, body: request.postDataJSON() };
      return send(state.error ? {} : { task_id: 'reindex-job' });
    }
    if (url.pathname !== '/api/channel/policies/') return;
    if (url.searchParams.has('suggestion'))
      return send({
        channel: channel.channel_id,
        profile: 'gaming',
        profile_name: 'Gaming',
        matches: [{ group: 'Gaming', reason: 'tags' }],
      });
    if (url.searchParams.has('channels'))
      return send({
        channels: [
          channel,
          { ...channel, channel_name: 'Music', channel_id: 'UC' + '2'.repeat(22) },
        ],
      });
    if (url.searchParams.has('exclusions')) {
      const more = !url.searchParams.has('before');
      const id = more ? 2 : 1;
      return send({
        rows: [
          {
            id,
            video_id: videos[id - 1].youtube_id,
            title: videos[id - 1].title,
            created_at: '2026-01-01',
          },
        ],
        more,
      });
    }
    if (request.method() === 'GET') return send(book);
    const data = request.postDataJSON();
    actions.push(data);
    if (state.error) return route.fulfill({ status: 409, json: { error: state.error } });
    switch (data.action) {
      case 'newest':
      case 'preview':
      case 'retention':
        return send({ rows, token: 'preview-id' });
      case 'queue_newest':
      case 'scan':
        return send({ task_id: 'test-job' });
      case 'restore':
        return send({ ok: true });
      case 'profile': {
        const id = data.id || 'custom';
        book.profiles[id] = { name: data.name, rules: data.rules };
        book.originals[id] ??= book.profiles[id];
        break;
      }
      case 'remove':
        delete book.profiles[data.id];
        delete book.originals[data.id];
        break;
      case 'reset':
        book.profiles[data.id] = book.originals[data.id] ?? gaming;
        break;
      case 'archive':
        book.links[data.channel] = { ...book.links[data.channel], archive: data.archive };
        break;
      case 'default':
        book.retention = data.retention;
        break;
      case 'assign':
        book.links[data.channel] = {
          ...book.links[data.channel],
          profile: data.profile,
          overrides: data.overrides,
        };
        break;
    }
    if (!state.stale) book.revision++;
    return send({ ...book, saved: data.action === 'profile' ? data.id || 'custom' : null });
  });
  page.on('dialog', dialog => (state.accept ? dialog.accept() : dialog.dismiss()));
  const panel = page.locator('.cvp');
  const button = name => panel.getByRole('button', { name, exact: typeof name === 'string' });
  return { page, panel, button, state, actions };
}

test('policy profiles retain edited filters, format and schedule through duplication and reset', async t => {
  const { page, panel, button, state, actions } = await policyPage(t);
  await page.goto(origin + '/settings/application/');
  const name = panel.getByLabel('Profile name');
  await button('New').click();
  assert.equal(await button('Create profile').isDisabled(), true);
  await name.fill('Draft');
  state.accept = false;
  await button('Duplicate').click();
  assert.equal(await name.inputValue(), 'Draft');
  state.accept = true;
  await button('Cancel').click();
  await button('Duplicate').click();
  await name.fill('Walkthroughs');
  assert.equal(await panel.getByLabel('Newest uploads').inputValue(), '5');
  await panel.getByLabel('Shorts', { exact: true }).uncheck();
  await panel.getByLabel('Saved-video limit').fill('40');
  await panel.getByLabel('Published on or after').fill('2024-02-01');
  await button('Filters').click();
  await panel.getByLabel(/Skip locally/).check();
  await panel.getByLabel(/Only these indexed/).fill('Fallout');
  await panel.getByLabel(/Include any/).fill('Quest');
  await panel.getByLabel(/Exclude any/).fill('Trailer');
  await panel.getByLabel('Minimum minutes').fill('5');
  await panel.getByLabel('Maximum minutes').fill('90');
  await button('Quality and audio').click();
  await panel.getByRole('combobox', { name: 'Quality and audio' }).selectOption('custom');
  await panel.getByLabel('Custom yt-dlp format').fill('bv+ba');
  await button('Retention').click();
  await panel.getByRole('combobox', { name: 'Keep' }).last().selectOption('count');
  await panel.getByRole('spinbutton', { name: 'Newest saved videos' }).fill('25');
  await panel.getByLabel('Protect unwatched videos').uncheck();
  await button('Schedule').click();
  await panel.getByLabel('When to download').selectOption('manual');
  await panel.getByText(/Skip subscription scans/).waitFor();
  await panel.getByLabel('When to download').selectOption('window');
  await panel.getByLabel('Start', { exact: true }).fill('22:00');
  await button('Create profile').click();
  await button('Delete unused profile').waitFor();
  assert.deepEqual(actions, [
    {
      action: 'profile',
      revision: 7,
      id: null,
      name: 'Walkthroughs',
      rules: {
        ...state.book.base,
        limit: 5,
        saved_limit: 40,
        published_from: '2024-02-01',
        shorts: false,
        skip_watched: true,
        playlists: 'Fallout',
        include: 'Quest',
        exclude: 'Trailer',
        minimum: 5,
        maximum: 90,
        format: 'bv+ba',
        retention: { mode: 'count', value: 25, protect: false },
        schedule: { mode: 'window', start: '22:00', end: '07:00' },
      },
    },
  ]);
  await name.fill('Renamed');
  await button('Save profile').click();
  await panel.getByRole('option', { name: 'Renamed' }).waitFor({ state: 'attached' });
  await button('Reset to original').click();
  await panel.getByRole('option', { name: 'Walkthroughs' }).waitFor({ state: 'attached' });
  await button('Delete unused profile').click();
  await button('Delete unused profile').waitFor({ state: 'detached' });
  assert.equal(await name.inputValue(), 'Gaming');
  assert.deepEqual(
    actions.map(a => a.revision),
    [7, 8, 9, 10],
  );
  await collectCoverage(page);
});

test('policy saves reject stale responses and retain the draft for retry', async t => {
  const { page, panel, button, state, actions } = await policyPage(t);
  await page.goto(origin + '/settings/application/');
  await panel.getByRole('combobox', { name: 'Keep' }).selectOption('days');
  await button('Reset to keep all').click();
  await panel.getByRole('combobox', { name: 'Keep' }).selectOption('watched');
  state.stale = true;
  await button('Save default').click();
  await panel.getByText(/Save was not verified/).waitFor();
  state.stale = false;
  await button('Save default').click();
  await panel.getByText('Saved.', { exact: true }).waitFor();
  assert.deepEqual(actions[1], {
    action: 'default',
    revision: 7,
    retention: { mode: 'watched', value: 30, protect: true },
  });
  assert.deepEqual(actions[0], actions[1]);
  await collectCoverage(page);
});

test('policy bulk selection only changes chosen channels and exclusions page independently', async t => {
  const { page, panel, button, state, actions } = await policyPage(t);
  await page.goto(origin + '/settings/application/');
  await panel.getByText('Archive protection for multiple channels').click();
  await panel.getByLabel('Filter channels').first().fill('test');
  await panel.getByRole('checkbox', { name: /Test channel/ }).check();
  state.accept = false;
  await button('Protect selected (1)').click();
  assert.equal(actions.length, 0);
  state.accept = true;
  await button('Protect selected (1)').click();
  await button('Protect selected (0)').waitFor();
  assert.deepEqual(actions[0], {
    action: 'bulk_archive',
    archive: true,
    revision: 7,
    channels: [channel.channel_id],
  });
  await panel.getByText('Assign to multiple channels').click();
  await panel.getByRole('checkbox', { name: /Music/ }).check();
  await button('Apply Gaming to 1 channels').click();
  await button('Apply Gaming to 0 channels').waitFor();
  assert.deepEqual(actions[1], {
    action: 'apply',
    profile: 'gaming',
    revision: 8,
    channels: ['UC' + '2'.repeat(22)],
  });
  await panel.getByText(/Do not download again/).click();
  await button('More deletions').click();
  await panel.locator('.cvp-result').filter({ hasText: 'First' }).getByRole('button').click();
  await panel.getByText(/Downloads allowed again/).waitFor();
  assert.deepEqual(actions[2], { action: 'restore', id: 1, video_id: videos[0].youtube_id });
  assert.equal(await panel.locator('.cvp-result').count(), 1);
  await collectCoverage(page);
});

test('channel policy previews use draft overrides and verify options after saving', async t => {
  const { page, panel, button, state, actions } = await policyPage(t);
  await page.goto(origin + channelPath + '/about/');
  const save = button('Save channel settings');
  await button('Try Gaming in draft').click();
  assert.equal(await panel.getByLabel(/Reusable profile/).inputValue(), 'gaming');
  await panel.getByLabel('Saved-video limit').fill('12');
  await panel.getByText(/Pending videos reserve all/).waitFor();
  await button('Reset profile overrides').click();
  assert.equal(await panel.getByLabel('Saved-video limit').inputValue(), '0');
  await button('Detach profile').click();
  assert.equal(await save.isDisabled(), true);
  await panel.getByLabel(/Follow only future/).check();
  await button('Shorts only').click();
  await button('Audio only').click();
  await button('Scan depth').click();
  await panel.getByLabel('Videos', { exact: true }).fill('-1');
  assert.equal(await save.isDisabled(), true);
  assert.equal(await button('Preview uploads').isDisabled(), true);
  await panel.getByLabel('Videos', { exact: true }).fill('0');
  await panel.getByLabel(/Index channel playlists/).check();
  await button('Quality and audio').click();
  await panel.getByLabel('SponsorBlock').selectOption('true');
  await button('Comments').click();
  await panel.getByLabel('Comment indexing').selectOption('custom');
  await panel.getByLabel('Comments per video').fill('100001');
  assert.equal(await save.isDisabled(), true);
  await panel.getByLabel('Comments per video').fill('50');
  await button('Preview uploads').click();
  await button('Saved · 1').click();
  assert.deepEqual(await panel.locator('.cvp-result span').allTextContents(), ['Old video']);
  const overrides = { videos: false, streams: false, format: 'ba[ext=m4a][acodec^=mp4a]' };
  assert.deepEqual(actions[0], {
    action: 'preview',
    channel: channel.channel_id,
    rules: { ...state.book.base, ...overrides },
    depths: { subscriptions_channel_size: 0 },
    future_only: true,
  });
  await button('Review saved videos').click();
  await button('New · 2').click();
  assert.equal(actions[1].action, 'retention');
  assert.equal('depths' in actions[1], false);
  await save.click();
  await panel.getByText(/Channel options could not be verified/).waitFor();
  assert.deepEqual(actions[2], {
    action: 'assign',
    channel: channel.channel_id,
    profile: '',
    overrides,
    comment_limit: 50,
    future_only: true,
    revision: 7,
  });
  assert.deepEqual(state.overwrites, {
    subscriptions_channel_size: 0,
    index_playlists: true,
    integrate_sponsorblock: true,
  });
  await button('Cancel').click();
  assert.equal(await save.isDisabled(), true);
  await collectCoverage(page);
});

test('channel policy protects archived media and queues only reviewed titles', async t => {
  const { page, panel, button, actions, state } = await policyPage(t);
  await page.goto(origin + channelPath + '/about/');
  const protection = panel.getByRole('switch', { name: /Always archive/ });
  await protection.click();
  await panel.getByText('Archive protection enabled.').waitFor();
  state.accept = false;
  await protection.click();
  assert.equal(await protection.isChecked(), true);
  state.accept = true;
  await protection.click();
  await panel.getByText('Archive protection removed.').waitFor();
  assert.deepEqual(
    actions.map(a => a.archive),
    [true, false],
  );
  await panel.getByText('Download newest videos once').click();
  const count = panel.getByLabel(/Newest uploads \(1 to 500/);
  await count.fill('501');
  assert.equal(await button('Preview newest').isDisabled(), true);
  await count.fill('3');
  await button('Preview newest').click();
  await panel.getByText('Skipped titles (1)').click();
  await panel.getByText('Old video', { exact: true }).waitFor();
  await panel.getByRole('checkbox', { name: /First/ }).uncheck();
  await panel.getByRole('checkbox', { name: /Second/ }).uncheck();
  assert.equal(await button('Queue selected (0)').isDisabled(), true);
  await panel.getByRole('checkbox', { name: /Second/ }).check();
  state.error = 'Expired preview';
  await button('Queue selected (1)').click();
  await panel.getByRole('alert').waitFor();
  state.error = '';
  await button('Queue selected (1)').click();
  await panel.getByText(/Queue request submitted/).waitFor();
  assert.deepEqual(actions[2], { action: 'newest', count: 3, channel: channel.channel_id });
  assert.deepEqual(actions[3], {
    action: 'queue_newest',
    token: 'preview-id',
    ids: [videos[1].youtube_id],
  });
  assert.deepEqual(actions[4], actions[3]);
  await button('Scan and queue missing videos').click();
  await panel.getByText(/Scan requested/).waitFor();
  assert.deepEqual(actions[5], { action: 'scan', channel: channel.channel_id });
  await collectCoverage(page);
});

test('channel policy reindex distinguishes metadata from saved videos and requires a job', async t => {
  const { page, state } = await policyPage(t);
  await page.goto(origin + channelPath + '/about/');
  state.error = 'No job';
  await page.getByRole('button', { name: 'Reindex channel' }).click();
  await page.getByText(/Could not confirm the request/).waitFor();
  const body = { channel: [channel.channel_id] };
  assert.deepEqual(state.reindex, { query: '', body });
  state.error = '';
  await page.getByRole('button', { name: 'Reindex saved videos' }).click();
  await page.getByText(/Reindex requested/).waitFor();
  assert.deepEqual(state.reindex, { query: '?extract_videos=true', body });
  assert.match(
    await page.getByRole('link', { name: 'View job log' }).getAttribute('href'),
    /job=reindex-job$/,
  );
  await collectCoverage(page);
});

test('subscription management keeps failed submissions and makes an immediate scan optional', async t => {
  const attempts = [];
  const { page, update } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api/user/account/')
      return route.fulfill({ json: { id: 1, is_staff: true, groups: [] } });
    if (url.pathname !== '/api/channel/') return;
    if (route.request().method() === 'GET')
      return route.fulfill({ json: { data: [], paginate: { last_page: 1 } } });
    attempts.push(route.request().postDataJSON());
    return route.fulfill({ json: attempts.length === 2 ? { task_id: 'subscription-id' } : {} });
  });
  await page.goto(origin + '/channel/');
  const filter = page.getByLabel('Subscription status');
  await update(() => filter.selectOption('true'), { show_subed_only: true });
  await update(() => filter.selectOption('false'), { show_subed_only: false });
  await update(() => filter.selectOption(''), { show_subed_only: null });
  const add = page.getByRole('button', { name: 'Add channel' });
  await add.click();
  const ids = page.getByLabel('Subscribe to channels');
  const input = channel.channel_id + '\n\n@another';
  await ids.fill(input);
  await page.getByLabel(/Scan these channels now/).check();
  const scan = page.getByRole('button', { name: 'Subscribe and scan' });
  await scan.click();
  await page.getByText(/Could not confirm the request/).waitFor();
  assert.equal(await ids.inputValue(), input);
  await scan.click();
  await page.getByText(/Subscription and upload scan requested/).waitFor();
  const data = [channel.channel_id, '@another'].map(channel_id => ({
    channel_id,
    channel_subscribed: true,
  }));
  assert.deepEqual(attempts[0], { data, review: true, scan: true });
  assert.deepEqual(attempts[1], attempts[0]);
  await add.click();
  await ids.fill(channel.channel_id);
  await page.getByRole('button', { name: 'Subscribe', exact: true }).click();
  await page.getByText(/Uploads will be checked on the next rescan/).waitFor();
  assert.deepEqual(attempts[2], { data: data.slice(0, 1), review: true });
  await collectCoverage(page);
});

test('channel policy cleanup requires a current preview and explicit confirmation', async t => {
  const { page, panel, button, state } = await policyPage(t);
  await page.goto(origin + channelPath + '/about/');
  const cleanup = panel.locator('.cvp-cleanup');
  await cleanup.locator('summary').click();
  assert.equal(await button('Preview cleanup').isDisabled(), true);
  await cleanup.getByLabel('Videos', { exact: true }).check();
  await cleanup.getByLabel('Saved format').selectOption('video');
  await cleanup.getByLabel(/Minimum days/).fill('60');
  await button('Preview cleanup').click();
  const first = cleanup.getByRole('checkbox', { name: /First/ });
  await first.check();
  assert.equal(await cleanup.getByRole('checkbox', { name: /Second/ }).isDisabled(), true);
  await button('Review deletion').click();
  await cleanup.getByRole('button', { name: 'Cancel' }).click();
  await cleanup.getByLabel(/Keep newest/).fill('3');
  assert.equal(await first.count(), 0);
  assert.equal(state.cleanup.length, 1);
  await button('Preview cleanup').click();
  await first.check();
  await button('Review deletion').click();
  await button('Permanently delete 1').click();
  await cleanup.getByText(/Deleted 1 and excluded/).waitFor();
  assert.deepEqual(state.cleanup[1], {
    action: 'preview',
    types: ['videos'],
    tracks: 'video',
    watched_only: true,
    days: 60,
    keep: 3,
  });
  assert.deepEqual(state.cleanup[2], {
    action: 'delete',
    ids: [videos[0].youtube_id],
    token: 'review-id',
  });
  await panel.getByRole('switch', { name: /Always archive/ }).click();
  await panel.getByText('Archive protection enabled.').waitFor();
  await cleanup.locator('summary').click();
  await cleanup.getByText(/Cleanup is disabled/).waitFor();
  assert.equal(await button('Preview cleanup').count(), 0);
  await collectCoverage(page);
});

test('channel policy comment purge can be cancelled and stays separate from media cleanup', async t => {
  const { page, panel, button, state } = await policyPage(t);
  await page.goto(origin + channelPath + '/about/');
  await button('Comments').click();
  await button('Preview purge').click();
  await panel
    .getByRole('group', { name: 'Confirm comment purge' })
    .getByRole('button', { name: 'Cancel' })
    .click();
  assert.deepEqual(state.comments, [{ action: 'preview' }]);
  await button('Preview purge').click();
  await button('Purge indexed comments').click();
  await panel.getByText(/Removed 10 indexed comments/).waitFor();
  assert.deepEqual(state.comments[2], { action: 'purge', token: 'comment-id' });
  assert.deepEqual(state.cleanup, []);
  await collectCoverage(page);
});

test('subscription and reindex schedules verify persisted changes before reporting success', async t => {
  const requests = [];
  const schedules = new Map();
  const root = '/api/task/schedule/';
  const { page } = await libraryPage(t, (route, url) => {
    const send = json => route.fulfill({ json });
    if (url.pathname === '/api/user/account/') return send({ id: 1, is_staff: true, groups: [] });
    if (url.pathname === '/api/task/notification/') return send({});
    if (url.pathname === root) return send([...schedules.values()]);
    if (!url.pathname.startsWith(root)) return;
    const name = url.pathname.slice(root.length, -1);
    const req = route.request();
    if (req.method() === 'DELETE') {
      schedules.delete(name);
      return route.fulfill({ status: 204 });
    }
    const data = req.postDataJSON();
    requests.push({ name, ...data });
    // Simulate a successful HTTP response without a durable change.
    if (requests.length > 1) schedules.set(name, { name, ...schedules.get(name), ...data });
    return send({});
  });
  await page.goto(origin + '/settings/scheduling/');
  const section = title => page.locator('details.cv-schedule').filter({ hasText: title });
  const scans = section('Check subscriptions for new uploads');
  await scans.locator('summary').click();
  await scans.getByLabel('Frequency').selectOption('1,4');
  await scans.getByLabel('Server time').fill('02:30');
  const save = scans.getByRole('button', { name: 'Save schedule' });
  await save.click();
  await scans.getByText(/Could not verify the saved schedule/).waitFor();
  await save.click();
  await scans.locator('summary').filter({ hasText: '30 2 1,4' }).waitFor();
  assert.deepEqual(requests[0], { name: 'update_subscribed', schedule: '30 2 1,4' });
  assert.deepEqual(requests[1], requests[0]);
  await scans.locator('summary').click();
  await scans.getByLabel('Frequency').selectOption('manual');
  await save.click();
  await scans.locator('summary').filter({ hasText: 'Manual only' }).waitFor();
  assert.equal(schedules.size, 0);
  const reindex = section('Refresh older metadata');
  await reindex.locator('summary').click();
  await reindex.getByLabel('Frequency').selectOption('custom');
  await reindex.getByLabel(/Minute, hour/).fill('  5  3  1,3,5  ');
  const days = reindex.getByLabel(/Refresh after/);
  await days.fill('-1');
  const refresh = reindex.getByRole('button', { name: 'Save schedule' });
  assert.equal(await refresh.isDisabled(), true);
  await days.fill('21');
  await refresh.click();
  await reindex.locator('summary').filter({ hasText: '5 3 1,3,5' }).waitFor();
  assert.deepEqual(requests[2], {
    name: 'check_reindex',
    schedule: '5 3 1,3,5',
    config: { days: 21 },
  });
  await collectCoverage(page);
});

test('channel order policy handles stale queue revisions and clears inherited priorities', async t => {
  const writes = [];
  const initial = { enabled: false, default: 'newest', channels: {} };
  const snapshot = {
    order: initial,
    revision: 2,
    channels: [
      { id: channel.channel_id, name: 'Gaming', count: 5, subscribed: true },
      { id: 'second', name: 'Music', count: 1, errors: 1 },
    ],
  };
  const { page } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api/user/account/')
      return route.fulfill({ json: { id: 1, is_staff: true, groups: [] } });
    if (url.pathname !== '/api/channel/policies/') return;
    if (url.searchParams.has('queue')) return route.fulfill({ json: snapshot });
    const payload = route.request().postDataJSON();
    writes.push(payload);
    snapshot.revision++;
    if (writes.length === 1) return route.fulfill({ status: 409, json: { error: 'conflict' } });
    snapshot.order = payload.queue_order;
    return route.fulfill({ json: { revision: snapshot.revision, queue_order: snapshot.order } });
  });
  await page.goto(origin + '/downloads/');
  const panel = page.locator('.cv-order');
  await panel.locator('summary').click();
  const toggle = panel.getByRole('switch');
  const save = panel.getByRole('button', { name: 'Save order' });
  await toggle.click();
  await panel.getByLabel('Find a channel').fill('gaming');
  assert.equal(await panel.getByLabel('Music priority').count(), 0);
  const priority = panel.getByLabel('Gaming priority');
  await priority.selectOption('1');
  await save.click();
  await panel.getByText(/Channel settings changed elsewhere/).waitFor();
  page.once('dialog', dialog => dialog.accept());
  await panel.getByRole('button', { name: 'Reload' }).click();
  await panel.getByRole('alert').waitFor({ state: 'detached' });
  await panel.getByRole('switch', { checked: false }).waitFor();
  await toggle.click();
  await priority.selectOption('3');
  await priority.selectOption('2');
  await panel.getByLabel('Default by publish date').selectOption('oldest');
  await panel.getByLabel('Gaming publish order').selectOption('newest');
  await save.click();
  await panel.getByText(/Saved. The current video/).waitFor();
  assert.deepEqual(writes[1], {
    action: 'queue_order',
    revision: 3,
    queue_order: {
      enabled: true,
      default: 'oldest',
      channels: { [channel.channel_id]: { order: 'newest' } },
    },
  });
  await priority.selectOption('1');
  await panel.getByRole('button', { name: 'Discard changes' }).click();
  assert.equal(await priority.inputValue(), '2');
  assert.equal(await save.isDisabled(), true);
  await collectCoverage(page);
});

async function inventoryPage(t) {
  const urlRoot = '/api' + channelPath + '/inventory/';
  const rows = ['saved', 'unqueued', 'queued', 'unqueued', 'missing_file', 'excluded'].map(
    (state, i) => ({
      id: String(i).repeat(11),
      state,
      title: 'Upload ' + i,
      tab: 'videos',
      watched: false,
    }),
  );
  const requests = [];
  const state = { loadFailed: false, submitFailed: false, scans: 0 };
  const { page } = await libraryPage(t, (route, url) => {
    const respond = (json, status = 200) => route.fulfill({ json, status });
    if (url.pathname === '/api/user/account/')
      return respond({ id: 1, is_staff: true, groups: [] });
    if (!url.pathname.startsWith(urlRoot)) return;
    if (url.pathname !== urlRoot) {
      requests.push({
        path: url.pathname,
        query: Object.fromEntries(url.searchParams),
        data: route.request().postDataJSON(),
      });
      return respond(state.submitFailed ? {} : { task_id: 'inventory-job' }, 202);
    }
    if (route.request().method() === 'POST') {
      state.scans++;
      return respond({ job: 'rescan' }, 202);
    }
    if (state.loadFailed) return respond({ error: 'Unavailable' }, 503);
    const filter = url.searchParams.get('state');
    const matching = rows.filter(row => !filter || row.state === filter);
    return respond({
      running: false,
      failed: !state.scans,
      job: state.scans ? 'rescan' : null,
      snapshot: {
        checked: '2026-01-01',
        counts: { saved: 1, queued: 1, unqueued: 2, missing_file: 1, excluded: 1 },
        total: 6,
        percent: 17,
        issues: [],
        matches: matching.length,
        rows: matching,
      },
    });
  });

  return {
    page,
    state,
    requests,
    rows,
    urlRoot,
    panel: page.getByRole('region', { name: 'Channel inventory' }),
  };
}

test('channel inventory filters uploads, retries a failed load and restricts bulk queue selection', async t => {
  const { page, state, requests, rows, panel, urlRoot } = await inventoryPage(t);
  state.loadFailed = true;
  await page.goto(origin + channelPath);
  await panel.getByText('Could not load inventory.').waitFor();

  state.loadFailed = false;
  await panel.getByRole('button', { name: 'Retry' }).click();
  await panel.getByText(/Showing the previous inventory/).waitFor();
  await panel.locator('summary').click();
  assert.equal(await panel.getByRole('button', { name: /Download options/ }).count(), 3);
  await panel.getByRole('button', { name: 'Not queued 2' }).click();
  await panel.getByText('Upload 0', { exact: true }).waitFor({ state: 'detached' });
  await panel.getByLabel('Select Upload 1').check();
  await panel.getByLabel('Select Upload 3').check();
  await panel.getByRole('combobox').selectOption({ label: 'Add to queue' });
  await panel.getByRole('button', { name: 'Apply' }).click();
  await panel.getByRole('link', { name: 'View request' }).last().waitFor();
  assert.deepEqual(requests, [
    {
      path: urlRoot + 'missing/',
      query: { mode: 'selected', state: 'unqueued', page: '1' },
      data: { ids: [rows[1].id, rows[3].id] },
    },
  ]);
  assert.equal(await panel.getByRole('link', { name: 'View request' }).count(), 2);
  await panel.getByRole('button', { name: 'Rescan inventory' }).click();
  await panel.getByText(/Showing the previous inventory/).waitFor({ state: 'detached' });
  await panel.getByText('Upload 0', { exact: true }).waitFor();
  assert.equal(state.scans, 1);
  await collectCoverage(page);
});

test('channel inventory keeps unconfirmed downloads available for retry', async t => {
  const { page, state, requests, rows, panel, urlRoot } = await inventoryPage(t);
  await page.goto(origin + channelPath);
  await panel.locator('summary').click();
  const open = panel.getByRole('button', { name: /Download options · Upload 2/ });
  const dialog = panel.getByRole('dialog');
  await open.click();
  assert.equal(await dialog.getByText('Add to queue').count(), 0);
  await page.keyboard.press('Escape');
  await dialog.waitFor({ state: 'detached' });
  assert.equal(requests.length, 0);
  await open.click();
  state.submitFailed = true;
  await dialog.getByRole('button', { name: 'Download now' }).click();
  await dialog.getByText(/Could not verify/).waitFor();
  state.submitFailed = false;
  await dialog.getByRole('button', { name: 'Download now' }).click();
  await panel.getByRole('link', { name: 'View request' }).waitFor();
  assert.deepEqual(requests[0], {
    path: urlRoot + 'missing/' + rows[2].id + '/',
    query: { mode: 'now', state: '', page: '1' },
    data: { ids: [rows[2].id] },
  });
  assert.deepEqual(requests[0], requests[1]);
  await collectCoverage(page);
});

test('theme presets save to the account and local imports require preview and consent', async t => {
  let user = 1;
  const { page, settings, update } = await libraryPage(t, (route, url) => {
    if (url.pathname === '/api/user/account/')
      return route.fulfill({ json: { id: user, is_staff: false, groups: [] } });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(origin + '/settings/user/');
  const select = page.locator('#id_stylesheet');
  const active = async color =>
    page.waitForFunction(
      expected =>
        getComputedStyle(document.documentElement)
          .getPropertyValue('--main-bg')
          .trim()
          .toLowerCase() === expected,
      color,
    );
  for (const [stylesheet, bg] of [
    ['fjord.css', '#0b1821'],
    ['ember.css', '#1d161a'],
    ['linen.css', '#f3f0e6'],
  ]) {
    await update(() => select.selectOption(stylesheet), { stylesheet });
    await active(bg);
  }
  const href = await page.getByRole('link', { name: 'Download template' }).getAttribute('href');
  const template = JSON.parse(decodeURIComponent(href.split(',')[1]));
  assert.equal(template.name, 'Linen');
  const upload = value =>
    page.locator('input[name=theme-file]').setInputFiles({
      name: 'palette.json',
      mimeType: 'application/json',
      buffer: Buffer.from(JSON.stringify(value)),
    });
  await upload({ ...template, button: 'url(evil)' });
  await page.getByText(/six-digit hex/).waitFor();
  const theme = { ...template, background: '#f0ffff', name: 'Ice' };
  await upload(theme);
  await page.getByRole('button', { name: 'Cancel preview' }).click();
  await active('#f3f0e6');
  await upload(theme);
  await page.getByRole('button', { name: 'Apply theme' }).click();
  await active('#f0ffff');
  assert.equal(settings.stylesheet, 'linen.css');
  await page.reload();
  await active('#f0ffff');
  assert.equal(await select.inputValue(), 'imported');
  user = 2;
  await page.reload();
  await select.waitFor();
  await active('#f3f0e6');
  user = 1;
  await page.reload();
  await active('#f0ffff');
  await select.selectOption('linen.css');
  await active('#f3f0e6');
  assert.equal(await page.evaluate(() => localStorage.getItem('channelvault.theme.1')), null);
  await collectCoverage(page);
});

continuityTests({ libraryPage, origin, videos, channel, monitor, assertPlaying });

playlistTests({ libraryPage, origin, channel, videos, monitor, audioClip });
videoTests({ audioClip, libraryPage, origin, videos, monitor });
settingsTests({ libraryPage, origin, channelPath });
libraryTests({ libraryPage, origin, channel, videos });
libraryActionTests({ libraryPage, origin, channel, videos, monitor, assertPlaying });
adminRecoveryTests({ inventoryPage, policyPage, libraryPage, origin, channel, videos });
