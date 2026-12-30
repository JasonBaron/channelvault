import { useState, useEffect, useRef } from 'react';
import APIClient from '../functions/APIClient';
import useIsAdmin from '../functions/useIsAdmin';
import VaultIcon from '../components/VaultIcon';
import { reference } from './processingReference';
import './Dashboard.css';
import './Processing.css';

type Device = {
  status?: 'untested' | 'passed' | 'failed';
  checked?: number;
  detail?: string;
  driver?: string;
  id: string;
  name: string;
  load: number | null;
  memory: string | null;
};
type Plan = {
  enabled: boolean;
  start: string;
  end: string;
  days: number[];
  devices: string[];
  parallel: number;
  groups: Record<string, string>;
};
type Job = {
  id: string;
  video: string;
  title: string;
  target: number;
  choice: string;
  device: string | null;
  status: string;
  message: string;
  cuts: { saved: number; quality: number; passed: boolean }[];
};
type Preview = Pick<Job, 'video' | 'title' | 'status' | 'message'> & { key: string };
type Snapshot = {
  trials_enabled?: boolean;
  gpu_warning?: string;
  previews?: { enabled: boolean; jobs: Preview[] };
  devices: Device[];
  jobs: Job[];
  plan: Plan;
  paused: boolean;
  revision: number;
  groups: string[];
  profiles: Record<string, string>;
  zone: string;
  open: boolean;
};
type Row = {
  video: string;
  title: string;
  channel: string;
  name: string;
  group: string;
  source: string;
  protected: boolean;
  assigned: boolean;
};
type Matches = { rows: Row[]; revision: number };
type Action = Record<string, unknown>;
const url = '/api/stats/processing/';
const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const targets = ['15', '25', '35'] as const;
type Target = (typeof targets)[number];
const message = (e: unknown) =>
  (e as { message?: string })?.message || 'Request failed. Try again.';
