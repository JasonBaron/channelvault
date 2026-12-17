import { test } from 'node:test';
import assert from 'node:assert/strict';
import { reportTitle, downloadSummary } from '../src/functions/downloadSummary.ts';

const zone = 'America/New_York';
const window = { start: '2026-12-17T23:00:00-05:00', end: '2026-12-18T07:00:00-05:00', zone };
const data = {
  window,
  zone,
  items: [{ title: 'private title' }],
  summary: { attempts: 48, saved: 44, failed: 3, unfinished: 1, retries: 2, media_size: 2 ** 30 },
};
test('Export uses all attempts and excludes item details', () => {
  const report = downloadSummary(data, 7, false, '2026-12-18T11:00:00Z');
  for (const line of [
    'Attempts: 48',
    'Saved: 44',
    'Failed: 3',
    'Unfinished: 1',
    'Retries included in attempts: 2',
    'Media saved: 1.0 GiB',
    zone,
    '2026-12-18T11:00:00Z',
  ])
    assert.ok(report.includes(line));
  assert.ok(!report.includes('private title'));
});
test('Time ranges include the latest-window fallback and all time', () => {
  assert.equal(reportTitle(null, 7), 'Last 7 days');
  assert.equal(reportTitle(null, 1), 'Last 24 hours');
  assert.equal(reportTitle(null, 0), 'All recorded attempts');
  assert.match(
    downloadSummary({ ...data, window: null }, 30, true, 'now'),
    /Last 30 days.*[\s\S]*1.1 GB/,
  );
});
test('Overnight dates are rendered in the recorded zone', () => {
  const expected = new Intl.DateTimeFormat(undefined, {
    timeZone: zone,
    year: 'numeric',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  });
  assert.equal(
    reportTitle(window, 7),
    expected.formatRange(new Date(window.start), new Date(window.end)),
  );
});
