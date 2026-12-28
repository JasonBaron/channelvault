import { test } from 'node:test';
import assert from 'node:assert/strict';
import { sidebarOrder, moveLink } from '../src/functions/sidebarOrder.ts';

test('sidebar defaults, stored order and section boundaries', () => {
  const initial = sidebarOrder();
  assert.deepEqual(initial.Browse, ['Overview', 'Channels', 'Playlists', 'Library', 'Search']);
  const next = moveLink(initial, 'Browse', 3, -1);
  assert.equal(next.Browse[2], 'Library');
  assert.equal(initial.Browse[2], 'Playlists');
  assert.deepEqual(sidebarOrder(JSON.parse(JSON.stringify(next))), next);
  assert.equal(moveLink(initial, 'Manage', 0, -1), initial);
  assert.equal(moveLink(initial, 'Browse', 4, 1), initial);
  assert.deepEqual(
    sidebarOrder({ Browse: ['Library', 'Jobs', 'Library', 'unknown'], Manage: false }),
    {
      Browse: ['Library', 'Overview', 'Channels', 'Playlists', 'Search'],
      Manage: initial.Manage,
    },
  );
});
