import { test } from 'node:test';
import assert from 'node:assert/strict';
import { classify, readExport, youtubeId } from '../src/functions/takeout.ts';
const id = 'abcdefghij_';
test('History merges repeated plays and rejects unrelated hosts', () => {
  const event = {
    titleUrl: 'https://www.youtube.com/watch?v=' + id,
    title: 'Watched Demo',
    time: '2020-01-01',
  };
  const text = JSON.stringify([
    event,
    { ...event, time: '2023-01-01' },
    {},
    { titleUrl: 'https://youtube.com.invalid/watch?v=' + id },
  ]);
  const load = () => classify(readExport('watch-history.json', text), { [id]: 'Saved' });
  const result = load();
  assert.deepEqual(load(), result);
  assert.equal(result.skipped, 2);
  assert.equal(result.repeated, 1);
  assert.equal(result.rows[0].date.slice(0, 4), '2023');
  assert.equal(result.counts.Saved, 1);
  assert.equal(youtubeId('https://youtu.be/' + id + '?t=26'), id);
  assert.equal(youtubeId('https://www.youtube.com/shorts/' + id), id);
});
test('HTML extracts only links without loading other elements', () => {
  const r = readExport(
    'watch-history.html',
    '<img src="https://example.org"><a href="https://music.youtube.com/watch?v=' +
      id +
      '&amp;rest">Track</a>',
  );
  assert.equal(r.rows.length, 1);
  assert.equal(r.rows[0].id, id);
});
test('playlist positions stay distinct and keep gaps', () => {
  const text =
    '\uFEFFPlaylist ID,Playlist Title\r\nabc,"one, two"\r\n\r\n"Video ID",Playlist Video Creation Timestamp\r\n' +
    id +
    ',2026\r\n,2025\r\n' +
    id +
    ',2024\r\n12345678901,2023';
  const r = classify(readExport('Night.csv', text), { [id]: 'Ignored' });
  assert.deepEqual(
    r.rows.map(x => x.position),
    [1, 3, 4],
  );
  assert.deepEqual(r.counts, { Ignored: 2, Missing: 1 });
  assert.equal(r.repeated, 1);
  assert.equal(r.skipped, 1);
});
test('no guesses for unrelated exports or malformed inputs', () => {
  assert.throws(() => readExport('history.json', '[]'));
  assert.throws(() => readExport('watch-history.json', '{'));
  assert.throws(() => readExport('playlists.csv', 'Playlist ID,Title'));
  assert.throws(() => readExport('x.csv', 'Video ID\n"foo'));
});
