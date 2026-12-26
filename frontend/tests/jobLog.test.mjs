import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  status,
  totals,
  elapsed,
  logLines,
  matchesJob,
  filterEvents,
} from '../src/functions/jobLog.ts';
const job = {
  id: 'job-id',
  status: 'completed',
  miss: '1',
  saved: '159',
  title: 'Download',
  started: '100',
  updated: '3761',
};
test('Finished runs with failed attempts need review', () => {
  assert.equal(status(job), 'review');
  assert.equal(status({ ...job, status: 'waiting' }), 'waiting');
  assert.equal(totals(job), '159 saved · 1 failed attempt');
  assert.equal(elapsed(job), '1h 1m 1s');
});
test('Export contains only selected events with UTC time', () => {
  const text = logLines(job, [{ at: 1, stage: 'miss', text: 'Unavailable' }]);
  assert.match(text, /1970-01-01T00:00:01.000Z miss Unavailable/);
  assert.ok(!text.includes('undefined'));
});

test('Search a completed job by last issue or ID, then isolate matching warnings', () => {
  const run = {
    ...job,
    miss: '0',
    issues: '1',
    detail: 'Completed',
    last_issue: 'Metadata unavailable · PtcQaVbjyIM',
  };
  assert.equal(status(run), 'review');
  assert.ok(matchesJob(run, '  METADATA  '));
  assert.ok(matchesJob(run, 'ptcqavbjyim'));
  assert.ok(!matchesJob(run, 'private video'));
  const entries = [
    { at: 1, stage: 'issue', text: run.last_issue },
    { at: 2, stage: 'done', text: 'Completed' },
  ];
  assert.deepEqual(filterEvents(entries, 'PtcQaVbjyIM', 'issues'), [entries[0]]);
  assert.deepEqual(filterEvents(entries, '', 'done'), [entries[1]]);
  assert.deepEqual(filterEvents(entries, 'unknown', 'all'), []);
});

test('Elapsed time advances for live runs and freezes on completion', () => {
  assert.equal(elapsed({ ...job, status: 'active' }, 4600), '1h 15m 0s');
  assert.equal(elapsed(job, 4600), '1h 1m 1s');
});
