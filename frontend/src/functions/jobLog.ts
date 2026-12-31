export type Job = {
  id: string;
  title: string;
  status: string;
  detail: string;
  started: string;
  updated: string;
  percent: string;
  event_count?: string;
  video?: string;
  video_total?: string;
  scan_mode?: string;
  retry_at?: string;
  last_issue?: string;
  issues?: string;
  added?: string;
  saved?: string;
  miss?: string;
  scanned?: string;
  embed?: string;
  retry?: string;
  result?: string;
  library?: string;
  pending?: string;
  ignored?: string;
};
export type Entry = {
  at: number;
  stage: string;
  text: string;
  item?: string;
  category?: string;
  tab?: string;
  current?: number;
  total?: number;
  media?: string;
  outcome?: string;
  count?: number;
  file?: string;
  bytes?: number;
  seconds?: number;
};
export function totals(job: Job) {
  return [
    [job.saved, 'saved'],
    [job.library, 'already in library'],
    [job.pending, 'already queued'],
    [job.ignored, 'ignored'],
    [job.added, 'queued'],
    [job.issues, job.issues === '1' ? 'issue' : 'issues'],
    [job.miss, job.miss === '1' ? 'failed attempt' : 'failed attempts'],
    [job.retry, job.retry === '1' ? 'retry' : 'retries'],
    [job.scanned, 'URLs checked'],
    [job.embed, 'metadata steps'],
  ]
    .filter(([value]) => value)
    .map(pair => pair.join(' '))
    .join(' · ');
}
export function status(job: Job) {
  return job.status === 'completed' && (Number(job.miss) > 0 || Number(job.issues) > 0)
    ? 'review'
    : job.status;
}
export function elapsed(job: Job, now = Number(job.updated)) {
  const until = ['active', 'waiting', 'stopping'].includes(job.status) ? now : Number(job.updated);
  const seconds = Math.max(0, Math.floor(until) - Number(job.started));
  return [
    Math.floor(seconds / 3600) + 'h',
    Math.floor((seconds % 3600) / 60) + 'm',
    (seconds % 60) + 's',
  ]
    .filter((_, i) => i === 2 || seconds >= (i === 0 ? 3600 : 60))
    .join(' ');
}
export function logLines(job: Job, events: Entry[]) {
  return [
    job.title + ' · ' + job.id + ' · ' + status(job),
    totals(job),
    events.length + ' exported events (UTC, oldest first)',
    ...events.map(e => new Date(e.at * 1000).toISOString() + ' ' + e.stage + ' ' + e.text),
  ].join('\n');
}

export const warnings = [
  'failed',
  'scan_backoff',
  'scan_aborted',
  'miss',
  'verify',
  'retry',
  'interrupted',
  'blocked',
  'issue',
  'invalid_cookie',
  'queue_error',
];
function matches(value: string, search: string) {
  return value.toLowerCase().includes(search.trim().toLowerCase());
}
export function matchesJob(job: Job, search: string) {
  return matches(
    [job.title, job.id, job.detail, job.result, job.last_issue, status(job), totals(job)].join(' '),
    search,
  );
}
export function filterEvents(events: Entry[], search: string, filter: string) {
  return events.filter(
    e =>
      matches(e.text + ' ' + e.stage, search) &&
      (filter === 'all' || (filter === 'issues' ? warnings.includes(e.stage) : filter === e.stage)),
  );
}

export function describe(job: Job) {
  if (['active', 'waiting', 'stopping', 'skipped', 'cancelled', 'failed'].includes(job.status))
    return job.detail;
  if (job.result) return job.result;
  if (job.added === '0' && job.scanned && !job.issues)
    return `Checked ${job.scanned} · Nothing new queued`;
  return totals(job) || (job.title === 'Index Backup' ? 'Index backup finished' : job.detail);
}

const nextSteps: Record<string, string> = {
  scan_backoff:
    'The provider asked us to slow down or a request timed out. The scan will retry automatically.',
  scan_aborted: 'The scan stopped after provider errors. Queued videos are safe. Try again later.',
  scan: 'Check whether the item belongs in the queue.',
  compress: 'Finish writing the ZIP archive.',
  fetch: 'Check the available formats and start downloading.',
  transfer: 'Index the metadata if the download succeeds.',
  index: 'Move the file into the library after indexing.',
  archive: 'Confirm the file was saved.',
  embedding: 'Finish embedding metadata.',
  manual: 'Check that this video is still pending.',
  export: 'Write this index to the backup.',
  processed: 'Finish this batch of records.',
  exported: 'Check the remaining indexes, then compress the exported records.',
  backup: 'Finish the backup job.',
  queued: 'Finish the queue check.',
  start: 'Waiting for the first progress update.',
  resume: 'Waiting for progress on the next attempt.',
  retry: 'Waiting for the worker to retry.',
  blocked: 'Check YouTube sign-in before the next window.',
  gone: 'Refresh Downloads to check the current queue.',
  invalid_cookie: 'Update the YouTube cookies in Settings.',
  queue_error: 'Check the queue before submitting the failed items again.',
  interrupted: 'Check what finished before restarting the job.',
  verify: 'Check the verification notice in Downloads.',
  failed: 'Expand the last step and check the worker log for this run ID.',
  miss: 'Check Downloads for the failed video and its retry options.',
  issue: 'Review the affected items before refreshing their metadata again.',
};

