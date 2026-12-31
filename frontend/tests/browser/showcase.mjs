// From frontend, run npm run build then node tests/browser/showcase.mjs.
import assert from 'node:assert/strict';
import { readdirSync } from 'node:fs';
import { resolve } from 'node:path';
import { chromium } from 'playwright-core';

const origin = 'https://cv.test';
const folder = resolve('../assets/demo');
const videos = [
  ['midnight', 'Camping under the northern lights', 'Northbound', '18:32'],
  ['dunes', 'Walking the dunes at sunset', 'Field Notes', '12:08'],
  ['surf', 'First swell of the summer', 'Above Water', '08:45'],
  ['studio', 'Analog sessions after dark', 'Room Tone', '42:17'],
  ['fox', 'Winter tracks in the pines', 'Field Notes', '16:24'],
  ['city', 'Last tram through the city', 'Night Lines', '28:51'],
  ['ember', 'Forging a kitchen knife', 'Work in Steel', '22:04'],
  ['turtle', 'A morning on the reef', 'Below the Tide', '09:38'],
].map(([art, title, name, duration], i, items) => ({
  title,
  youtube_id: String(i + 1).repeat(11),
  channel: {
    channel_name: name,
    channel_id: 'UC' + String(items.findIndex(row => row[2] === name) + 1).repeat(22),
    channel_subscribed: true,
    channel_tags: [],
    channel_overwrites: {},
  },
  vid_type: 'videos',
  active: true,
  stats: { view_count: (i + 1) * 1234 },
  player: {
    watched: false,
    duration_str: duration,
    duration: Number(duration.slice(0, 2)) * 60 + Number(duration.slice(3)),
  },
  vid_thumb_url: '/art/' + art + '.jpg',
  streams: [],
  media_url: '/clip-' + i + '.mp4',
  published: '2026-12-' + (27 - i),
  description: title,
}));
const collections = [
  'Under Arctic skies',
  'Desert trails',
  'Surf from above',
  'Studio sessions',
  'Into the wild',
  'City walks',
  'At the forge',
  'Life on the reef',
];
const playlists = videos
  .slice(4)
  .concat(videos.slice(0, 4))
  .map((video, i) => ({
    playlist_channel_id: video.channel.channel_id,
    playlist_thumbnail: video.vid_thumb_url,
    playlist_updated: '2026-12-26',
    playlist_last_refresh: '2026-12-28T00:00:00Z',
    playlist_entries: [],
    playlist_id: 'PL' + video.youtube_id,
    playlist_type: 'regular',
    playlist_name: collections[videos.indexOf(video)],
    playlist_channel: video.channel.channel_name,
    playlist_subscribed: true,
    playlist_counts: { downloaded: 10 + i, total: 10 + i + (i % 3), watched: i + 1, unwatched: 9 },
  }));
const responses = {
  '/api/playlist/': { data: playlists, hidden_rules: [] },
  '/api/ping/': { response: 'pong', user: 1 },
  '/api/user/me/': {
    stylesheet: 'midnight.css',
    page_size: 24,
    sort_by: 'downloaded',
    sort_order: 'desc',
    view_style_home: 'grid',
    view_style_playlist: 'grid',
    grid_items: 4,
    hide_watched: null,
    vid_type_filter: null,
    file_size_unit: 'binary',
  },
  '/api/user/account/': { id: 1, is_staff: true, username: 'Demo', groups: [] },
  '/api/appsettings/config/': {
    downloads: {},
    subscriptions: {},
    application: { enable_cast: false },
  },
  '/api/notification/': [],
  '/api/video/': { data: videos },
};
const files = new Map();
for (const [root, prefix] of [
  ['dist', '/'],
  [folder, '/art/'],
]) {
  for (const file of readdirSync(root, { recursive: true, withFileTypes: true })) {
    if (!file.isFile()) continue;
    const path = resolve(file.parentPath, file.name);
    files.set(prefix + path.slice(resolve(root).length + 1), path);
  }
}
const browser = await chromium.launch({ channel: 'chrome' });
try {
  const page = await browser.newPage({
    viewport: { width: 1440, height: 1070 },
    timezoneId: 'UTC',
    locale: 'en-US',
    serviceWorkers: 'block',
  });
  const errors = [];
  page.on('pageerror', e => errors.push(e.message));
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== origin) return route.abort();
    const path = url.pathname;
    if (path.startsWith('/api/')) {
      return route.fulfill({
        json: url.search.includes('continue') ? { data: [] } : (responses[path] ?? {}),
      });
    }
    return route.fulfill({ path: files.get(path) ?? files.get('/index.html') });
  });
  page.setDefaultTimeout(6000);
  async function capture(name, path, title) {
    await page.goto(origin + path, { waitUntil: 'networkidle' });
    await page.getByText(title, { exact: true }).first().waitFor();
    await page.evaluate(async () => {
      await document.fonts.ready;
      await Promise.all(
        [...document.images].filter(img => img.src.includes('/art/')).map(img => img.decode()),
      );
    });
    await page.screenshot({ path: resolve(folder, name + '.png'), animations: 'disabled' });
  }
  await capture('library', '/library/', videos[0].title);
  await page.setViewportSize({ width: 1440, height: 1180 });
  await capture('playlists', '/playlist/', collections[0]);
  await page.setViewportSize({ width: 410, height: 855 });
  await capture('mobile', '/library/', videos[0].title);
  assert.deepEqual(errors, []);
} finally {
  await browser.close();
}