async function request<T>(path: string, body?: Action) {
  const res = await APIClient<T>(path, body ? { method: 'POST', body } : { cache: 'no-store' });
  if (res.status !== 200 || !res.data)
    throw Error(res.error?.error || 'Request failed. Check server logs.');
  return res.data;
}
function devicesFor(d: Snapshot): Device[] {
  return [
    ...d.devices,
    ...d.plan.devices
      .filter(x => !d.devices.some(y => x === y.id))
      .map(id => ({ id, name: 'Offline GPU · ' + id.slice(-5), memory: null, load: null })),
  ];
}
function DeviceList({
  data,
  plan,
  edit,
}: {
  data: Snapshot;
  plan: Plan;
  edit?: (p: Plan) => void;
}) {
  return (
    <div className="mp-devices">
      {devicesFor(data).map(d => {
        const active = plan.devices.includes(d.id);
        const running = data.jobs.find(j => j.device === d.id && j.status === 'running');
        const online = data.devices.some(x => x.id === d.id);
        const failed = d.status === 'failed';
        return (
          <section className="mp-box" key={d.id}>
            <div className="mp-row">
              <b>
                <VaultIcon name="processing" /> {d.name}
              </b>
              {edit ? (
                <input
                  type="checkbox"
                  role="switch"
                  aria-label={'Use ' + d.name}
                  checked={active}
                  disabled={(!online || failed) && !active}
                  onChange={() => {
                    const ids = active
                      ? plan.devices.filter(id => id !== d.id)
                      : [...plan.devices, d.id];
                    edit({
                      ...plan,
                      devices: ids,
                      parallel: Math.max(1, Math.min(plan.parallel, ids.length)),
                    });
                  }}
                />
              ) : (
                <small>
                  {!online
                    ? 'Offline'
                    : running
                      ? 'Running'
                      : failed
                        ? 'Unavailable'
                        : d.status === 'untested'
                          ? 'Detected'
                          : active
                            ? 'Ready'
                            : 'Off'}
                </small>
              )}
            </div>
            {d.load !== null && (
              <progress value={d.load} max={100} aria-label={d.name + ' utilization'} />
            )}
            <small>
              {d.load !== null ? d.load + '% GPU · ' : ''}
              {d.memory || (d.id === 'cpu' ? 'Software HEVC · x265' : 'NVIDIA HEVC · NVENC')}
            </small>
            {d.driver && (
              <small>
                Driver {d.driver} · {d.id.slice(-8)}
              </small>
            )}
            {d.detail && (
              <small className={failed ? 'mp-issue' : ''}>
                {d.detail} {d.checked && ' · ' + new Date(d.checked * 1000).toLocaleTimeString()}
              </small>
            )}
            {running && <span>{running.title}</span>}
          </section>
        );
      })}
    </div>
  );
}
function Reference({ target, set }: { target: Target; set: (t: Target) => void }) {
  return (
    <section className="mp-box">
      <div className="mp-row">
        <h2>Recommendations</h2>
        <div className="mp-flex">
          Target savings{' '}
          {targets.map(t => (
            <button key={t} aria-pressed={target === t} onClick={() => set(t)}>
              {t}%
            </button>
          ))}
        </div>
      </div>
      <small>Reference trials · 10 videos · 30 clips · NVIDIA HEVC · 1080p SDR</small>
      <div className="mp-results">
        {reference[target].map(r => (
          <div className="mp-row" key={r.name}>
            <b>{r.name}</b>
            <span>{r.saved}% saved</span>
            <span>{r.quality} VMAF</span>
            <span>{r.passes}/6 passed</span>
            <strong>
              {r.videos
                ? 'Review full-file trial'
                : r.name === 'Sleep'
                  ? 'Consider audio'
                  : r.passes >= 3
                    ? 'Sample more'
                    : 'Keep original'}
            </strong>
          </div>
        ))}
      </div>
      <small>
        Each clip needs 15% savings and a visual quality score of 93 VMAF. All three clips from a
        video must pass before considering a longer test. Re-encoding is lossy.
      </small>
    </section>
  );
}
function WindowBar({ plan }: { plan: Plan }) {
  const read = (s: string) => Number(s.slice(0, 2)) * 60 + Number(s.slice(3));
  const from = read(plan.start),
    to = read(plan.end);
  const spans =
    from < to
      ? [[from, to]]
      : [
          [0, to],
          [from, 1440],
        ];
  if (!Number.isFinite(from + to) || from === to)
    return <span role="alert">Choose two different times.</span>;
  const length = (to - from + 1440) % 1440;
  return (
    <div className="mp-window">
      <div className="mp-row">
        <b>
          {plan.start} to {plan.end} {from > to ? 'next day' : ''}
        </b>
        <span>
          {Math.floor(length / 60)}h {length % 60}m
        </span>
      </div>
      <div className="mp-clock">
        {spans.map(([l, r]) => (
          <i key={l} style={{ left: l / 14.4 + '%', width: (r - l) / 14.4 + '%' }} />
        ))}
      </div>
      <div className="mp-row">
        <small>00:00</small>
        <small>06:00</small>
        <small>12:00</small>
        <small>18:00</small>
        <small>24:00</small>
      </div>
    </div>
  );
}
function Assignments({ data, plan }: { data: Snapshot; plan: Plan }) {
  const pending = data.jobs.filter(j => j.status === 'queued');
  if (!pending.length) return null;
  const available = plan.devices.filter(id =>
    data.devices.some(d => d.id === id && d.status !== 'failed'),
  );
  const lanes = new Map(available.map(id => [id, [] as string[]]));
  const remaining = new Set(pending);
  let batch = 0;
  while (remaining.size) {
    const free = [...available];
    let n = 0;
    batch++;
    for (const j of remaining) {
      const id = j.choice === 'auto' ? free[0] : j.choice;
      if (!free.includes(id)) continue;
      lanes.get(id)?.push(batch + ' · ' + j.title);
      remaining.delete(j);
      free.splice(free.indexOf(id), 1);
      if (++n === plan.parallel) break;
    }
    if (!n) break;
  }
  const blocked = remaining.size;
  return (
    <div className="mp-box">
      <h2>Planned batches</h2>
      {available.map(id => (
        <div className="mp-flex" key={id}>
          <b>{data.devices.find(d => d.id === id)?.name}</b>
          {lanes.get(id)?.map((t, k) => (
            <span className="mp-batch" key={k}>
              {t}
            </span>
          ))}
        </div>
      ))}
      {blocked > 0 && <small>{blocked} waiting for unavailable devices.</small>}
      <small>Preview assumes the same hardware is available when each batch starts.</small>
    </div>
  );
}
function Planner({
  data,
  draft,
  edit,
  save,
  busy,
}: {
  data: Snapshot;
  draft: Plan;
  edit: (p: Plan) => void;
  save: () => void;
  busy: boolean;
}) {
  const p = draft;
  return (
    <>
      <section className="mp-box">
        <div className="mp-row">
          <label>
            <input
              type="checkbox"
              role="switch"
              checked={p.enabled}
              onChange={e =>
                edit(
                  e.target.checked
                    ? { ...p, enabled: true }
                    : {
                        ...p,
                        enabled: false,
                        start: data.plan.start,
                        end: data.plan.end,
                        days: data.plan.days,
                      },
                )
              }
            />
            Schedule processing
          </label>
          <small>{data.zone}</small>
        </div>
        {p.enabled ? (
          <>
            <div className="mp-row">
              <div className="mp-flex">
                {(['start', 'end'] as const).map(k => (
                  <label key={k}>
                    {k === 'start' ? 'Start' : 'End'}
                    <input
                      type="time"
                      value={p[k]}
                      onChange={e => edit({ ...p, [k]: e.target.value })}
                    />
                  </label>
                ))}
              </div>
              <div className="mp-flex">
                {days.map((day, i) => (
                  <button
                    key={day}
                    aria-pressed={p.days.includes(i)}
                    onClick={() =>
                      edit({
                        ...p,
                        days: p.days.includes(i) ? p.days.filter(v => v !== i) : [...p.days, i],
                      })
                    }
                  >
                    {day}
                  </button>
                ))}
              </div>
            </div>
            <WindowBar plan={p} />
            <small>
              Days refer to the window start. Active jobs can finish after closing. Downloads keep
              their own schedule.
            </small>
          </>
        ) : (
          <small>
            Queued jobs can start at any time. Disabling the window releases waiting jobs unless
            paused.
          </small>
        )}
      </section>
      <div className="mp-row">
        <h2>Hardware</h2>
        {data.trials_enabled && (
          <label>
            Parallel jobs
            <select
              value={p.parallel}
              onChange={e => edit({ ...p, parallel: Number(e.target.value) })}
            >
              {[1, 2, 3]
                .filter(i => i <= Math.max(1, p.devices.length))
                .map(i => (
                  <option key={i}>{i}</option>
                ))}
            </select>
          </label>
        )}
      </div>
      <DeviceList data={data} plan={p} edit={edit} />
      {data.trials_enabled && (
        <>
          <Assignments data={data} plan={p} />
          <small>
            One trial per device. Automatic assignments use selection order. NVIDIA visibility alone
            does not guarantee driver compatibility.
          </small>
        </>
      )}
      <details className="mp-box">
        <summary>Show types and default profiles</summary>
        <p>
          Exact video tags come first, then categories and the historical lookup. Suggestions
          require approval per channel.
        </p>
        <div className="mp-devices">
          {data.groups.map(g => (
            <label key={g}>
              {g}
              <select
                value={p.groups[g] || ''}
                onChange={e => edit({ ...p, groups: { ...p.groups, [g]: e.target.value } })}
              >
                <option value="">No suggestion</option>
                {Object.entries(data.profiles).map(([id, name]) => (
                  <option key={id} value={id}>
                    {name}
                  </option>
                ))}
              </select>
            </label>
          ))}
        </div>
        <small>
          10,000 YouTube channel IDs and categories adapted from{' '}
          <a href="https://zenodo.org/records/4650046">YouNiverse</a> by Manoel Horta Ribeiro and
          Robert West, ICWSM 2021 ·{' '}
          <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>. Historical
          English-language sample.
        </small>
      </details>
      <div className="mp-row">
        <small>{p.devices.length ? 'Only jobs you queue will run.' : 'Choose a device.'}</small>
        <button
          className="mp-main"
          disabled={
            busy ||
            !p.devices.length ||
            (p.enabled && (!p.days.length || !p.start || !p.end || p.start === p.end))
          }
          onClick={save}
        >
          Save plan
        </button>
      </div>
    </>
  );
}

