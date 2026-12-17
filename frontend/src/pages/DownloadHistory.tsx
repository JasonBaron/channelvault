import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import loadHistory, { outcomes, type Outcome, type Report } from '../api/loader/loadHistory';
import ActivityChart from '../components/ActivityChart';
import SettingsNavigation from '../components/SettingsNavigation';
import VaultIcon from '../components/VaultIcon';
import Routes from '../configuration/routes/RouteList';
import { periods } from '../functions/activity';
import humanFileSize from '../functions/humanFileSize';
import { useUserConfigStore } from '../stores/UserConfigStore';
import { FileSizeUnits } from '../api/actions/updateUserConfig';

import { downloadSummary, reportTitle } from '../functions/downloadSummary';

export default function DownloadHistory() {
  const si = useUserConfigStore().userConfig.file_size_unit === FileSizeUnits.Metric;
  const [scope, setScope] = useState('latest');
  const [outcome, setOutcome] = useState<Outcome>('attempts');
  const [page, setPage] = useState(1);
  const [refresh, setRefresh] = useState(0);
  const [result, setResult] = useState<{ key: string; data?: Report; received?: string }>();
  const period = scope.startsWith('p') ? Number(scope.slice(1)) : 7;
  const windowId = scope === 'latest' ? -1 : scope.startsWith('w') ? Number(scope.slice(1)) : 0;
  const key = [scope, outcome, page, refresh].join('/');
  const data = result?.key === key ? result.data : undefined;
  const loading = result?.key !== key;
  useEffect(() => {
    const controller = new AbortController();
    loadHistory(windowId, period, outcome, page, controller.signal)
      .then(response => {
        if (!controller.signal.aborted)
          setResult({
            key,
            received: new Date().toISOString(),
            data: response.status === 200 ? response.data : undefined,
          });
      })
      .catch(() => {
        if (!controller.signal.aborted) setResult({ key });
      });
    return () => controller.abort();
  }, [key, windowId, period, outcome, page]);
  const selected = data?.window;
  const hourly = !!selected || period === 1;
  const times = new Intl.DateTimeFormat(undefined, {
    timeZone: data?.zone,
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
    timeZoneName: 'short',
  });
  const pages = data ? Math.max(1, Math.ceil(data.summary[outcome] / data.page_size)) : 1;
  return (
    <>
      <title>ChannelVault | Download history</title>
      <div className="boxed-content cv-dashboard dash-history">
        <SettingsNavigation />
        <div className="dash-head dash-title">
          <h1>Download history</h1>
          <div className="dash-controls">
            <select
              aria-label="History period or download window"
              value={scope}
              onChange={e => {
                setScope(e.target.value);
                setOutcome('attempts');
                setPage(1);
              }}
            >
              <option value="latest">Latest window</option>
              <optgroup label="All queue attempts">
                {periods.map(p => (
                  <option key={p} value={'p' + p}>
                    {p === 1 ? 'Last 24 hours' : 'Last ' + p + ' days'}
                  </option>
                ))}
                <option value="p0">All time</option>
              </optgroup>
              <optgroup label="Recorded windows">
                {result?.data?.windows.map(w => (
                  <option value={'w' + w.id} key={w.id}>
                    {reportTitle(w, period)}
                  </option>
                ))}
              </optgroup>
            </select>
            <button
              aria-label="Refresh history"
              disabled={loading}
              onClick={() => {
                setPage(1);
                setRefresh(v => v + 1);
              }}
            >
              <VaultIcon name="refresh" />
            </button>
          </div>
        </div>
        <div className="dash-head history-links">
          <Link to={Routes.SettingsDashboard}>‹ Library overview</Link>
          <Link to={Routes.Downloads}>Download queue</Link>
          <Link to={Routes.SettingsScheduling}>Schedule</Link>
          <Link to={Routes.Downloads + '?ignored=false&error=true'}>
            Review current queue errors ›
          </Link>
        </div>
        {loading ? (
          <p role="status">Loading download history…</p>
        ) : !data ? (
          <p role="alert">History unavailable. Try refreshing or choosing another period.</p>
        ) : (
          <>
            <div className="dash-card history-report">
              <div className="dash-head">
                <div>
                  <h2>{reportTitle(data.window, period)}</h2>
                  <small>
                    {data.zone}{' '}
                    {result?.received && ' · Updated ' + times.format(new Date(result.received))}
                  </small>
                </div>
                {result?.received && (
                  <a
                    className="history-button"
                    download={
                      'channelvault-downloads-' + result.received.replace(/[:.]/g, '-') + '.txt'
                    }
                    href={
                      'data:text/plain;charset=utf-8,' +
                      encodeURIComponent(downloadSummary(data, period, si, result.received))
                    }
                    title="Save totals across all pages and outcomes for this period"
                  >
                    <VaultIcon name="downloads" /> Save summary
                  </a>
                )}
              </div>
              {scope === 'latest' && !selected && (
                <p>No window recorded yet. Showing all attempts in the last 7 days.</p>
              )}
              <div className="history-counts">
                {(Object.keys(outcomes) as Outcome[]).map(o => (
                  <button
                    key={o}
                    aria-pressed={outcome === o}
                    type="button"
                    onClick={() => {
                      setOutcome(o);
                      setPage(1);
                    }}
                  >
                    <small>{outcomes[o]}</small>
                    <strong>{data.summary[o].toLocaleString()}</strong>
                  </button>
                ))}
              </div>
              <small>
                Totals include all pages. Retries count as attempts. Unfinished means no final
                result was recorded.
              </small>
            </div>
            {data.series.length > 1 && (
              <ActivityChart
                key={scope}
                si={si}
                period={hourly ? 1 : period}
                data={{
                  zone: data.zone,
                  days: hourly ? [] : data.series,
                  hours: hourly ? data.series : [],
                }}
                history={true}
                windowEnd={selected?.end}
              />
            )}
            <section className="dash-card">
              <div className="dash-head">
                <h2>
                  {outcomes[outcome]} · {data.summary[outcome].toLocaleString()}
                </h2>
                <small>
                  {humanFileSize(data.summary.media_size, si)} saved across all attempts
                </small>
              </div>
              {!data.items.length && (
                <p>
                  {data.summary.attempts
                    ? 'No matches on this page.'
                    : 'No attempts recorded for this period.'}
                </p>
              )}
              {data.items.map(item => (
                <div className="history-item" key={item.id}>
                  <div>
                    <b>{item.title}</b>
                    <small>
                      {[item.channel, item.provider, item.media_id].filter(Boolean).join(' · ')}
                    </small>
                  </div>
                  <div>
                    <strong data-outcome={item.outcome}>
                      {outcomes[item.outcome]}
                      {item.retry ? ' · Retry' : ''}
                    </strong>
                    <small>
                      {item.outcome === 'saved'
                        ? humanFileSize(item.media_size, si)
                        : item.reason || 'No final result'}
                    </small>
                  </div>
                  <div>
                    <small>Started {times.format(new Date(item.started))}</small>
                    {item.finished && (
                      <small>Finished {times.format(new Date(item.finished))}</small>
                    )}
                  </div>
                </div>
              ))}
              {(pages > 1 || page > 1) && (
                <div className="dash-head">
                  <button disabled={page === 1} onClick={() => setPage(p => p - 1)}>
                    Previous
                  </button>
                  Page {page} of {pages}
                  <button disabled={page >= pages} onClick={() => setPage(p => p + 1)}>
                    Next
                  </button>
                </div>
              )}
            </section>
            <p>
              History begins when tracking is enabled. Removing a video from the library keeps its
              download record.
            </p>
          </>
        )}
      </div>
    </>
  );
}
