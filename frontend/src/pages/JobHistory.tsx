import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import useIsAdmin from '../functions/useIsAdmin';
import ScrollToTopOnNavigate from '../components/ScrollToTop';
import APIClient from '../functions/APIClient';
import {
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
function Timing({ job, now }: { job: Job; now: number }) {
  return (
    <span>
      <span className={'cv-job-state ' + status(job)}>{status(job)}</span>
      {job.percent !== '' && (
        <span>
          {' '}
          {job.percent}%{' '}
          <progress aria-label="Step progress" value={Number(job.percent)} max={100} />
        </span>
      )}
      <small>
        {date(job.started)} · {elapsed(job, now)}
      </small>
    </span>
  );
}
function Detail({ job, events, now }: { job: Job; events: Entry[]; now: number }) {
  const [search, setSearch] = useState('');
  const [filter, setFilter] = useState('all');
  const [limit, setLimit] = useState(100);
  const shown = filterEvents(events, search, filter);
  const hidden = Number(job.event_count || 0) - events.length;
  const stages = new Map(events.map(e => [e.stage, e.text.split(' · ')[0]]));
  return (
    <>
      <h2>{job.title}</h2>
      <small>Run {job.id}</small>
      <Timing job={job} now={now} />
      <p>
        {job.detail} · Updated {date(job.updated)}
      </p>
      {totals(job) && <p>{totals(job)}</p>}
      {job.last_issue && job.last_issue !== job.detail && (
        <p className="review">Last issue · {job.last_issue}</p>
      )}
      <div className="cv-job-tools">
        <input
          type="search"
          aria-label="Search this log"
          placeholder="Search steps or video ID"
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
            .sort()
            .map(s => (
              <option key={s} value={s}>
                {stages.get(s) || s}
              </option>
            ))}
        </select>
        <button disabled={!shown.length} onClick={() => save(job, shown)}>
          Save filtered log
        </button>
      </div>
      <small>
        {Math.min(limit, shown.length)} shown · {shown.length} of {events.length} events match ·
        Newest first
        {hidden > 0 && ' · ' + hidden + ' older events expired'}
      </small>
      {!shown.length && <p>{events.length ? 'No matching steps.' : 'No steps recorded.'}</p>}
      <ol className="cv-job-events">
        {shown
          .slice(-limit)
          .reverse()
          .map((e, i) => (
            <li key={events.length - i} className={warnings.includes(e.stage) ? 'review' : ''}>
              <time>{date(e.at)}</time>
              {e.text}
            </li>
          ))}
      </ol>
      {limit < shown.length && (
        <button onClick={() => setLimit(limit + 100)}>Show older steps</button>
      )}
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
    <div className="boxed-content">
      <title>ChannelVault | Jobs</title>
      <ScrollToTopOnNavigate />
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
  const jobs = current?.jobs || [];
  const job = jobs.find(j => j.id === selected);
  const filtered = jobs.filter(j => matchesJob(j, search));
  const visible = filtered.filter(j => filter === 'all' || status(j) === filter);
  return (
    <section className="cv-jobs" aria-label="Job history">
      <div className="cv-job-tools">
        {selected ? <Link to={Routes.Jobs}>Back to jobs</Link> : <h1>Jobs</h1>}
        {current && (
          <small>
            {live ? 'Updates every 10s' : 'Paused'} ·{' '}
            {new Date(current.now * 1000).toLocaleTimeString()}
          </small>
        )}
        <button onClick={() => setLive(!live)}>{live ? 'Pause updates' : 'Resume updates'}</button>
      </div>
      {error && (
        <p role="alert">Could not refresh job history. Displayed entries may be out of date.</p>
      )}
      {!current ? (
        !error && <p>Loading jobs…</p>
      ) : selected ? (
        job ? (
          <Detail key={job.id} job={job} events={current.events} now={current.now} />
        ) : (
          <p>This job is no longer in recent history.</p>
        )
      ) : (
        <>
          <div className="cv-job-tools">
            <input
              type="search"
              aria-label="Search jobs"
              placeholder="Name, run ID, status or last issue"
              value={search}
              onChange={e => setSearch(e.target.value)}
            />
            {Array.from(
              new Set([
                'all',
                'active',
                'waiting',
                'review',
                'failed',
                'completed',
                ...jobs.map(status),
                filter,
              ]),
            ).map(s => (
              <button key={s} aria-pressed={filter === s} onClick={() => setFilter(s)}>
                {s} {s === 'all' ? filtered.length : filtered.filter(j => status(j) === s).length}
              </button>
            ))}
          </div>
          <small>Latest 200 jobs · Up to 7 days · Select a run to search its log</small>
          {!visible.length && <p>{jobs.length ? 'No matching jobs.' : 'No jobs recorded yet.'}</p>}
          <div className="cv-job-list">
            {visible.map(j => (
              <button className="cv-job-row" key={j.id} onClick={() => setParams({ job: j.id })}>
                <span>
                  <strong>{j.title}</strong> · #{j.id.slice(0, 8)}
                  <small>{j.detail}</small>
                  {j.last_issue && j.last_issue !== j.detail && (
                    <small className="review">{j.last_issue}</small>
                  )}
                  {totals(j)}
                </span>
                <Timing job={j} now={current.now} />
              </button>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
