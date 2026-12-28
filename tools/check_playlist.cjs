// Run from the repository root after building frontend/dist.
// Requires Chrome and playwright-core on the Node module path. No live API.
const { chromium } = require('playwright-core');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

async function check(page) {
  const root = path.resolve('frontend/dist');
  const channel = { channel_id: 'UC' + '1'.repeat(22), channel_name: 'Test channel' };
  const playlist = {
    playlist_id: 'PL12345',
    playlist_type: 'regular',
    playlist_name: 'XCOM 2',
    playlist_channel: channel.channel_name,
    playlist_channel_id: channel.channel_id,
    playlist_subscribed: false,
    playlist_active: true,
    playlist_last_refresh: '2026-12-26',
    playlist_entries: Array.from({ length: 33 }, (_, idx) => ({
      youtube_id: String(idx).padStart(11, '0'),
      title: 'Episode ' + (idx + 1),
      idx,
      downloaded: false,
      availability: 'missing',
    })),
  };
  const data = {
    '/api/ping/': { response: 'pong', user: 1, version: 'trial' },
    '/api/user/me/': {
      stylesheet: 'midnight.css',
      page_size: 20,
      view_style_home: 'table',
      view_style_playlist: 'list',
      grid_items: 3,
    },
    '/api/user/account/': { id: 1, is_staff: true, is_superuser: true, groups: [] },
    '/api/appsettings/config/': {
      downloads: {},
      subscriptions: {},
      application: { enable_cast: false },
    },
    '/api/notification/': [],
    '/api/video/': { data: [] },
    ['/api/channel/' + channel.channel_id + '/']: channel,
    '/api/playlist/PL12345/': playlist,
    '/api/playlist/': {
      data: [
        {
          ...playlist,
          playlist_counts: { downloaded: 0, total: 33, watched: 0, unwatched: 0 },
        },
      ],
      hidden_rules: [],
    },
  };
  let updates = 0;
  const jobs = [];
  const errors = [];
  page.on('console', (event) => {
    if (/HydrateFallback|isConnected false|after reload/.test(event.text())) errors.push(event.text());
  });
  page.on('pageerror', (e) => errors.push(e.message));
  await page.route('**/*', (route) => {
    const req = route.request();
    const { hostname, pathname } = new URL(req.url());
    if (hostname !== 'cv.test') return route.abort();
    if (!pathname.startsWith('/api/')) {
      const file = path.join(root, pathname);
      return route.fulfill({
        path:
          file.startsWith(root + path.sep) && fs.existsSync(file) && fs.statSync(file).isFile()
            ? file
            : path.join(root, 'index.html'),
      });
    }
    if (req.method() === 'POST' && pathname === '/api/playlist/PL12345/') {
      playlist.playlist_subscribed = req.postDataJSON().playlist_subscribed;
      updates++;
    }
    if (pathname === '/api/refresh/') {
      jobs.push(req.postDataJSON());
      return route.fulfill({ json: { task_id: 'refresh' } });
    }
    return route.fulfill({ json: data[pathname] || {} });
  });
  const button = (name) => page.getByRole('button', { name, exact: true });
  await page.goto('http://cv.test/playlist/');
  const card = page.locator('.playlist-item');
  await card.getByText(/0\/33 downloaded/).waitFor();
  await card.locator('input').check();
  assert.equal(new URL(page.url()).pathname, '/playlist/');
  await card.locator('h3').scrollIntoViewIfNeeded();
  const owner = await card.locator('h3').boundingBox();
  await page.mouse.click(owner.x + owner.width / 2, owner.y + owner.height / 2);
  await page.waitForURL('**/playlist/PL12345');
  await page.getByText('0 watched · 0 unwatched').waitFor();
  await page.getByText('0/33 saved').waitFor();
  await page.locator('.cv-missing summary').click();
  assert.equal(await page.locator('.cv-missing-title').count(), 33);
  assert.equal(await button('Play all').isDisabled(), true);
  await page.getByLabel('Select all (33)').check();
  for (let i = 0; i < 8; i++) {
    await button(i % 2 ? 'Unsubscribe' : 'Subscribe').click();
    await button(i % 2 ? 'Subscribe' : 'Unsubscribe').waitFor();
    assert.equal(await button('Reindex').count(), 1);
    assert.equal(await page.locator('dialog[aria-label="Reindex playlist"]').count(), 1);
    assert.equal(await button('Download missing (33)').count(), 1);
    assert.equal(await page.getByText('33 selected', { exact: true }).count(), 1);
  }
  const unnamed = 'input:not([name],[id]), select:not([name],[id]), textarea:not([name],[id])';
  const unsized = 'img[loading=lazy]:not([width][height])';
  assert.equal(await page.locator(unnamed + ', ' + unsized).count(), 0);
  assert.equal(updates, 8);
  assert.equal(jobs.length, 0);
  await button('Reindex').click();
  await button('Playlist only').click();
  await page.getByText('View job', { exact: true }).waitFor();
  assert.deepEqual(jobs, [{ playlist: ['PL12345'] }]);
  assert.deepEqual(errors, []);
  console.log('Eight subscription changes, one Reindex control, one requested job.');
}
async function run() {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ serviceWorkers: 'block' });
    page.setDefaultTimeout(5000);
    await check(page);
  } finally {
    await browser.close();
  }
}
run().catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
