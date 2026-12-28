import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import APIClient from '../functions/APIClient';
import Routes from '../configuration/routes/RouteList';
import WatchedCheckBox, { Eye } from './WatchedCheckBox';
import useBatch from './useBatch';
import './ChannelCoverage.css';

const labels = {
  saved: 'Saved',
  queued: 'Queued',
  unqueued: 'Not queued',
  error: 'Needs attention',
  missing_file: 'Missing file',
  ignored: 'Ignored',
  excluded: 'Excluded',
  unverified: 'Unverified',
};
type State = keyof typeof labels;
type Report = {
  job: string | null;
  running: boolean;
  failed: boolean;
  snapshot: null | {
    checked: string;
    counts: Partial<Record<State, number>>;
    total: number;
    percent: number | null;
    issues: string[];
    matches: number;
    rows: { id: string; title: string; state: State; watched?: boolean; tab: string }[];
  };
};

export default function ChannelCoverage({ channelId }: { channelId: string }) {
  const url = '/api/channel/' + channelId + '/inventory/';
  const [report, setReport] = useState<Report>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [revision, refresh] = useState(0);
  const [filter, setFilter] = useState('');
  const [page, setPage] = useState(1);
  const snapshot = report?.snapshot;
  const [requested, setRequested] = useState<Record<string, string>>({});
  const [selected, select] = useState<{ id: string; title: string; state: State }>();
  const [submitting, submit] = useState(false);
  const [issue, setIssue] = useState('');
  async function add(ids: string[], mode: 'selected' | 'now' | 'queue') {
    const path =
      url +
      'missing/' +
      (mode === 'selected' ? '' : ids[0] + '/') +
      '?mode=' +
      mode +
      '&state=' +
      filter +
      '&page=' +
      page;
    const result = await APIClient<{ task_id: string }>(path, { method: 'POST', body: { ids } });
    const job = result.data?.task_id;
    if (result.status !== 202 || !job) throw Error();
    setRequested(prev => ({ ...prev, ...Object.fromEntries(ids.map(id => [id, job])) }));
    return result;
  }
  async function choose(mode: 'now' | 'queue') {
    if (!selected || submitting) return;
    submit(true);
    try {
      await add([selected.id], mode);
      select(undefined);
    } catch {
      setIssue('Could not verify the request. Check Downloads before retrying.');
    } finally {
      submit(false);
    }
  }
  const rows = (snapshot?.rows ?? []).filter(
    row => row.state === 'unqueued' && !requested[row.id] && !busy,
  );
  const batch = useBatch(
    'inventory',
    rows,
    [{ name: 'Add to queue', run: ids => add(ids, 'selected') }],
    () => {},
  );

  useEffect(() => {
    let cancelled = false;
    let timer: number | undefined;
    async function load() {
      try {
        const result = await APIClient<Report>(url + '?watch=1&page=' + page + '&state=' + filter, {
          cache: 'no-store',
        });
        if (cancelled) return;
        if (result.status !== 200 || !result.data) throw Error();
        setReport(result.data);
        setError('');
        if (result.data.running) timer = window.setTimeout(load, 4000);
      } catch {
        if (!cancelled) setError('Could not load inventory.');
      } finally {
        if (!cancelled) setBusy(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [url, revision, page, filter]);

  async function scan() {
    setBusy(true);
    try {
      const result = await APIClient<{ job: string }>(url, { method: 'POST' });
      if (result.status !== 202 || !result.data?.job) throw Error();
      setReport({ job: result.data.job, running: true, failed: false, snapshot: snapshot ?? null });
      setFilter('');
      setPage(1);
      refresh(x => x + 1);
    } catch {
      setError('Could not confirm the scan. Check Jobs before retrying.');
      setBusy(false);
    }
  }

  return (
    <section className="cv-coverage" aria-label="Channel inventory">
      <div className="cv-coverage-head">
        <div>
          <strong>Download coverage</strong>
          {snapshot && (
            <span>
              {' '}
              · {snapshot.issues.length > 0 ? 'Partial scan · ' : ''}
              {snapshot.percent !== null && <b>{snapshot.percent}% · </b>}
              {snapshot.counts.saved ?? 0} of {snapshot.total} listed{' '}
              {snapshot.total === 1 ? 'upload' : 'uploads'} saved
            </span>
          )}
          <small>
            {snapshot ? 'Checked ' + new Date(snapshot.checked).toLocaleString() + ' · ' : ''}
            Checks videos, Shorts and streams without adding downloads.
          </small>
        </div>
        <div className="cv-coverage-actions">
          {report?.job && (
            <Link to={Routes.Jobs + '?job=' + encodeURIComponent(report.job)}>View job log</Link>
          )}
          {error ? (
            <button type="button" onClick={() => refresh(x => x + 1)}>
              Retry
            </button>
          ) : (
            <button type="button" disabled={!report || busy || report.running} onClick={scan}>
              {report?.running ? 'Scanning…' : snapshot ? 'Rescan inventory' : 'Scan inventory'}
            </button>
          )}
        </div>
      </div>
      {error && <p role="alert">{error}</p>}
      {report?.failed && (
        <p role="alert">The last scan failed. {snapshot && 'Showing the previous inventory.'}</p>
      )}
      {snapshot && (
        <>
          {snapshot.percent !== null && (
            <progress
              aria-label="Saved uploads"
              value={snapshot.counts.saved ?? 0}
              max={snapshot.total}
            />
          )}
          {snapshot.issues.map(issue => (
            <small key={issue}>{issue}</small>
          ))}
          <details>
            <summary>
              View inventory · {snapshot.counts.queued ?? 0} queued ·{' '}
              {snapshot.counts.unqueued ?? 0} not queued · {snapshot.counts.missing_file ?? 0}{' '}
              {snapshot.counts.missing_file === 1 ? 'missing file' : 'missing files'}
            </summary>
            <div className="cv-coverage-actions" aria-label="Filter uploads">
              {['', ...Object.keys(labels)].map(state => (
                <button
                  type="button"
                  key={state}
                  aria-pressed={filter === state}
                  disabled={busy}
                  onClick={() => {
                    if (filter !== state || page !== 1) {
                      setBusy(true);
                      setFilter(state);
                      setPage(1);
                    }
                  }}
                >
                  {state ? labels[state as State] : 'All'}{' '}
                  {state ? (snapshot.counts[state as State] ?? 0) : snapshot.total}
                </button>
              ))}
            </div>
            {batch.bar}
            {selected && (
              <dialog
                className="cv-confirm"
                aria-label="Download options"
                ref={el => {
                  if (el && !el.open) el.showModal();
                }}
                onCancel={e => {
                  e.preventDefault();
                  if (!submitting) select(undefined);
                }}
              >
                <h2>{selected.title}</h2>
                <p>Download now runs outside the schedule after the current transfer.</p>
                {issue && <p role="alert">{issue}</p>}
                <div className="cv-actions">
                  <button disabled={submitting} onClick={() => choose('now')}>
                    Download now
                  </button>
                  {selected.state === 'unqueued' && (
                    <button disabled={submitting} onClick={() => choose('queue')}>
                      Add to queue
                    </button>
                  )}
                  <button disabled={submitting} onClick={() => select(undefined)}>
                    Cancel
                  </button>
                </div>
              </dialog>
            )}
            {snapshot.rows.map(row => (
              <div className="cv-coverage-row" key={row.id}>
                {batch.pick(row.id)}
                {row.state === 'saved' && row.watched !== undefined && (
                  <WatchedCheckBox
                    id={row.id}
                    title={row.title}
                    watched={row.watched}
                    onDone={() => refresh(x => x + 1)}
                  />
                )}
                {requested[row.id] ? (
                  <Link to={Routes.Jobs + '?job=' + requested[row.id]}>View request</Link>
                ) : (
                  ['unqueued', 'queued'].includes(row.state) && (
                    <button
                      type="button"
                      disabled={busy}
                      className="cv-eye"
                      title="Download options"
                      aria-label={'Download options · ' + row.title}
                      onClick={() => {
                        setIssue('');
                        select(row);
                      }}
                    >
                      <Eye watched={false} />
                    </button>
                  )
                )}
                <a
                  target="_blank"
                  rel="noopener noreferrer"
                  href={'https://www.youtube.com/watch?v=' + encodeURIComponent(row.id)}
                >
                  {row.title}
                </a>
                <span>
                  {{ videos: 'Video', shorts: 'Short', streams: 'Stream' }[row.tab]} ·{' '}
                  {labels[row.state]}
                </span>
              </div>
            ))}
            {!snapshot.rows.length && <p>No uploads in this group.</p>}
            {(page > 1 || snapshot.matches > 25) && (
              <div className="cv-coverage-actions">
                <button
                  type="button"
                  disabled={busy || page === 1}
                  onClick={() => {
                    setBusy(true);
                    setPage(page - 1);
                  }}
                >
                  Previous
                </button>
                <span>
                  Page {page} of {Math.ceil(snapshot.matches / 25)}
                </span>
                <button
                  type="button"
                  disabled={busy || page * 25 >= snapshot.matches}
                  onClick={() => {
                    setBusy(true);
                    setPage(page + 1);
                  }}
                >
                  Next
                </button>
              </div>
            )}
          </details>
        </>
      )}
    </section>
  );
}
