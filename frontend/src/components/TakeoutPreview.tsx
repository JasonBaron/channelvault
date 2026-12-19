import { useState } from 'react';
import { classify, readExport } from '../functions/takeout';
import './TakeoutPreview.css';

type Report = ReturnType<typeof classify>;
function Result({ report: r }: { report: Report }) {
  const [filter, setFilter] = useState('');
  const [page, setPage] = useState(0);
  const shown = filter ? r.rows.filter(row => row.status === filter) : r.rows;
  return (
    <section>
      <h3>{r.name}</h3>
      <p>
        {r.rows.length.toLocaleString()} {r.history ? 'unique videos' : 'playlist positions'} ·{' '}
        {r.repeated.toLocaleString()} {r.history ? 'repeat plays' : 'repeated entries'} ·{' '}
        {r.skipped.toLocaleString()} skipped
      </p>
      <div className="cv-counts">
        {Object.entries(r.counts).map(([key, count]) => (
          <div key={key}>
            <b>
              {key === 'Saved'
                ? 'In library · Unwatched'
                : key === 'Missing'
                  ? 'Outside library and queue'
                  : key === 'Watched'
                    ? 'Already marked watched'
                    : key}
            </b>
            <span>{count.toLocaleString()}</span>
          </div>
        ))}
      </div>
      <details>
        <summary>Review individual videos</summary>
        <div className="cv-pills">
          {['', ...Object.keys(r.counts)].map(key => (
            <button
              key={key}
              type="button"
              aria-pressed={filter === key}
              onClick={() => {
                setFilter(key);
                setPage(0);
              }}
            >
              {key === 'Missing' ? 'Outside library' : key || 'All'}{' '}
              {(key ? r.counts[key] : r.rows.length).toLocaleString()}
            </button>
          ))}
        </div>
        {shown.slice(page * 20, page * 20 + 20).map(row => (
          <div className="cv-match" key={row.position}>
            <div>
              <b>
                {r.history ? '' : row.position + '. '}
                {row.title || row.id}
              </b>
              <small>
                {row.title ? row.id + ' · ' : ''}
                {row.date ? row.date.slice(0, 10) : ''}
                {row.count > 1 ? ' · ' + row.count + ' plays' : ''}
              </small>
            </div>
            <strong>{row.status === 'Missing' ? 'Outside library' : row.status}</strong>
          </div>
        ))}
        {shown.length > 20 && (
          <div className="cv-pills">
            <button type="button" disabled={!page} onClick={() => setPage(page - 1)}>
              Previous
            </button>
            Page {page + 1} of {Math.ceil(shown.length / 20)}
            <button
              type="button"
              disabled={(page + 1) * 20 >= shown.length}
              onClick={() => setPage(page + 1)}
            >
              Next
            </button>
          </div>
        )}
      </details>
    </section>
  );
}
export default function TakeoutPreview({ load }: { load: () => Promise<Record<string, string>> }) {
  const [reports, setReports] = useState<Report[]>([]),
    [errors, setErrors] = useState<string[]>([]),
    [busy, setBusy] = useState(false);
  const [batch, setBatch] = useState(0);
  function clear() {
    setReports([]);
    setErrors([]);
    setBatch(n => n + 1);
  }
  async function compare(files: File[]) {
    if (!files.length) return;
    clear();
    setBusy(true);
    try {
      if (files.reduce((n, f) => n + f.size, 0) > 100 * 1024 * 1024)
        throw Error('Select fewer than 100 MiB at once.');
      const states = await load();
      const results: Report[] = [],
        issues: string[] = [];
      for (const file of files) {
        try {
          results.push(classify(readExport(file.name, await file.text()), states));
        } catch (err) {
          issues.push(
            file.name +
              ' · ' +
              (err instanceof Error && !(err instanceof SyntaxError)
                ? err.message
                : 'Could not read this export.'),
          );
        }
      }
      setReports(results);
      setErrors(issues);
    } catch (e) {
      setErrors([e instanceof Error ? e.message : 'Library unavailable. Try again.']);
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="settings-group cv-takeout">
      <p>
        Choose watch-history.json, watch-history.html or playlist CSV files. Files stay in your
        browser. No changes are made.
      </p>
      <div className="cv-pills">
        <label>
          Choose exports
          <input
            type="file"
            accept=".json,.csv,.html,.htm"
            multiple
            disabled={busy}
            onChange={e => {
              const files = Array.from(e.currentTarget.files || []);
              e.currentTarget.value = '';
              void compare(files);
            }}
          />
        </label>
        {(reports.length > 0 || errors.length > 0) && (
          <button type="button" onClick={clear}>
            Clear preview
          </button>
        )}
      </div>
      {busy && <p role="status">Comparing with your library…</p>}
      {errors.map((s, i) => (
        <p role="alert" key={i}>
          {s}
        </p>
      ))}
      {reports.map((r, i) => (
        <Result key={batch + '-' + i} report={r} />
      ))}
    </div>
  );
}
