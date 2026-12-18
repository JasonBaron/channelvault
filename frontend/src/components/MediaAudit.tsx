import { useEffect, useState } from 'react';
import APIClient from '../functions/APIClient';
import humanFileSize from '../functions/humanFileSize';
import './MediaTools.css';

type Report = {
  files: number;
  size: number;
  linked: number;
  skipped: number;
  groups: number;
  extra: number;
  bytes: number;
  largest: { path: string; size: number; sample?: number; compressed?: number }[];
  examples: { paths: string[]; copies: number; size: number }[];
};
type Snapshot = {
  status: 'idle' | 'queued' | 'running' | 'complete' | 'failed' | 'interrupted';
  time?: number;
  report?: Report;
};
const endpoint = '/api/stats/media-audit/';
function Results({ report, si }: { report: Report; si: boolean }) {
  const size = (n: number) => humanFileSize(n, si);
  return (
    <>
      <div className="cv-audit-grid">
        <div>
          <small>Library files</small>
          <strong>{report.files.toLocaleString()}</strong>
        </div>
        <div>
          <small>Media size</small>
          <strong>{size(report.size)}</strong>
        </div>
        <div>
          <small>Extra copies</small>
          <strong>{report.extra.toLocaleString()}</strong>
        </div>
        <div>
          <small>Duplicate data</small>
          <strong>{size(report.bytes)}</strong>
        </div>
      </div>
      <p>
        {report.groups
          ? report.groups.toLocaleString() +
            ' groups of exact duplicates. Physical space recovered would depend on your filesystem.'
          : 'No byte-for-byte duplicates found among scanned files.'}{' '}
        Hard-linked files excluded from comparison: {report.linked}. Skipped: {report.skipped}.
      </p>
      {report.groups > 0 && (
        <details>
          <summary>Review matching files</summary>
          <p>
            Showing up to 20 groups and 5 paths per group. Removing files manually can break library
            entries.
          </p>
          {report.examples.map(g => (
            <div className="cv-audit-row" key={g.paths[0]}>
              <strong>
                {g.copies} copies · {size(g.size)} each
              </strong>
              {g.paths.map(path => (
                <code key={path}>{path}</code>
              ))}
            </div>
          ))}
        </details>
      )}
      {report.largest.length > 0 && (
        <details>
          <summary>Largest files and lossless compression test</summary>
          <p>
            We tested up to 3 MiB from each of the five largest files with zlib. These results
            describe only the samples. Compressing an archive can prevent direct playback.
          </p>
          {report.largest.map(f => {
            const change =
              f.sample && f.compressed !== undefined
                ? (100 * (f.sample - f.compressed)) / f.sample
                : null;
            return (
              <div key={f.path} className="cv-audit-row">
                <strong>{size(f.size)}</strong> ·{' '}
                {change === null
                  ? 'Sample unavailable'
                  : Math.abs(change) < 0.05
                    ? 'Sample size unchanged'
                    : 'Sample ' +
                      Math.abs(change).toFixed(1) +
                      '% ' +
                      (change > 0 ? 'smaller' : 'larger')}
                <code>{f.path}</code>
              </div>
            );
          })}
        </details>
      )}
    </>
  );
}

export default function MediaAudit({ si }: { si: boolean }) {
  const [data, setData] = useState<Snapshot>();
  const [failed, setFailed] = useState(false);
  const [starting, setStarting] = useState(false);
  const [reload, setReload] = useState(0);
  const active = data?.status === 'queued' || data?.status === 'running';
  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    async function read() {
      try {
        const r = await APIClient<Snapshot>(endpoint, {
          signal: controller.signal,
          cache: 'no-store',
        });
        if (controller.signal.aborted) return;
        if (r.status !== 200 || !r.data) throw new Error();
        setData(r.data);
        setFailed(false);
        if (r.data.status === 'queued' || r.data.status === 'running')
          timer = setTimeout(read, 5000);
      } catch {
        if (!controller.signal.aborted) setFailed(true);
      }
    }
    void read();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [reload]);
  async function start() {
    setStarting(true);
    try {
      const r = await APIClient<Snapshot>(endpoint, { method: 'POST' });
      if (r.status !== 202 || !r.data) throw new Error();
      setData(r.data);
      setReload(n => n + 1);
    } catch {
      setFailed(true);
    } finally {
      setStarting(false);
    }
  }
  return (
    <section className="dash-card cv-audit">
      <div className="dash-head">
        <h2>Storage analysis</h2>
        {failed ? (
          <button type="button" onClick={() => setReload(n => n + 1)}>
            Check status
          </button>
        ) : (
          <button type="button" onClick={start} disabled={!data || active || starting}>
            {starting
              ? 'Starting…'
              : active
                ? 'Scanning…'
                : data?.report
                  ? 'Scan again'
                  : 'Scan library'}
          </button>
        )}
      </div>
      <p>
        Compare MP4 files by size and SHA-256. Scanning can use disk bandwidth. No media files are
        changed.
      </p>
      {failed ? (
        <p role="alert">Couldn’t reach the scanner. Check the status before retrying.</p>
      ) : active ? (
        <p role="status">
          {data?.status === 'queued' ? 'Waiting for a worker.' : 'Comparing library files.'} You can
          leave this page.
        </p>
      ) : data?.status === 'interrupted' || data?.status === 'failed' ? (
        <p role="alert">Scan {data.status}. Check your worker and media mount, then retry.</p>
      ) : null}
      {data?.report && (
        <>
          <small>Scanned {new Date((data.time ?? 0) * 1000).toLocaleString()}</small>
          <Results report={data.report} si={si} />
        </>
      )}
    </section>
  );
}
