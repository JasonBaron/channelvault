import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  average,
  navigationSamples,
  observe,
  playerTracker,
  report,
} from '../src/functions/performance.ts';

test('export accepts only known integer counters and redacts build and date', () => {
  const data = {
    hours: 72,
    totals: { api: 2, api_ms: 245, first_byte: 'private', overlap: -1, url: 'sensitive' },
    user: 'private',
  };
  const shared = report(data, true, 'private');
  assert.equal(shared.retentionHours, 72);
  assert.equal(shared.totals.api, 2);
  assert.equal(shared.totals.overlap, 0);
  assert.equal(shared.totals.first_byte, 0);
  assert.equal('exportedAt' in shared, false);
  assert.doesNotMatch(JSON.stringify(shared), /private|sensitive|url|user|build/i);
  const local = report(data, false, 'trial');
  assert.equal(local.build, 'trial');
  assert.ok(Date.parse(local.exportedAt));
  assert.doesNotMatch(JSON.stringify(local), /sensitive|private/);
  assert.equal(average(data.totals, 'api'), '123 ms');
  assert.equal(average(data.totals, 'startup'), 'No samples');
});

test('navigation samples include only completed, bounded timings', () => {
  assert.deepEqual(navigationSamples({ responseStart: 1.6, loadEventEnd: 20, name: 'private' }), [
    { event: 'first_byte', ms: 2 },
    { event: 'page_load', ms: 20 },
  ]);
  assert.deepEqual(navigationSamples({ responseStart: 0, loadEventEnd: 400000 }), []);
});

test('playback counters separate initial buffering, seeking, pauses and overlaps', () => {
  const events = [];
  const track = playerTracker(sample => events.push(sample));
  const media = { volume: 1, muted: false };
  const other = { ...media, paused: true };
  const fire = (type, t = 10) => track(type, media, t, [other, media]);
  fire('play', 2);
  fire('waiting');
  fire('playing');
  media.seeking = true;
  fire('waiting');
  media.seeking = false;
  fire('waiting');
  fire('waiting');
  other.paused = false;
  fire('playing');
  fire('pause');
  fire('waiting');
  other.muted = true;
  fire('playing');
  fire('error');
  assert.deepEqual(events, [
    { event: 'startup', ms: 8 },
    { event: 'waiting' },
    { event: 'overlap' },
    { event: 'media_error' },
  ]);
});

test('disabled observers do nothing and stopping detaches listeners', t => {
  const events = [];
  class Media extends EventTarget {}
  const win = new EventTarget();
  const doc = new Media();
  doc.querySelectorAll = () => [];
  const previous = ['document', 'window', 'HTMLMediaElement'].map(k => [k, globalThis[k]]);
  t.after(() => {
    for (const [k, value] of previous) {
      if (value === undefined) delete globalThis[k];
      else globalThis[k] = value;
    }
  });
  Object.assign(globalThis, { window: win, document: doc, HTMLMediaElement: Media });
  const ctrl = new AbortController();
  const send = s => events.push(s);
  observe({ browser: false, player: false }, send, ctrl.signal);
  win.dispatchEvent(new Event('error'));
  doc.dispatchEvent(new Event('playing'));
  assert.deepEqual(events, []);
  observe({ browser: true, player: true }, send, ctrl.signal);
  win.dispatchEvent(new Event('error'));
  doc.dispatchEvent(new Event('playing'));
  doc.dispatchEvent(new Event('error'));
  ctrl.abort();
  win.dispatchEvent(new Event('error'));
  doc.dispatchEvent(new Event('error'));
  assert.deepEqual(events, [{ event: 'script_error' }, { event: 'media_error' }]);
});

test('each playing tab emits one anonymous pulse per interval and stops on opt out', t => {
  const old = globalThis.document;
  const media = { paused: true, ended: false, readyState: 4 };
  t.after(() => {
    if (old) globalThis.document = old;
    else delete globalThis.document;
  });
  globalThis.document = Object.assign(new EventTarget(), {
    querySelectorAll: () => [media, media],
  });
  let tick;
  t.mock.method(globalThis, 'setInterval', (fn, ms) => {
    tick = fn;
    assert.equal(ms, 10000);
    return 123;
  });
  const stop = t.mock.method(globalThis, 'clearInterval', () => {});
  const ctrl = new AbortController();
  const events = [];
  observe({ browser: false, player: true }, event => events.push(event), ctrl.signal);
  tick();
  media.paused = false;
  tick();
  media.ended = true;
  tick();
  ctrl.abort();
  assert.deepEqual(events, [{ event: 'playing' }]);
  assert.equal(stop.mock.calls[0].arguments[0], 123);
});
