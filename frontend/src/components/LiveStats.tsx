import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import APIClient from '../functions/APIClient';
import humanFileSize from '../functions/humanFileSize';
import { endpoint } from '../functions/performance';
import Routes from '../configuration/routes/RouteList';

type Snapshot = {
  seconds: number;
  cpu_us: number | null;
  sent: number | null;
  memory: number | null;
  limit: number | null;
  playing: number | null;
};

function rate(current: Snapshot, previous: Snapshot | undefined, key: 'cpu_us' | 'sent') {
  if (!previous || previous.seconds >= current.seconds) return null;
  const a = previous[key];
  const b = current[key];
  return a === null || b === null || b < a ? null : (b - a) / (current.seconds - previous.seconds);
}

function reading(samples: Snapshot[], index: number) {
  const current = samples[index];
  const cpu = rate(current, samples[index - 1], 'cpu_us');
  const tx = rate(current, samples[index - 1], 'sent');
  return {
    playing: current.playing,
    cpu: cpu === null ? null : cpu / 10000,
    memory: current.memory,
    tx: tx === null ? null : (tx * 8) / 1000000,
  };
}

function Chart({ values }: Readonly<{ values: (number | null)[] }>) {
  const peak = Math.max(1, ...values.map(v => v ?? 0));
  const points = values.map(
    (v, i) => (60 - values.length + i) * 4 + ',' + (44 - ((v ?? 0) * 42) / peak),
  );
  return (
    <svg aria-hidden="true" viewBox="0 0 236 46" preserveAspectRatio="none">
      <polyline fill="none" stroke="currentColor" strokeWidth="2" points={points.join(' ')} />
    </svg>
  );
}

function Readings({ samples }: Readonly<{ samples: Snapshot[] }>) {
  const history = samples.map((_, i) => reading(samples, i));
  const last = history[history.length - 1];
  const { limit } = samples[samples.length - 1];
  const pending = samples.length === 1 ? 'Measuring…' : 'Unavailable';
  const cards = [
    ['playing', 'Playing now', last.playing ?? 'Off', 'Estimated active tabs'],
    ['cpu', 'CPU', last.cpu === null ? pending : last.cpu.toFixed(1) + '%', '100% per core'],
    [
      'memory',
      'Memory',
      last.memory === null ? 'Unavailable' : humanFileSize(last.memory),
      limit ? 'Limit ' + humanFileSize(limit) : 'Includes cache',
    ],
    [
      'tx',
      'Outbound',
      last.tx === null ? pending : last.tx.toFixed(2) + ' Mbps',
      'All app traffic',
    ],
  ] as const;
  return (
    <>
      <div className="cv-live-readings">
        {cards.map(([key, name, value, hint]) => (
          <div key={key}>
            <span>{name}</span>
            <strong>{value}</strong>
            <small>{hint}</small>
            <Chart values={history.map(row => row[key])} />
          </div>
        ))}
      </div>
      <small>
        {last.playing === null ? (
          <Link to={Routes.SettingsApplication + '#performance'}>
            Enable Player performance in Settings to count active tabs.
          </Link>
        ) : (
          'Playback uses the last complete 10 seconds. Background tabs may be missed.'
        )}{' '}
        Charts show up to five minutes on independent scales.
      </small>
    </>
  );
}

export default function LiveStats() {
  const [open, setOpen] = useState(false);
  const [samples, setSamples] = useState<Snapshot[]>([]);
  const [error, setError] = useState(false);
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    let timer: number;
    async function poll() {
      if (!document.hidden) {
        try {
          const { data, status } = await APIClient<Snapshot>(endpoint + 'live/', {
            cache: 'no-store',
            signal: controller.signal,
          });
          if (status !== 200 || !data || !Number.isFinite(data.seconds)) throw Error();
          if (controller.signal.aborted) return;
          setSamples(old =>
            [
              ...old.filter(
                item => item.seconds < data.seconds && item.seconds > data.seconds - 300,
              ),
              data,
            ].slice(-60),
          );
          setError(false);
        } catch {
          if (controller.signal.aborted) return;
          setError(true);
          setSamples([]);
        }
      }
      timer = window.setTimeout(poll, 5000);
    }
    void poll();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [open]);
  return (
    <details
      className="dash-card cv-live"
      onToggle={event => {
        setOpen(event.currentTarget.open);
        setSamples([]);
        setError(false);
      }}
    >
      <summary>
        Live server stats <small>ChannelVault · Updates every 5 seconds</small>
      </summary>
      {error && <p role="status">Live stats unavailable. Retrying…</p>}
      {open && !error && !samples.length && <p role="status">Reading counters…</p>}
      {!!samples.length && <Readings samples={samples} />}
    </details>
  );
}
