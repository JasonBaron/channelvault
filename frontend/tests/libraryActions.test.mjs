import { test } from 'node:test';
import assert from 'node:assert/strict';
import { reviewedVideos, deleteReviewed, retentionDays } from '../src/functions/libraryActions.ts';
const items = ['one', 'two', 'three'].map(youtube_id => ({ youtube_id, title: youtube_id }));
test('only complete visible selections can be reviewed', () => {
  assert.deepEqual(reviewedVideos([], items), []);
  assert.deepEqual(reviewedVideos(['one', 'missing'], items), []);
  assert.deepEqual(reviewedVideos(['one', 'one', 'two'], items), items.slice(0, 2));
});
test('success requires a confirmed deletion for each item', async () => {
  const done = [];
  assert.deepEqual(
    await deleteReviewed(
      items,
      async () => ({ status: 204 }),
      id => done.push(id),
    ),
    { deleted: 3, failed: null },
  );
  assert.deepEqual(done, ['one', 'two', 'three']);
});
for (const failure of [403, 404, 500, 'network']) {
  test('stop at the first unconfirmed delete ' + failure, async () => {
    const attempted = [],
      done = [];
    const result = await deleteReviewed(
      items,
      async id => {
        attempted.push(id);
        if (id === 'one') return { status: 204 };
        if (failure === 'network') throw Error();
        return { status: failure };
      },
      id => done.push(id),
    );
    assert.deepEqual(result, { deleted: 1, failed: items[1] });
    assert.deepEqual(done, ['one']);
    assert.deepEqual(attempted, ['one', 'two']);
  });
}
test('automatic cleanup rejects blank, decimal and nonpositive days', () => {
  for (const text of ['', '0', '-1', '3.5', '1e2', '2147483648'])
    assert.equal(retentionDays(text), null);
  assert.equal(retentionDays('30'), 30);
});
