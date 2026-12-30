import assert from 'node:assert/strict';
import { test } from 'node:test';
import { loadIdentity, sendRating, validClientId } from '../src/functions/youtubeRating.ts';

test('YouTube ratings require explicit authorization and an enabled client', async t => {
  const client = '123-example.apps.googleusercontent.com';
  const video = 'FEHVGybM-SU';
  assert.equal(validClientId('secret'), false);
  let enabled = false;
  let consent = false;
  let result = 204;
  const calls = [];
  const initTokenClient = options => {
    assert.equal(options.client_id, client);
    assert.equal(options.include_granted_scopes, false);
    return {
      requestAccessToken: () => options.callback(consent ? { access_token: 'temporary' } : {}),
    };
  };
  const previous = ['window', 'localStorage', 'fetch'].map(key => [
    key,
    Object.getOwnPropertyDescriptor(globalThis, key),
  ]);
  t.after(() => {
    for (const [key, descriptor] of previous) {
      if (descriptor) Object.defineProperty(globalThis, key, descriptor);
      else delete globalThis[key];
    }
  });
  Object.defineProperty(globalThis, 'localStorage', {
    configurable: true,
    value: {
      getItem: key => (enabled && key === 'channelvault.youtubeClient' ? client : null),
    },
  });
  globalThis.window = { google: { accounts: { oauth2: { initTokenClient } } } };
  globalThis.fetch = async (url, opts) => {
    calls.push({ url, opts });
    return { status: result };
  };
  await loadIdentity();
  await assert.rejects(sendRating(client, video, 'like'), Error);
  enabled = true;
  await assert.rejects(sendRating(client, video, 'like'), Error);
  assert.equal(calls.length, 0);
  consent = true;
  for (const rating of ['like', 'dislike', 'none']) {
    await sendRating(client, video, rating);
    const { url, opts } = calls.at(-1);
    assert.equal(
      url,
      'https://youtube.googleapis.com/youtube/v3/videos/rate?id=' + video + '&rating=' + rating,
    );
    assert.equal(opts.method, 'POST');
    assert.equal(opts.credentials, 'omit');
    assert.equal(opts.headers.Authorization, 'Bearer temporary');
    assert.equal(opts.body, undefined);
  }
  result = 403;
  await assert.rejects(sendRating(client, video, 'like'), Error);
});

test('identity loader shares one request, reports failures and allows retries', async t => {
  const tags = [];
  const previous = { window: globalThis.window, document: globalThis.document };
  t.after(() => {
    for (const [name, value] of Object.entries(previous)) {
      if (value === undefined) delete globalThis[name];
      else globalThis[name] = value;
    }
  });
  globalThis.window = {};
  globalThis.document = { createElement: () => ({}), head: { appendChild: tag => tags.push(tag) } };
  const first = loadIdentity();
  assert.equal(loadIdentity(), first);
  assert.equal(tags.length, 1);
  tags[0].onerror();
  await assert.rejects(first, /failed to load/);
  const retry = loadIdentity();
  tags[1].onload();
  await assert.rejects(retry, /unavailable/);
  const ready = loadIdentity();
  window.google = { accounts: { oauth2: {} } };
  tags[2].onload();
  await ready;
});
