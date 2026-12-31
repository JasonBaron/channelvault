import JobChart from '../components/JobChart';
import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import useIsAdmin from '../functions/useIsAdmin';
import { JobActivity } from '../components/ActivityPanel';
import APIClient from '../functions/APIClient';
import {
  describe,
  guidance,
  timeline,
  elapsed,
  logLines,
  status,
  totals,
  matchesJob,
  filterEvents,
  warnings,
  type Entry,
  type Job,
} from '../functions/jobLog';
import './JobHistory.css';

type Snapshot = { jobs: Job[]; events: Entry[] };
const date = (seconds: string | number) => new Date(Number(seconds) * 1000).toLocaleString();
function save(job: Job, events: Entry[]) {
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([logLines(job, events)], { type: 'text/plain' }));
  link.download = 'channelvault-job-' + job.id + '.txt';
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
const clock = (at: number) => new Date(at * 1000).toLocaleTimeString();
function State({ job }: { job: Job }) {
  const value = status(job);
  return (
    <span className={'cv-job-state is-' + value}>
      {value === 'review' ? 'Needs review' : value}
    </span>
  );
}
function Detail({ job, events, now }: { job: Job; events: Entry[]; now: number }) {
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('all');
  const [raw, setRaw] = useState(false);
  const [limit, setLimit] = useState(100);
  const shown = filterEvents(events, search, filter);
  const hidden = Number(job.event_count || 0) - events.length;
  const stages = new Map(events.map(e => [e.stage, e.text.split(' · ')[0]]));
  const matches = new Set(shown);
  const positions = new Map(events.map((e, i) => [e, i]));
  const steps = timeline(events).filter(step => step.entries.some(e => matches.has(e)));
  const hint = guidance(job, events);
  const issues = filterEvents(events, '', 'issues').length;
  const rows = useRef<(HTMLDetailsElement | null)[]>([]);
  function expand(index: number) {
    const row = rows.current[index];
    if (!row) return;
    row.open = true;
    row.querySelector('summary')?.focus({ preventScroll: true });
    row.scrollIntoView({ block: 'nearest' });
  }
  const last = events.at(-1);
  const count = raw ? shown.length : steps.length;
  return (
    <>
      <div className="cv-job-tools">
        <h2>{job.title}</h2>
        <State job={job} />
      </div>
      <small>
        Started {date(job.started)} · {elapsed(job, now)}
      </small>
      <p className="cv-outcome" aria-live="polite">
        {describe(job)}
      </p>
      {job.status === 'active' && job.video && job.video_total && (
        <small aria-live="polite">
          {job.scan_mode} · Video {job.video} of {job.video_total}
        </small>
      )}
      {job.status === 'active' && Number(job.retry_at) > now && (
        <p className="review">
          Provider busy · Retrying in {Math.ceil(Number(job.retry_at) - now)}s
        </p>
      )}
      {job.status === 'active' && job.percent !== '' && (
        <progress aria-label="Current phase" value={Number(job.percent)} max={100} />
      )}
      {job.status !== 'completed' && totals(job) && describe(job) !== totals(job) && (
        <small>{totals(job)}</small>
      )}
      {job.last_issue && <p className="review">Last issue · {job.last_issue}</p>}
      {hint && (
        <p className="cv-hint">
          {hint}{' '}
          {job.added !== undefined || job.miss || last?.stage === 'blocked' ? (
            <Link to={Routes.Downloads}>Downloads</Link>
          ) : job.result ? (
            <Link to={Routes.SettingsActions}>Backups</Link>
          ) : null}
        </p>
      )}
      {!raw && steps.length > 1 && (
        <JobChart steps={steps.slice(-limit)} started={Number(job.started)} select={expand} />
      )}
      <div className="cv-job-tools cv-modes">
        <button
          aria-pressed={!raw && filter !== 'issues'}
          onClick={() => {
            setRaw(false);
            setFilter('all');
          }}
        >
          Steps
        </button>
        <button
          aria-pressed={filter === 'issues'}
          onClick={() => {
            setRaw(false);
            setFilter('issues');
          }}
        >
          Issues & retries ({issues})
        </button>
        <button
          aria-pressed={raw}
          onClick={() => {
            setRaw(true);
            setFilter('all');
          }}
        >
          Event log ({events.length})
        </button>
      </div>
      <div className="cv-job-tools">
        <input
          type="search"
          aria-label="Search this log"
          placeholder="Search titles, steps or IDs"
          value={search}
          onChange={e => {
            setLimit(100);
            setSearch(e.target.value);
          }}
        />
        <select
          aria-label="Filter steps"
          value={filter}
          onChange={e => {
            setLimit(100);
            setFilter(e.target.value);
          }}
        >
          <option value="all">All steps</option>
          <option value="issues">Issues and retries</option>
          {[...new Set([...stages.keys(), filter])]
            .filter(s => s !== 'all' && s !== 'issues')
            .sort((a, b) => (stages.get(a) || a).localeCompare(stages.get(b) || b))
            .map(s => (
              <option key={s} value={s}>
                {stages.get(s) || s}
              </option>
            ))}
        </select>
        <button disabled={!shown.length} onClick={() => save(job, shown)}>
          Save log
        </button>
      </div>
      {hidden > 0 && <small>{hidden} older events expired. Only retained steps are shown.</small>}
      {!shown.length && <p>{events.length ? 'No matches.' : 'Waiting for the first step.'}</p>}
      {count > limit && (
        <button onClick={() => setLimit(limit + 100)}>
          Show earlier {raw ? 'events' : 'steps'} ({count - limit})
        </button>
      )}
      {raw ? (
        <ol className="cv-job-events" aria-label="Events, newest first">
          {shown
            .slice(-limit)
            .reverse()
            .map((e, i) => (
              <li key={shown.length - i} className={warnings.includes(e.stage) ? 'review' : ''}>
                <time title={date(e.at)}>{clock(e.at)}</time> {e.text}
              </li>
            ))}
        </ol>
      ) : (
        <div className="cv-timeline">
          {steps.length > 0 && (
            <small>{steps.length} steps · Time from start · Expand for events</small>
          )}
          {steps.slice(-limit).map((step, i) => {
            const first = step.entries[0];
            const end = step.entries.at(-1)!;
            const next = events[positions.get(end)! + 1];
            const active = !next && job.status === 'active';
            const start = Math.max(0, first.at - Number(job.started));
            const issue = step.problem;
            const video = step.item && /^[a-zA-Z0-9_-]{11}$/.test(step.item) ? step.item : null;
            return (
              <details
                ref={el => {
                  rows.current[i] = el;
                }}
                key={positions.get(first)! + ':' + first.at}
                className={issue ? 'review' : active ? 'current' : ''}
              >
                <summary>
                  <span className="cv-indicator" aria-hidden="true">
                    {issue ? '!' : active ? '●' : '·'}
                  </span>
                  <span>
                    <strong>{step.name}</strong>
                    {step.result && <small>{step.result}</small>}
                  </span>
                  <time title={date(first.at)}>{active ? 'Now' : '+' + start + 's'}</time>
                </summary>
                <div className="cv-step-data">
                  {video &&
                    (step.entries.some(e => e.outcome === 'Already in library') ||
                      end.stage === 'saved') && (
                      <Link to={Routes.Video(video)}>Open in library</Link>
                    )}
                  {step.entries.map((e, i) => (
                    <div key={i}>
                      <time>{clock(e.at)}</time> {e.text}
                    </div>
                  ))}
                </div>
              </details>
            );
          })}
        </div>
      )}
      <small className="cv-run-id">
        Run {job.id} · Updated {date(job.updated)}
      </small>
    </>
  );
}
export default function JobHistory() {
  const admin = useIsAdmin();
  if (!admin)
    return (
      <div className="boxed-content">
        <p>Job history is available to administrators.</p>
      </div>
    );
  return (
    <div className="boxed-content cv-job-page">
      <title>ChannelVault | Jobs</title>

      <Jobs />
    </div>
  );
}