function Library({
  data,
  target,
  submit,
  busy,
}: {
  data: Snapshot;
  target: Target;
  submit: (a: Action) => Promise<boolean>;
  busy: boolean;
}) {
  const [term, setTerm] = useState(''),
    [result, setResult] = useState<Matches>(),
    [error, setError] = useState(''),
    [working, setWorking] = useState(false),
    [choice, setChoice] = useState('auto');
  const encoders = data.devices.filter(
    d => data.plan.devices.includes(d.id) && d.status !== 'failed',
  );
  const missingChoice = choice !== 'auto' && !encoders.some(d => d.id === choice);
  async function search() {
    setWorking(true);
    setError('');
    try {
      setResult(await request<Matches>(url + '?q=' + encodeURIComponent(term)));
    } catch (e) {
      setError(message(e));
    } finally {
      setWorking(false);
    }
  }
  async function assign(row: Row, profile: string) {
    if (
      !result ||
      !window.confirm(
        'Apply ' +
          data.profiles[profile] +
          ' to all of ' +
          row.name +
          '? This changes future download and retention rules for the channel.',
      )
    )
      return;
    setWorking(true);
    setError('');
    try {
      await request('/api/channel/policies/', {
        action: 'apply',
        profile,
        channels: [row.channel],
        revision: result.revision,
      });
      await search();
    } catch (e) {
      setError(message(e));
    } finally {
      setWorking(false);
    }
  }
  return (
    <details className="mp-box">
      <summary>
        Choose a library video{data.trials_enabled && <> · {target}% trial target</>}
      </summary>
      <p>
        {data.trials_enabled &&
          'Trials re-encode three temporary clips with quality loss. Choose a 1080p or smaller SDR H.264 video with AAC audio. '}
        {data.previews?.enabled
          ? 'Queue timeline previews for MP4 videos.'
          : 'Search by video or channel to review profile suggestions.'}{' '}
        Originals stay in place.
      </p>
      <form
        className="mp-flex"
        onSubmit={e => {
          e.preventDefault();
          void search();
        }}
      >
        <input
          aria-label="Search library"
          placeholder="Video, tag or channel"
          maxLength={100}
          value={term}
          onChange={e => setTerm(e.target.value)}
        />
        <button type="submit" disabled={working}>
          {term ? 'Search' : 'Show recent'}
        </button>
        {data.trials_enabled && (
          <label>
            Encoder
            <select value={choice} onChange={e => setChoice(e.target.value)}>
              <option value="auto">Automatic</option>
              {missingChoice && (
                <option disabled value={choice}>
                  Device unavailable
                </option>
              )}
              {encoders.map(d => (
                <option key={d.id} value={d.id}>
                  {d.name}
                </option>
              ))}
            </select>
          </label>
        )}
      </form>
      {error && <p role="alert">{error}</p>}
      {result && !result.rows.length && <p>No matching videos.</p>}
      {result?.rows.map(r => {
        const profile = data.plan.groups[r.group],
          name = data.profiles[profile];
        return (
          <div className="mp-row mp-item" key={r.video}>
            <div className="mp-title">
              <b>{r.title}</b>
              <small>
                {r.name} · {r.group} · {r.source}
              </small>
            </div>
            {r.protected ? (
              <span>Archive protected</span>
            ) : (
              <>
                {name && !r.assigned && (
                  <button disabled={working || busy} onClick={() => void assign(r, profile)}>
                    Apply {name}…
                  </button>
                )}
                {data.previews?.enabled && (
                  <button
                    disabled={working || busy || !data.plan.devices.includes('cpu')}
                    onClick={() => void submit({ action: 'preview-add', video: r.video })}
                  >
                    Queue previews
                  </button>
                )}
                {data.trials_enabled && (
                  <button
                    disabled={busy || working || !encoders.length || missingChoice}
                    onClick={() =>
                      void submit({
                        action: 'add',
                        video: r.video,
                        target: Number(target),
                        device: choice,
                      })
                    }
                  >
                    Queue trial
                  </button>
                )}
              </>
            )}
          </div>
        );
      })}
    </details>
  );
}

