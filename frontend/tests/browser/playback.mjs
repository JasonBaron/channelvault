// Run after npm run build. Only local build files and synthetic media are served.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { existsSync, readdirSync } from 'node:fs';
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
  readdirSync('dist', { recursive: true, withFileTypes: true })
    .filter(entry => entry.isFile())
    .map(entry => {
      const file = resolve(entry.parentPath, entry.name);
      return [file.slice(resolve('dist').length), file];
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
    },
  );
}
