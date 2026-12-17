import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { periods, activitySeries } from '../src/functions/activity.ts';

const rows = n =>
  Array.from({ length: n }, (_, i) => ({ date: String(i), count: i, media_size: i * 1e9 }));
const activity = { days: rows(90), hours: rows(24) };
for (const range of periods) {
  test('Chart range ' + range, () => {
    const series = activitySeries(activity, range, false, true);
    const n = range === 1 ? 24 : range;
    const end = range === 1 ? 23 : 89;
    assert.equal(series.points.length, n);
    assert.equal(series.total, (n * (2 * end - n + 1)) / 2);
    assert.equal(series.points.at(-1).count, end);
    assert.equal(series.path.split(' ').length, n);
    assert.equal(activitySeries(activity, range, true, false).total, series.total * 1e9);
  });
}
test('SI and IEC scale the same bytes differently', () => {
  const source = { ...activity, days: [{ count: 1, date: 'a', media_size: 4.1e9 }] };
  assert.equal(activitySeries(source, 7, true, false).scale, 3.82);
  assert.equal(activitySeries(source, 7, true, true).scale, 8);
});
test('An empty library has a flat chart', () => {
  const series = activitySeries({ days: Array(7).fill(rows(1)[0]), hours: [] }, 7, false, true);
  assert.equal(series.total, 0);
  assert.ok(series.path.split(' ').every(p => p.endsWith(',160')));
});
function luma(hex) {
  const rgb = hex
    .match(/../g)
    .map(c => parseInt(c, 16) / 255)
    .map(c => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4));
  return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2];
}
for (const theme of ['dark', 'midnight', 'light', 'matrix', 'custom']) {
  test(theme + ' theme contrast', () => {
    const sheet = readFileSync(new URL('../public/css/' + theme + '.css', import.meta.url), 'utf8');
    const colors = Object.fromEntries(
      [...sheet.matchAll(/--([\w-]+): #([\da-f]{6});/gi)].map(m => [m[1], luma(m[2])]),
    );
    function check(f, b) {
      const x = colors[f],
        y = colors[b];
      assert.ok((Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05) >= 4.5, f + ' on ' + b);
    }
    colors.white = 1;
    for (const fg of [
      'main-font',
      'accent-font-dark',
      'accent-font-light',
      'highlight-error-light',
    ])
      for (const bg of ['main-bg', 'highlight-bg']) check(fg, bg);
    check('white', 'button-bg');
    check('white', 'highlight-error');
  });
}