export function guidance(job: Job, events: Entry[]) {
  const last = events.at(-1);
  if (!last) return '';
  const state = status(job);
  if (state === 'active' && job.video && last.stage === 'scan')
    return 'Checking videos in this source before adding new items to the queue.';
  if (state === 'review' || state === 'failed') {
    const issue = events.findLast(
      e => warnings.includes(e.stage) && e.stage !== 'failed' && e.stage !== 'retry',
    );
    return nextSteps[issue?.stage || last.stage] || 'Review the recorded issues below.';
  }
  if (state === 'completed') {
    if (job.result) return 'This ZIP contains index data. Video files stay in the library.';
    if (job.added === '0' && job.scanned) {
      if (Number(job.library) === Number(job.scanned))
        return 'All checked videos were already in your library.';
      if (!events.some(e => e.outcome)) return 'This run did not record why each item was skipped.';
      return 'Nothing was added to the download queue. Expand a check for details.';
    }
    if (Number(job.added) > 0) return 'Open Downloads to see which items are still queued.';
    if (job.title === 'Index Backup') return 'This run did not record the index names or ZIP size.';
    return '';
  }
  if (
    state === 'active' &&
    ['scanned', 'pacing'].includes(last.stage) &&
    last.total &&
    last.current
  )
    return last.current < last.total
      ? `Next check · ${last.current + 1} of ${last.total}`
      : 'Next · Report the final queue count.';
  return nextSteps[last.stage] || '';
}

export type Step = {
  entries: Entry[];
  name: string;
  result: string;
  item?: string;
  current?: number;
  total?: number;
  problem: boolean;
};
function progress(e: Entry) {
  const match = e.text.match(/ · (\d+)\/(\d+)$/);
  return {
    current: e.current ?? (match ? Number(match[1]) : undefined),
    total: e.total ?? (match ? Number(match[2]) : undefined),
  };
}
function identifier(e: Entry) {
  return (
    e.item || e.text.split(' · ').find(x => /^(?:[\w-]{11}|UC[\w-]{22}|PL[\w-]{10,40})$/.test(x))
  );
}

export function timeline(events: Entry[]) {
  const steps: Step[] = [];
  let batch = 0;
  for (const e of events) {
    const prev = steps.at(-1);
    const tail = prev?.entries.at(-1);
    const { current, total } = progress(e);
    if (
      e.stage === 'pacing' &&
      e.seconds &&
      prev &&
      tail?.stage === 'scanned' &&
      current === prev.current
    ) {
      prev.entries.push(e);
      prev.result += ' · ' + e.seconds + 's scheduled pause';
      continue;
    }
    const item = identifier(e);
    const index = ['export', 'processed', 'exported'].includes(e.stage);
    const paired =
      prev &&
      tail &&
      ((e.stage === 'scanned' &&
        tail.stage === 'scan' &&
        item === prev.item &&
        current === prev.current) ||
        (e.stage === 'embed' &&
          tail.stage === 'embedding' &&
          item === prev.item &&
          current === prev.current) ||
        (index &&
          e.stage !== 'export' &&
          ['processed', 'export'].includes(tail.stage) &&
          tail.category === e.category &&
          (tail.stage === 'export' ||
            e.stage === 'exported' ||
            (total === prev.total && Number(current) > Number(prev.current)))));
    const step: Step = paired ? prev : { entries: [], name: '', result: '', item, problem: false };
    if (!paired) steps.push(step);
    step.entries.push(e);
    step.problem ||= warnings.includes(e.stage);
    step.current = current;
    step.total = total;
    const count = total ? `${current?.toLocaleString()} / ${total.toLocaleString()}` : '';
    if (index) {
      if (!paired) step.name = e.category || 'Record batch ' + ++batch;
      step.result =
        e.stage === 'exported'
          ? `${e.count?.toLocaleString()} records exported`
          : count
            ? count + ' records'
            : 'Export started';
    } else if (e.stage === 'absent') {
      step.name = e.category || 'Index';
      step.result = 'Skipped · No index yet';
    } else if (e.stage === 'scan' || e.stage === 'scanned') {
      const tab = e.tab || step.entries[0]?.tab;
      step.name =
        (tab && item ? tab + ' · ' + item : '') ||
        e.media ||
        (item?.length === 11
          ? current
            ? 'Video ' + current + ' · Title unavailable'
            : 'Video title unavailable'
          : item || 'Check ' + (current || ''));
      step.result =
        e.stage === 'scan'
          ? 'Check started'
          : e.outcome
            ? (e.count ? e.count + ' · ' : '') + e.outcome
            : 'Checked · Reason unavailable';
    } else if (e.stage === 'backup') {
      step.name = e.file || 'ZIP archive';
      step.result =
        e.count +
        ' parts' +
        (e.bytes !== undefined ? ' · ' + (e.bytes / 1048576).toFixed(1) + ' MiB' : '');
    } else if (e.stage === 'queued') {
      step.name = 'Download queue';
      step.result = (e.text.split(' · ')[1] ?? '') + ' added';
    } else if (e.media) {
      step.name = e.media;
      step.result = e.text
        .replace(' · ' + e.media, '')
        .split(' · ')
        .filter(part => part !== item)
        .join(' · ');
    } else {
      step.name = count ? e.text.slice(0, e.text.lastIndexOf(' · ')) : e.text;
      step.result = count;
    }
  }
  return steps;
}