function Timeline({
  data,
  busy,
  submit,
}: {
  data: Snapshot;
  busy: boolean;
  submit: (a: Action) => Promise<boolean>;
}) {
  const { enabled, jobs } = data.previews ?? { enabled: false, jobs: [] };
  const waiting = jobs.filter(j => ['queued', 'running'].includes(j.status));
  const finished = jobs.filter(j => !waiting.includes(j)).reverse();
  const cpu = data.plan.devices.includes('cpu');
  const row = (job: Preview) => (
    <div className="mp-row mp-item" key={job.key}>
      <div className="mp-title">
        <b>{job.title}</b>
        <small>
          {job.message ||
            (job.status === 'running'
              ? 'Generating previews'
              : !enabled || data.paused
                ? 'Paused'
                : !cpu
                  ? 'CPU disabled'
                  : data.open
                    ? 'Queued'
                    : 'Waiting for window')}
        </small>
      </div>
      {job.status === 'queued' && (
        <button
          disabled={busy}
          onClick={() => void submit({ action: 'preview-remove', key: job.key })}
        >
          Remove
        </button>
      )}
      {['interrupted', 'failed'].includes(job.status) && enabled && (
        <button
          disabled={busy || !cpu}
          onClick={() => void submit({ action: 'preview-add', video: job.video })}
        >
          Retry
        </button>
      )}
    </div>
  );
  return (
    <section className="mp-box">
      <div className="mp-row">
        <h2>Timeline previews</h2>
        <label className="mp-flex">
          <input
            type="checkbox"
            role="switch"
            aria-label="Timeline previews"
            checked={enabled}
            disabled={busy}
            onChange={event => void submit({ action: 'previews', enabled: event.target.checked })}
          />
          {enabled ? 'On' : 'Off'}
        </label>
      </div>
      {enabled ? (
        <>
          <p>
            Choose a library video below and select Queue previews. Hover or drag along the enhanced
            player timeline to see thumbnails.
          </p>
          <small>
            One CPU job at a time ·{' '}
            {data.plan.enabled
              ? data.plan.start + ' to ' + data.plan.end + ' ' + data.zone
              : 'Manual queue'}{' '}
            · 256 MiB cache
          </small>
          {!cpu && <p>Enable CPU in the Overnight Planner to generate previews.</p>}
        </>
      ) : (
        <small>
          Turning this on lets you queue individual videos. Turning it off hides previews and pauses
          new preview jobs.
        </small>
      )}
      {waiting.map(row)}
      {finished.length > 0 && (
        <details>
          <summary>Preview history · {finished.length}</summary>
          {finished.map(row)}
        </details>
      )}
    </section>
  );
}

