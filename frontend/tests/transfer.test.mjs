import { test } from 'node:test';
import assert from 'node:assert/strict';
import { streamPercent, size, duration } from '../src/functions/transfer.ts';

test('Only show a percentage for a stream with a known total and actual progress', () => {
  const transfer = { phase: 'transfer', total: 1000, downloaded: 802 };
  assert.equal(streamPercent(transfer), 80.2);
  assert.equal(streamPercent({ ...transfer, downloaded: 0 }), 0);
  assert.equal(streamPercent({ ...transfer, downloaded: 1200 }), 100);
  for (const partial of [
    undefined,
    {},
    { ...transfer, total: 0 },
    { ...transfer, downloaded: undefined },
    { ...transfer, phase: 'index' },
  ]) {
    assert.equal(streamPercent(partial), undefined);
  }
});
test('Transfer size and ETA share the same units in Activity, Downloads and Jobs', () => {
  assert.equal(size(1024 ** 2), '1 MiB');
  assert.equal(duration(129), '02:09');
  assert.equal(duration(3675), '01:01:15');
});
