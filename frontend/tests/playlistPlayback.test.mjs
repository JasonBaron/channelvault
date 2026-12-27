import { test } from 'node:test';
import assert from 'node:assert/strict';
import { playbackState, startPlayback, stepPlayback } from '../src/functions/playlistPlayback.ts';

const playlist = {
  playlist_id: 'abc',
  playlist_name: 'Series',
  playlist_entries: ['first', 'gap', 'second', 'third'].map(youtube_id => ({
    youtube_id,
    downloaded: youtube_id !== 'gap',
    availability: youtube_id === 'gap' ? 'missing' : 'saved',
  })),
};
test('play saved entries in playlist order, skipping missing videos and stopping at the end', () => {
  const start = startPlayback(playlist, false);
  assert.deepEqual(start.ids, ['first', 'second', 'third']);
  assert.equal(stepPlayback(start, -1), undefined);
  const second = stepPlayback(start, 1);
  assert.equal(second.position, 1);
  assert.deepEqual(stepPlayback(second, -1), start);
  assert.equal(stepPlayback(stepPlayback(second, 1), 1), undefined);
});
test('shuffle retains each saved entry and leaves playlist order unchanged', () => {
  const start = startPlayback(playlist, true);
  assert.deepEqual([...start.ids].sort(), ['first', 'second', 'third']);
  assert.equal(stepPlayback(start, 1).ids, start.ids);
  assert.equal(playlist.playlist_entries[0].youtube_id, 'first');
  assert.deepEqual(startPlayback({ ...playlist, playlist_entries: [] }, false).ids, []);
});

test('play only the selected saved entries in playlist order across pages', () => {
  const subset = startPlayback(playlist, false, ['third', 'gap', 'absent', 'first', 'third']);
  assert.deepEqual(subset.ids, ['first', 'third']);
  assert.equal(stepPlayback(subset, 1).ids[1], 'third');
  assert.deepEqual(startPlayback(playlist, false, []).ids, []);
  assert.deepEqual(startPlayback(playlist, false).ids, ['first', 'second', 'third']);
});

test('a direct click uses the selected video and current playlist only', () => {
  const queue = startPlayback(playlist, false);
  assert.equal(playbackState(queue, 'second').playback.position, 1);
  assert.equal(playbackState(queue, 'gap'), undefined);
  assert.equal(playbackState(queue, 'unknown'), undefined);
  const other = startPlayback(
    { ...playlist, playlist_id: 'other', playlist_entries: playlist.playlist_entries.slice(2) },
    false,
  );
  assert.equal(playbackState(other, 'second').playback.position, 0);
  assert.equal(playbackState(other, 'second').playback.id, 'other');
  assert.equal(playbackState(other, 'first'), undefined);
  assert.equal(queue.position, 0);
});
test('stale downloaded flags never make unavailable or unverified entries playable', () => {
  const playlist_entries = [
    undefined,
    'queued',
    'missing',
    'unavailable',
    'excluded',
    'ignored',
  ].map(availability => ({ youtube_id: 'stale', downloaded: true, availability }));
  assert.deepEqual(startPlayback({ ...playlist, playlist_entries }, false).ids, []);
});
