import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  status,
  timeline,
  guidance,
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

test('Legacy checks retain both messages and never guess a skip reason', () => {
  const pair = [
    { stage: 'scan', text: 'Checking subscription or URL · abcdefghijk · 1/5', at: 0 },
    { stage: 'scanned', text: 'Finished URL · abcdefghijk · 1/5', at: 1 },
  ];
  const steps = timeline(pair);
  assert.equal(steps.length, 1);
  assert.equal(steps[0].item, 'abcdefghijk');
  assert.deepEqual(steps[0].entries, pair);
  assert.match(steps[0].result, /unavailable/);
  const run = { ...job, miss: '0', saved: undefined, scanned: '5', added: '0' };
  assert.match(guidance(run, pair), /did not record/);
  assert.match(guidance({ ...run, library: '5' }, pair), /already in your library/);
});
test('Adjacent batches with the same total and reset counters remain separate', () => {
  const rows = [100, 200, 100, 200].map(n => ({
    at: 1,
    stage: 'processed',
    text: 'Processed records · ' + n + '/200',
  }));
  assert.deepEqual(
    timeline(rows).map(s => s.entries.length),
    [2, 2],
  );
  const index = [{ stage: 'export' }, rows[0], rows[1], { stage: 'exported', count: 200 }].map(
    e => ({ text: 'Video index', at: 1, ...e, category: 'Videos' }),
  );
  const [videos, zip] = timeline([
    ...index,
    { stage: 'backup', text: 'Created index backup', file: 'backup.zip', bytes: 1048576, count: 3 },
  ]);
  assert.equal(videos.name, 'Videos');
  assert.equal(videos.result, '200 records exported');
  assert.equal(zip.result, '3 parts · 1.0 MiB');
});
test('Pacing explains the wait and a failed item stays visible', () => {
  const entries = [
    {
      at: 1,
      stage: 'scanned',
      current: 1,
      total: 2,
      text: 'Finished URL',
      outcome: 'Already in library',
      media: 'Framing',
    },
    { at: 1, stage: 'pacing', current: 1, total: 2, text: 'Scheduled pause', seconds: 16 },
  ];
  const [step, problem] = timeline([...entries, { stage: 'issue', text: 'Metadata unavailable' }]);
  assert.equal(step.name, 'Framing');
  assert.match(step.result, /16s scheduled pause/);
  assert.equal(problem.problem, true);
  assert.match(guidance({ ...job, status: 'active' }, entries), /2 of 2/);
  assert.match(
    guidance({ ...job, status: 'active' }, [{ stage: 'transfer' }]),
    /Index the metadata/,
  );
});

test('Old checks show a resolved title with the ID still searchable', () => {
  const item = 'YYs2FKzd9j4';
  const media = 'Calculating Volume';
  const events = ['scan', 'scanned'].map(stage => ({
    at: 1,
    stage,
    item,
    media,
    text: 'Check · ' + item + ' · 1/5 · ' + media,
  }));
  const [step] = timeline(events);
  assert.equal(step.name, media);
  assert.equal(step.item, item);
  assert.match(step.result, /unavailable/);
  assert.equal(filterEvents(events, 'volume', 'all').length, 2);
  assert.equal(filterEvents(events, item, 'all').length, 2);
  const [failed] = timeline([
    {
      at: 1,
      stage: 'miss',
      item,
      media,
      text: 'Download failed · Timed out · ' + item + ' · ' + media,
    },
  ]);
  assert.equal(failed.name, media);
  assert.equal(failed.result, 'Download failed · Timed out');
});

test('subscription history distinguishes tabs and identifies provider backoff', () => {
  const entries = ['Videos', 'Shorts', 'Streams'].flatMap((tab, index) => [
    { stage: 'scan', item: 'creator', text: 'Checking', current: index + 1, total: 3, tab },
    {
      stage: 'scanned',
      item: 'creator',
      text: 'Done',
      current: index + 1,
      total: 3,
      outcome: 'No new videos queued',
    },
  ]);
  assert.deepEqual(
    timeline(entries).map(step => step.name),
    ['Videos · creator', 'Shorts · creator', 'Streams · creator'],
  );
  const paused = { stage: 'scan_backoff', text: 'Provider busy' };
  const failed = { stage: 'scan_aborted', text: 'Stopped' };
  assert.deepEqual(filterEvents([...entries, paused, failed], '', 'issues'), [paused, failed]);
  assert.match(
    guidance({ ...job, status: 'failed' }, [paused, failed, { stage: 'failed', text: 'Failed' }]),
    /Retry|Try again/,
  );
});
