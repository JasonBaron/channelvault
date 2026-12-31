import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  bookmark,
  queueForVideo,
  resumePlayback,
  playbackState,
  startPlayback,
  stepPlayback,
} from '../src/functions/playlistPlayback.ts';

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

test('resume a video by ID after the playlist changes, including audio mode', () => {
  const queue = startPlayback(playlist, false);
  const saved = bookmark({ ...queue, audio: true, position: 1 }, 96.8);
  const changed = { ...queue, ids: ['new', 'first', 'second', 'third'] };
  const resume = resumePlayback(changed, saved);
  assert.equal(resume.position, 2);
  assert.equal(resume.offset, 96);
  assert.equal(resume.audio, true);
  assert.equal(stepPlayback(resume, 1).offset, 0);
  assert.equal(stepPlayback(resume, -1).audio, true);
  const next = resumePlayback({ ...queue, ids: ['first', 'third'] }, saved);
  assert.equal(next.position, 1);
  assert.equal(next.offset, 0);
  assert.equal(resumePlayback({ ...queue, ids: ['first'] }, saved), undefined);
});

test('a shuffled or selected run resumes only its remaining available members', () => {
  const queue = startPlayback(playlist, false);
  for (const mode of [{ selected: true }, { shuffled: true }]) {
    const saved = bookmark({ ...queue, ...mode, ids: ['third', 'first'] }, 42);
    const run = resumePlayback(queue, saved);
    assert.deepEqual(run.ids, ['third', 'first']);
    assert.equal(run.offset, 42);
    const reduced = resumePlayback({ ...queue, ids: ['first', 'second'] }, saved);
    assert.deepEqual(reduced.ids, ['first']);
    assert.equal(reduced.offset, 0);
    assert.equal(resumePlayback({ ...queue, ids: ['second'] }, saved), undefined);
  }
});

test('resume the right video and step over a missing item', () => {
  assert.equal(queueForVideo(playlist, 'first').offset, undefined);
  assert.equal(queueForVideo(playlist, 'first', 0).offset, 0);
  const run = queueForVideo(playlist, 'first', 32);
  assert.equal(run.offset, 32);
  const next = stepPlayback(run, 1);
  assert.equal(next.ids[next.position], 'second');
  assert.equal(next.offset, 0);
  assert.equal(queueForVideo(playlist, 'gap', 12), undefined);
});
test('honor a matching custom run without jumping to a different bookmark', () => {
  const resume = {
    video: 'third',
    position: 0,
    seconds: 42,
    audio: true,
    shuffled: true,
    order: ['third', 'gap', 'first'],
  };
  const marked = { ...playlist, resume };
  const run = queueForVideo(marked, 'third', 0);
  assert.deepEqual(run.ids, ['third', 'first']);
  assert.equal(run.audio, true);
  assert.equal(run.offset, 0);
  const previous = queueForVideo(marked, 'second', 24);
  assert.equal(previous.ids[previous.position], 'second');
  assert.equal(previous.offset, 24);
});