function Jobs() {
  const [params, setParams] = useSearchParams();
  const selected = params.get('job') || '';
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('all');
  const [live, setLive] = useState(true);
  const [snapshot, setSnapshot] = useState<Snapshot & { id: string; now: number }>();
  const [error, setError] = useState(false);
  const paused = !live && snapshot?.id === selected;
  useEffect(() => {
    if (paused) return;
    const controller = new AbortController();
    let timer: number | undefined;
    async function load() {
      try {
        const { data } = await APIClient<Snapshot>(
          '/api/task/history/?' + new URLSearchParams({ job: selected }),
          { signal: controller.signal },
        );
        if (!data || !Array.isArray(data.jobs) || !Array.isArray(data.events)) throw Error();
        if (!controller.signal.aborted) {
          setSnapshot({ ...data, id: selected, now: Date.now() / 1000 });
          setError(false);
        }
      } catch {
        if (!controller.signal.aborted) setError(true);
      }
      if (!controller.signal.aborted && live) timer = window.setTimeout(load, 10000);
    }
    void load();
    return () => {
      window.clearTimeout(timer);
      controller.abort();
    };
  }, [selected, live, paused]);
  const current = snapshot?.id === selected ? snapshot : undefined;
  const jobs = snapshot?.jobs || [];
  const job = jobs.find(j => j.id === selected);
  const filtered = jobs.filter(j => matchesJob(j, search));
  const visible = filtered.filter(j => filter === 'all' || status(j) === filter);
  const first = visible[0]?.id;
  useEffect(() => {
    if (!selected && first) setParams({ job: first }, { replace: true, preventScrollReset: true });
  }, [selected, first, setParams]);
  return (
    <section className="cv-jobs" aria-label="Job history">
      <div className="cv-job-tools">
        <h1>Jobs</h1>
        {snapshot && (
          <small>
            {live ? 'Every 10s' : 'Paused'} · {clock(snapshot.now)}
          </small>
        )}
        <button onClick={() => setLive(!live)}>{live ? 'Pause updates' : 'Resume updates'}</button>
      </div>
      {error && (
        <p role="alert">Could not refresh job history. Displayed entries may be out of date.</p>
      )}
      <div className="cv-job-tools cv-filters">
        <input
          type="search"
          aria-label="Search jobs"
          placeholder="Find a run or issue"
          value={search}
          onChange={e => setSearch(e.target.value)}
        />
        {[
          ...new Set([
            'all',
            'active',
            'waiting',
            'review',
            'failed',
            'completed',
            ...jobs.map(status),
            filter,
          ]),
        ].map(s => (
          <button key={s} aria-pressed={filter === s} onClick={() => setFilter(s)}>
            {s} {s === 'all' ? filtered.length : filtered.filter(j => status(j) === s).length}
          </button>
        ))}
      </div>
      <div className="cv-job-workspace">
        <div>
          <div className="cv-job-list" aria-label="Recent runs">
            {!visible.length && (
              <p>
                {!snapshot
                  ? 'Loading jobs…'
                  : jobs.length
                    ? 'No matching jobs.'
                    : 'No jobs recorded yet.'}
              </p>
            )}
            {visible.map(j => (
              <button
                key={j.id}
                className="cv-job-row"
                aria-pressed={selected === j.id}
                onClick={() =>
                  setParams({ job: j.id }, { replace: true, preventScrollReset: true })
                }
              >
                <span>
                  <strong>{j.title}</strong>
                  <State job={j} />
                </span>
                <small>{describe(j)}</small>
                <small>
                  {date(j.started)} · {elapsed(j, snapshot!.now)}
                </small>
              </button>
            ))}
          </div>
          <small>Latest 200 runs · Up to 7 days</small>
        </div>
        {selected && (
          <section key={selected} className="cv-job-panel" aria-label="Selected run">
            {!current ? (
              <p>{error ? 'Unable to load this run.' : 'Loading steps…'}</p>
            ) : !job ? (
              <p>
                No history for this run yet. The worker may still be starting, or the log may have
                expired.
              </p>
            ) : (
              <>
                {!paused && <JobActivity id={selected} />}
                <Detail job={job} events={current.events} now={current.now} />
              </>
            )}
          </section>
        )}
      </div>
    </section>
  );
}