function Queue({
  data,
  submit,
  busy,
}: {
  data: Snapshot;
  submit: (a: Action) => Promise<boolean>;
  busy: boolean;
}) {
  const waiting = data.jobs.filter(j => ['queued', 'running', 'held'].includes(j.status));
  const done = data.jobs.filter(j => !waiting.includes(j)).reverse();
  function row(j: Job) {
    const id = j.device || j.choice;
    const d = data.devices.find(x => x.id === id);
    const blocked =
      j.status === 'queued' &&
      !data.devices.some(
        device =>
          data.plan.devices.includes(device.id) &&
          (id === 'auto' || device.id === id) &&
          device.status !== 'failed',
      );
    return (
      <div className="mp-item" key={j.id}>
        <div className="mp-row">
          <div className="mp-title">
            <b>{j.title}</b>
            <small>
              {j.target}% target · {id === 'auto' ? 'Automatic' : d?.name || 'Disconnected GPU'}
            </small>
          </div>
          <span>
            {blocked
              ? 'Device unavailable'
              : j.status === 'queued' && !data.open
                ? 'Waiting for window'
                : j.status}{' '}
            · {j.cuts.length}/3 clips
          </span>
          {['queued', 'held'].includes(j.status) && (
            <div className="mp-flex">
              <button
                disabled={busy}
                onClick={() =>
                  void submit({ action: j.status === 'held' ? 'resume' : 'hold', id: j.id })
                }
              >
                {j.status === 'held' ? 'Resume' : 'Hold'}
              </button>
              <button disabled={busy} onClick={() => void submit({ action: 'cancel', id: j.id })}>
                Remove
              </button>
            </div>
          )}
        </div>
        {j.status === 'running' && (
          <progress value={j.cuts.length} max={3} aria-label="Clips scored" />
        )}
        {j.message && (
          <strong>
            {j.message} {j.status === 'failed' ? ' · Job ' + j.id : ''}
          </strong>
        )}
        {j.cuts.length > 0 && (
          <div className="mp-flex">
            {j.cuts.map((c, i) => (
              <small key={i}>
                Clip {i + 1} · {c.saved}% saved · {c.quality} VMAF · {c.passed ? 'Pass' : 'Review'}
              </small>
            ))}
          </div>
        )}
      </div>
    );
  }
  return (
    <section className="mp-box">
      <div className="mp-row">
        <h2>Trial queue · {waiting.length}</h2>
        <button
          disabled={busy}
          onClick={() => void submit({ action: 'pause', paused: !data.paused })}
        >
          {data.paused ? 'Resume queue' : 'Pause new starts'}
        </button>
      </div>
      {!waiting.length ? (
        <p>No trials waiting. Choose a library video below to get started.</p>
      ) : (
        waiting.map(row)
      )}
      {done.length > 0 && (
        <details>
          <summary>Recent results · {done.length}</summary>
          {done.map(row)}
        </details>
      )}
    </section>
  );
}

