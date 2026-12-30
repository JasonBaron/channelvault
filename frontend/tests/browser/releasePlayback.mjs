import assert from 'node:assert/strict';
import { test } from 'node:test';
import { collectCoverage } from './coverage.mjs';

import { button, send, staff } from './release.mjs';

export function videoTests({ libraryPage, origin, videos, monitor, audioClip }) {
  const first = videos[0];
  const path = '/video/' + first.youtube_id;
  async function videoPage(t, intercept) {
    const { page } = await libraryPage(t, (route, url) => {
      if (/\/(nav|similar|comment)\/$/.test(url.pathname)) return send(route, []);
      return intercept(route, url) ?? staff(route, url);
    });
    await page.addInitScript(monitor, 'native');
    return page;
  }
  test('personal ratings preserve the last confirmed vote and require separate YouTube consent', async t => {
    const votes = [],
      external = [];
    const page = await videoPage(t, (route, url) => {
      if (url.pathname === '/api' + path + '/rating/') {
        const body = route.request().postDataJSON();
        votes.push(body.rating);
        return send(route, votes.length === 2 ? { rating: 'none' } : body);
      }
      if (url.hostname === 'youtube.googleapis.com') {
        external.push([
          route.request().method(),
          url.pathname,
          Object.fromEntries(url.searchParams),
        ]);
        return route.fulfill({ status: 204, headers: { 'Access-Control-Allow-Origin': origin } });
      }
    });
    await page.addInitScript(() => {
      localStorage.setItem('channelvault.youtubeClient', '123-example.apps.googleusercontent.com');
      window.google = {
        accounts: {
          oauth2: {
            initTokenClient: options => ({
              requestAccessToken: () => {
                if (window.allowTestVote) options.callback({ access_token: 'synthetic' });
                else options.error_callback();
              },
            }),
          },
        },
      };
    });
    await page.goto(origin + path);
    const like = button(page, 'Like'),
      dislike = button(page, 'Dislike');
    await like.click();
    await page.getByText('Rating saved in ChannelVault.').waitFor();
    await dislike.click();
    await page.getByText(/Could not confirm your rating/).waitFor();
    assert.equal(await like.getAttribute('aria-pressed'), 'true');
    assert.equal(await dislike.getAttribute('aria-pressed'), 'false');
    await dislike.click();
    await button(page, 'Dislike on YouTube').click();
    const modal = page.getByRole('dialog', { name: 'YouTube rating' });
    await button(modal, 'Continue with Google').click();
    await modal.getByText(/local rating is unchanged/).waitFor();
    await button(modal, 'Close').click();
    assert.deepEqual(external, []);
    assert.equal(await dislike.getAttribute('aria-pressed'), 'true');
    await page.evaluate(() => {
      window.allowTestVote = true;
    });
    await button(page, 'Dislike on YouTube').click();
    await button(modal, 'Continue with Google').click();
    await modal.getByText('YouTube accepted your rating.').waitFor();
    await button(modal, 'Close').click();
    await dislike.click();
    await page.getByText('Rating cleared in ChannelVault.').waitFor();
    assert.equal(await dislike.getAttribute('aria-pressed'), 'false');
    assert.deepEqual(votes, ['like', 'dislike', 'dislike', 'none']);
    assert.deepEqual(external, [
      ['POST', '/youtube/v3/videos/rate', { id: first.youtube_id, rating: 'dislike' }],
    ]);
    await collectCoverage(page);
  });

  test('scoped refresh reports rejected requests and reloads details only on completion', async t => {
    const requests = [];
    let completed = false;
    const page = await videoPage(t, (route, url) => {
      if (url.pathname === '/api' + path + '/')
        return send(route, { ...first, title: completed ? 'Updated title' : 'Original title' });
      if (url.pathname === '/api/refresh/') {
        requests.push([url.searchParams.get('scope'), route.request().postDataJSON()]);
        return requests.length === 1
          ? send(route, { error: 'Comments disabled' }, 409)
          : send(route, { task_id: 'metadata-job' }, 202);
      }
      if (url.pathname === '/api/task/history/' && url.searchParams.get('job') === 'metadata-job') {
        completed = true;
        return send(route, { events: [{ stage: 'done' }] });
      }
    });
    await page.clock.install();
    await page.goto(origin + path);
    await button(page, 'Refresh').click();
    const modal = page.getByRole('dialog', { name: 'Refresh video' });
    await modal.getByText('Comments only').click();
    await modal.getByText('Comments disabled').waitFor();
    await modal.getByText('Details only').click();
    const job = page.getByRole('link', { name: 'View refresh job' });
    assert.match(await job.getAttribute('href'), /job=metadata-job$/);
    await page.getByRole('heading', { name: 'Original title' }).waitFor();
    await page.clock.fastForward(3100);
    await page.getByRole('heading', { name: 'Updated title' }).waitFor();
    assert.deepEqual(
      requests,
      ['comments', 'details'].map(scope => [scope, { video: [first.youtube_id] }]),
    );
    await collectCoverage(page);
  });
  test('standalone audio keeps position and speed, then recovers from a corrupt track', async t => {
    const audio = audioClip();
    let count = 0;
    const page = await videoPage(t, (route, url) => {
      if (url.pathname.endsWith('/audio/')) {
        const body = [Buffer.alloc(0), audio, Buffer.from('bad track')][count++];
        return route.fulfill({ body, contentType: 'audio/mp4' });
      }
    });
    await page.goto(origin + path);
    const video = page.locator('video');
    await video.evaluate(v => {
      v.pause();
      v.playbackRate = 1.5;
      v.currentTime = 9;
    });
    const pausedAtNine = async prefix => {
      await page.waitForFunction(prefix => {
        const v = document.querySelector('video');
        return (
          v.readyState >= 2 && v.currentSrc.startsWith(prefix) && Math.abs(v.currentTime - 9) < 0.5
        );
      }, prefix);
      assert.deepEqual(await video.evaluate(v => [v.paused, v.playbackRate]), [true, 1.5]);
    };
    const original = origin + first.media_url;
    await pausedAtNine(original);
    await button(page, 'Listen').click();
    await page.getByText('The audio track is empty.').waitFor();
    await pausedAtNine(original);
    await button(page, 'Listen').click();
    await pausedAtNine('blob:');
    await button(page, 'Back to video').click();
    await pausedAtNine(original);
    await button(page, 'Listen').click();
    await page.getByText(/Audio unavailable. Returning to video/).waitFor();
    await pausedAtNine(original);
    assert.equal(count, 3);
    assert.equal(await page.evaluate(() => window.players.filter(v => !v.paused).length), 0);
    await collectCoverage(page);
  });

  test('Cast hands off subtitles and resume position and ignores unrelated receiver progress', async t => {
    const progress = [];
    const page = await videoPage(t, (route, url) => {
      if (url.pathname === '/api/appsettings/config/')
        return send(route, {
          application: { enable_cast: true },
          downloads: {},
          subscriptions: {},
        });
      if (url.pathname === '/api' + path + '/')
        return send(route, {
          ...first,
          title: 'One &amp; Two',
          player: { ...first.player, position: 12 },
          subtitles: [{ name: 'English', lang: 'en', media_url: '/english.vtt' }],
        });
      if (url.pathname === '/api' + path + '/progress/' && route.request().method() === 'POST') {
        progress.push(route.request().postDataJSON().position);
        return send(route, { watched: false });
      }
      if (url.hostname === 'www.gstatic.com')
        return route.fulfill({ contentType: 'text/javascript', body: '' });
      if (url.pathname === '/english.vtt')
        return route.fulfill({ contentType: 'text/vtt', body: 'WEBVTT\n\n' });
    });
    await page.goto(origin + path);
    await page.locator('#castbutton').waitFor({ state: 'attached' });
    await page.evaluate(() => {
      document.querySelector('video').pause();
      const listeners = {};
      const session = {
        async loadMedia(request) {
          window.castRequest = request;
        },
      };
      const castContext = { setOptions() {}, getCurrentSession: () => session };
      window.cast = {
        framework: {
          CastContext: { getInstance: () => castContext },
          RemotePlayer: class {
            constructor() {
              window.receiver = this;
            }
          },
          RemotePlayerController: class {
            addEventListener(event, fn) {
              listeners[event] = fn;
            }
          },
          RemotePlayerEventType: {
            IS_CONNECTED_CHANGED: 'connected',
            CURRENT_TIME_CHANGED: 'time',
            IS_PAUSED_CHANGED: 'paused',
          },
        },
      };
      window.chrome.cast = {
        AutoJoinPolicy: { ORIGIN_SCOPED: 'origin' },
        Image: class {
          constructor(url) {
            this.url = url;
          }
        },
        media: {
          TrackType: { TEXT: 'text' },
          TextTrackType: { SUBTITLES: 'subtitles' },
          Track: class {},
          GenericMediaMetadata: class {},
          MediaInfo: class {
            constructor(contentId) {
              this.contentId = contentId;
            }
          },
          LoadRequest: class {
            constructor(media) {
              this.media = media;
            }
          },
        },
      };
      window.__onGCastApiAvailable(true);
      window.castEvent = (name, fields) => {
        Object.assign(window.receiver, fields);
        listeners[name]();
      };
      window.castEvent('connected', { isConnected: true });
    });
    await page.waitForFunction(() => !!window.castRequest);
    const request = await page.evaluate(() => window.castRequest);
    assert.equal(request.currentTime, 9);
    assert.equal(request.media.contentId, origin + first.media_url);
    assert.equal(request.media.metadata.title, 'One & Two');
    assert.equal(request.media.tracks[0].trackContentId, origin + '/english.vtt');
    const sendTime = (event, seconds, id = first.youtube_id) =>
      page.evaluate(
        ({ event, seconds, id }) =>
          window.castEvent(event, {
            duration: 90,
            currentTime: seconds,
            mediaInfo: { contentId: '/media/' + id + '.mp4' },
          }),
        { event, seconds, id },
      );
    await sendTime('time', 40, videos[1].youtube_id);
    await sendTime('time', 47);
    for (const [event, time] of [
      ['time', 50],
      ['paused', 57],
    ]) {
      const saved = page.waitForResponse(
        r =>
          r.url().endsWith('/progress/') &&
          r.request().method() === 'POST' &&
          r.request().postDataJSON().position === time,
      );
      await sendTime(event, time);
      assert.equal((await saved).status(), 200);
    }
    assert.deepEqual(
      progress.filter(p => p > 30),
      [50, 57],
    );
    await collectCoverage(page);
  });
  test('video deletion resets the exclusion on cancel and navigates only after success', async t => {
    const attempts = [];
    const page = await videoPage(t, (route, url) => {
      if (url.pathname === '/api' + path + '/' && route.request().method() === 'DELETE') {
        attempts.push(url.search);
        return attempts.length === 1
          ? send(route, { error: 'busy' }, 409)
          : route.fulfill({ status: 204 });
      }
    });
    await page.goto(origin + path);
    const remove = button(page, 'Delete video');
    const dialog = page.getByRole('dialog', { name: 'Delete video' });
    const exclude = dialog.getByLabel('Do not download again');
    await remove.click();
    await exclude.uncheck();
    await button(dialog, 'Cancel').click();
    assert.deepEqual(attempts, []);
    await remove.click();
    assert.ok(await exclude.isChecked());
    await button(dialog, 'Delete').click();
    await dialog.getByText(/Could not confirm deletion/).waitFor();
    assert.equal(new URL(page.url()).pathname, path);
    await exclude.uncheck();
    await button(dialog, 'Delete').click();
    await page.waitForURL(origin + '/channel/' + first.channel.channel_id);
    assert.deepEqual(attempts, ['', '?allow_redownload=true']);
    await collectCoverage(page);
  });

  test('custom playlist membership reflects confirmed additions and removals for the current video', async t => {
    const edits = [];
    const entries = [{ youtube_id: videos[1].youtube_id }];
    const page = await videoPage(t, (route, url) => {
      if (url.pathname === '/api/playlist/' && url.searchParams.get('type') === 'custom')
        return send(route, {
          data: [{ playlist_name: 'Workday', playlist_id: 'CUSTOM', playlist_entries: entries }],
        });
      if (url.pathname === '/api/playlist/custom/CUSTOM/') {
        const edit = route.request().postDataJSON();
        edits.push(edit);
        if (edits.length === 1) return send(route, {}, 409);
        if (edit.action === 'create') entries.push({ youtube_id: edit.video_id });
        else entries.pop();
        return route.fulfill({ status: 204 });
      }
    });
    await page.goto(origin + path);
    await button(page, 'Add to playlist').click();
    const dialog = page.getByRole('dialog', { name: 'Add to playlist' });
    const add = button(dialog, 'Workday');
    await add.click();
    await dialog.getByText(/Could not confirm this playlist change/).waitFor();
    assert.equal(await add.getAttribute('aria-pressed'), 'false');
    await add.click();
    const remove = button(dialog, '✓ Workday');
    assert.equal(await remove.getAttribute('aria-pressed'), 'true');
    await remove.click();
    await add.waitFor();
    await button(dialog, 'Done').click();
    assert.deepEqual(
      edits,
      ['create', 'create', 'remove'].map(action => ({ action, video_id: first.youtube_id })),
    );
    await collectCoverage(page);
  });

  test('video details expand on demand and retry a failed audio export with a safe filename', async t => {
    const audio = audioClip();
    let attempts = 0;
    const page = await videoPage(t, (route, url) => {
      if (url.pathname === '/api' + path + '/')
        return send(route, {
          ...first,
          title: 'Set / Part:1',
          tags: ['workday'],
          stats: { ...first.stats, average_rating: 3.5 },
          streams: [
            { index: 0, type: 'video', codec: 'h264', bitrate: 100000, width: 1280, height: 720 },
            { index: 1, type: 'audio', codec: 'aac', bitrate: 32000 },
          ],
        });
      if (url.pathname.endsWith('/audio/'))
        return ++attempts === 1
          ? send(route, { error: 'Export busy' }, 503)
          : route.fulfill({ body: audio, contentType: 'audio/mp4' });
    });
    await page.goto(origin + path);
    const tag = page.getByText('workday', { exact: true });
    await button(page, 'Show more').waitFor();
    assert.equal(await tag.count(), 0);
    await button(page, 'Show more').click();
    await tag.waitFor();
    await page.getByText(/1280x720/).waitFor();
    assert.deepEqual(
      await page.locator('.rating-stars img').evaluateAll(items => items.map(item => item.alt)),
      ['full', 'full', 'full', 'half', 'empty'],
    );
    await button(page, 'Show less').click();
    assert.equal(await tag.count(), 0);
    const download = button(page, 'Download audio');
    await download.click();
    await page.getByText('Export busy').waitFor();
    const pending = page.waitForEvent('download');
    await download.click();
    const file = await pending;
    assert.equal(file.suggestedFilename(), 'Set _ Part_1 [' + first.youtube_id + '].m4a');
    assert.equal(await file.failure(), null);
    assert.equal(attempts, 2);
    await collectCoverage(page);
  });
}
