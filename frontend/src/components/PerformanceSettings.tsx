import { HelpLink } from './HelpLink';
import { useCallback, useState } from 'react';
import APIClient from '../functions/APIClient';
import useIsAdmin from '../functions/useIsAdmin';
import { channelVaultBuild } from '../configuration/build';
import { changed } from '../functions/usePerformance';
import {
  average,
  endpoint,
  labels,
  report,
  type Metrics,
  type Group,
} from '../functions/performance';
import './PerformanceSettings.css';

function period(hours: number) {
  if (hours === 1) return 'Current hour';
  return hours <= 24 ? hours + ' hours' : hours / 24 + ' days';
}

function download(data: Metrics, anonymous: boolean) {
  const contents = JSON.stringify(report(data, anonymous, channelVaultBuild), null, 2);
  const link = document.createElement('a');
  link.href = URL.createObjectURL(new Blob([contents], { type: 'application/json' }));
  link.download = 'channelvault-performance.json';
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}

function readings(group: Group, totals: Metrics['totals']) {
  switch (group) {
    case 'api':
      return [
        ['Requests', totals.api],
        ['Mean response', average(totals, 'api')],
        ['1 s or longer', totals.slow_api],
        ['Server errors', totals.server_error],
      ];
    case 'browser':
      return [
        ['Page loads', totals.page_load],
        ['Mean first byte', average(totals, 'first_byte')],
        ['Mean load', average(totals, 'page_load')],
        ['Script errors', totals.script_error],
      ];
    case 'player':
      return [
        ['Starts / resumes', totals.startup],
        ['Mean start', average(totals, 'startup')],
        ['Buffering events', totals.waiting],
        ['Playback errors', totals.media_error],
        ['Possible overlaps', totals.overlap],
      ];
  }
}

export default function PerformanceSettings() {
  const admin = useIsAdmin();
  const [data, setData] = useState<Metrics>();
  const [busy, setBusy] = useState(false);
  const [anonymous, setAnonymous] = useState(true);
  const [message, setMessage] = useState('');
  const load = useCallback(
    async (
      method: 'GET' | 'PATCH' | 'DELETE',
      body?: { group: Group; enabled: boolean } | { hours: number },
    ) => {
      setBusy(true);
      try {
        const res = await APIClient<Metrics>(endpoint, { method, body, cache: 'no-store' });
        if (res.status !== 200 || !res.data?.enabled || !res.data.totals) throw Error();
        setData(res.data);
        if (method === 'PATCH') window.dispatchEvent(new Event(changed));
        setMessage(
          method === 'DELETE' ? 'Counters cleared.' : 'Updated ' + new Date().toLocaleTimeString(),
        );
      } catch {
        setMessage('Could not update performance data. Refresh to retry.');
      } finally {
        setBusy(false);
      }
    },
    [],
  );
  if (!admin) return null;

  return (
    <details
      className="info-box-item cv-performance"
      id="performance"
      open={window.location.hash === '#performance' || undefined}
      onToggle={e => {
        if (e.currentTarget.open && !busy) void load('GET');
      }}
    >
      <summary>
        <strong>Performance monitoring</strong>
        <span>Local diagnostics and export</span>
      </summary>
      <HelpLink topic="application" section="updates-and-monitoring">
        Monitoring help
      </HelpLink>
      <p>
        Choose what to record for all users. Switching off stops new samples. Other tabs pick up
        changes within a minute.
      </p>
      {data && (
        <label>
          Keep metrics for
          <select
            name="performance-hours"
            value={data.hours}
            disabled={busy}
            onChange={e => {
              const hours = Number(e.currentTarget.value);
              if (
                hours >= data.hours ||
                window.confirm(
                  'Shortening retention permanently removes older performance counters. Continue?',
                )
              ) {
                void load('PATCH', { hours });
              }
            }}
          >
            {[1, 6, 12, 24, 72, 168, 336, 720].map(h => (
              <option key={h} value={h}>
                {period(h)}
              </option>
            ))}
          </select>
          <small>Includes the current UTC hour. Expired counts cannot be recovered.</small>
        </label>
      )}
      {data && (
        <div className="cv-metric-grid">
          {(Object.keys(labels) as Group[]).map(group => (
            <section key={group}>
              <label>
                <input
                  type="checkbox"
                  name={'monitor-' + group}
                  role="switch"
                  checked={data.enabled[group]}
                  disabled={busy}
                  onChange={e => void load('PATCH', { group, enabled: e.currentTarget.checked })}
                />
                {labels[group]}
              </label>
              <dl>
                {readings(group, data.totals).map(([name, value]) => (
                  <div key={name}>
                    <dt>{name}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      )}
      <small>
        API time ends when the server prepares the response. Browser timings cover full page loads.
        Overlaps count potentially audible players in the same tab. Player performance also enables
        anonymous playback counts on Overview.
      </small>
      <label>
        <input
          type="checkbox"
          name="anonymize-report"
          checked={anonymous}
          onChange={e => setAnonymous(e.currentTarget.checked)}
        />
        Anonymize for sharing
      </label>
      <small>
        {anonymous ? 'Exports totals only.' : 'Includes build ID and export time.'} No raw logs,
        URLs, titles, account details or session recordings.
      </small>
      <div className="cv-metric-actions">
        <button type="button" disabled={busy} onClick={() => void load('GET')}>
          Refresh
        </button>
        <button
          type="button"
          disabled={busy || !data}
          onClick={() => data && download(data, anonymous)}
        >
          Export JSON
        </button>
        <button
          type="button"
          disabled={busy || !data}
          onClick={() => {
            if (
              window.confirm(
                'Clear performance counters for everyone? Monitoring settings will stay the same.',
              )
            )
              void load('DELETE');
          }}
        >
          Clear counters
        </button>
        <small role="status">{message}</small>
      </div>
    </details>
  );
}
