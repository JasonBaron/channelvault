export type Job = {
  id: string;
  title: string;
  status: string;
  detail: string;
  started: string;
  updated: string;
  percent: string;
  event_count?: string;
  last_issue?: string;
  issues?: string;
  added?: string;
  saved?: string;
  miss?: string;
  scanned?: string;
  embed?: string;
  retry?: string;
};
export type Entry = { at: number; stage: string; text: string };
export function totals(job: Job) {
  return [
    [job.saved, 'saved'],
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
    [job.title, job.id, job.detail, job.last_issue, status(job), totals(job)].join(' '),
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