function Dashboard() {
  const [data, setData] = useState<Snapshot>(),
    [draft, setDraft] = useState<{ plan: Plan; revision: number }>(),
    [planner, show] = useState(false),
    [busy, setBusy] = useState(false),
    [error, setError] = useState(''),
    [notice, setNotice] = useState(''),
    [target, setTarget] = useState<Target>('25');
  const version = useRef(0);
  async function load() {
    const id = ++version.current;
    try {
      const res = await request<Snapshot>(url);
      if (id === version.current) {
        setData(res);
        setError('');
      }
    } catch (e) {
      if (id === version.current) setError(message(e));
    }
  }
  useEffect(() => {
    const initial = window.setTimeout(() => void load(), 0);
    const poll = window.setInterval(() => {
      if (!document.hidden) void load();
    }, 10000);
    return () => {
      window.clearTimeout(initial);
      window.clearInterval(poll);
    };
  }, []);
  async function submit(body: Action) {
    setBusy(true);
    setNotice(body.action === 'test-encoders' ? 'Testing GPU encoders…' : '');
    version.current++;
    try {
      const result = await request<{ message?: string }>(url, body);
      if (body.action === 'save') setDraft(undefined);
      setNotice(
        result.message ??
          (body.action === 'save'
            ? 'Plan saved.'
            : body.action === 'add'
              ? 'Trial queued.'
              : 'Queue updated.'),
      );
      await load();
      return true;
    } catch (e) {
      setNotice(message(e));
      return false;
    } finally {
      setBusy(false);
    }
  }
  if (!data) return <div className="boxed-content">{error || 'Loading processing queue…'}</div>;
  const p = data.plan;
  const edit = (plan: Plan) => {
    setDraft({ plan, revision: draft?.revision ?? data.revision });
    setNotice('');
  };
  const switchTo = (next: boolean) => {
    show(next);
    setNotice('');
  };
  return (
    <div className="boxed-content cv-dashboard mp">
      <title>ChannelVault | Media processing</title>
      <div className="mp-row">
        <h1>Media processing</h1>
        <div className="mp-flex">
          <button aria-pressed={!planner} onClick={() => switchTo(false)}>
            <VaultIcon name="list" />
            Live Queue
          </button>
          <button aria-pressed={planner} onClick={() => switchTo(true)}>
            <VaultIcon name="moon" />
            Overnight Planner{draft ? ' *' : ''}
          </button>
        </div>
      </div>
      {error && <p role="alert">Refresh failed. {error}</p>}
      {notice && <div role="status">{notice}</div>}
      <div className="mp-box">
        <div className="mp-row">
          <b>GPU detection</b>
          <button disabled={busy} onClick={() => void submit({ action: 'test-encoders' })}>
            Test GPU encoders
          </button>
        </div>
        {data.gpu_warning && (
          <small className="mp-issue" role="status">
            {data.gpu_warning}
          </small>
        )}
        <small>
          Tests 24 generated frames per GPU. Choose devices in Overnight Planner. Your library stays
          untouched.
        </small>
      </div>
      {planner ? (
        <fieldset disabled={busy}>
          <Planner
            data={data}
            draft={draft?.plan ?? p}
            edit={edit}
            busy={busy}
            save={() =>
              void submit({
                action: 'save',
                revision: draft?.revision ?? data.revision,
                plan: draft?.plan ?? p,
              })
            }
          />
          {draft && <button onClick={() => setDraft(undefined)}>Discard unsaved edits</button>}
        </fieldset>
      ) : (
        <>
          <div className="mp-row">
            <b>
              {data.paused ? 'Paused' : data.open ? 'Accepting jobs' : 'Waiting for window'}
              {data.trials_enabled && (
                <>
                  {' '}
                  · {p.parallel} parallel {p.parallel === 1 ? 'trial' : 'trials'}
                </>
              )}
            </b>
            <button onClick={() => switchTo(true)}>
              {p.enabled ? p.start + ' to ' + p.end + ' · ' + data.zone : 'Manual starts'} · Edit
            </button>
          </div>
          <DeviceList data={data} plan={p} />
          {data.trials_enabled ? (
            <Queue data={data} submit={submit} busy={busy} />
          ) : (
            (data.paused || data.previews?.enabled) && (
              <button
                disabled={busy}
                onClick={() => void submit({ action: 'pause', paused: !data.paused })}
              >
                {data.paused ? 'Resume queue' : 'Pause new starts'}
              </button>
            )
          )}
          <Timeline data={data} submit={submit} busy={busy} />
          <Library data={data} target={target} submit={submit} busy={busy} />
        </>
      )}
      {data.trials_enabled && <Reference target={target} set={setTarget} />}
      <small>
        Original files protected · Archive channels excluded · Refreshes every 10 seconds
      </small>
    </div>
  );
}
export default function Processing() {
  const admin = useIsAdmin();
  return admin ? (
    <Dashboard />
  ) : (
    <div className="boxed-content">Administrator access required.</div>
  );
}
