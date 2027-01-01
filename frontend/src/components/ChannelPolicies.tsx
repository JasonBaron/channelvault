import { HelpLink } from './HelpLink';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import APIClient from '../functions/APIClient';
import useIsAdmin from '../functions/useIsAdmin';
import Routes from '../configuration/routes/RouteList';
import updateChannelOverwrites, {
  depths,
  type ChannelOptions,
} from '../api/actions/updateChannelOverwrite';
import ProfileSuggestion from './ProfileSuggestion';
import ChannelFormat from './ChannelFormat';
import ChannelCleanup from './ChannelCleanup';
import { audioOnly } from '../functions/downloadOptions';
import { useAppSettingsStore } from '../stores/AppSettingsStore';
import ChannelComments from './ChannelComments';
import { ChannelScan, type OptionsEditor, SponsorBlock, WatchedCleanup } from './ChannelOptions';
import './ChannelPolicies.css';

type Retention = { mode: string; value: number; protect: boolean };
type Rules = {
  days: number;
  published_from: string;
  limit: number;
  saved_limit: number;
  videos: boolean;
  shorts: boolean;
  streams: boolean;
  members: boolean;
  include: string;
  playlists: string;
  exclude: string;
  skip_watched: boolean;
  minimum: number;
  maximum: number;
  format: string;
  retention: Retention | null;
  schedule: { mode: string; start: string; end: string };
};
type Profile = { name: string; rules: Rules };
type Binding = {
  profile?: string;
  overrides?: Partial<Rules>;
  archive?: boolean;
  follow_since?: number;
};
type Book = {
  revision: number;
  inventory?: { saved?: number; queued?: number };
  profiles: Record<string, Profile>;
  links: Record<string, Binding>;
  comment_limits?: Record<string, number>;
  originals: Record<string, Profile>;
  retention: Retention;
  base: Rules;
  zone: string;
  window: { start: string; end: string } | null;
  saved?: string;
};
type Row = { date?: number; id: string; title: string; reason: string; size?: number };
type Channel = { channel_id: string; channel_name: string };
type Action = Record<string, unknown>;
const endpoint = '/api/channel/policies/';
const labels: Record<string, string> = {
  forever: 'Keep all',
  days: 'Days since download',
  watched: 'Days since watched',
  count: 'Newest saved videos',
  gb: 'Storage budget (GB)',
};
const forever: Retention = { mode: 'forever', value: 0, protect: true };
function describe(r: Retention) {
  return r.mode === 'forever' ? 'Keep all' : labels[r.mode] + ' · ' + r.value;
}
async function request<T>(body?: Action, query = ''): Promise<T> {
  const res = await APIClient<T>(endpoint + query, body ? { method: 'POST', body } : {});
  if (res.status !== 200 || !res.data || res.error)
    throw Error(res.error?.error || 'Request failed. Reload and retry.');
  return res.data;
}
function message(err: unknown) {
  return (err as { message?: string })?.message || 'Could not complete the request.';
}
function Count({
  label,
  value,
  set,
  min = 0,
}: {
  label: string;
  value: number;
  set: (n: number) => void;
  min?: number;
}) {
  return (
    <label>
      {label}
      <input
        type="number"
        value={Number.isNaN(value) ? '' : value}
        required
        min={min}
        max={100000}
        onChange={e => set(e.target.valueAsNumber)}
      />
    </label>
  );
}
function RetentionFields({
  value,
  onChange,
  defaultRule,
}: {
  value: Retention | null;
  onChange: (r: Retention | null) => void;
  defaultRule?: Retention;
}) {
  return (
    <>
      <div className="cvp-row">
        <label>
          Keep
          <select
            value={value?.mode ?? ''}
            onChange={e => {
              const mode = e.target.value;
              onChange(mode ? { mode, value: mode === 'forever' ? 0 : 30, protect: true } : null);
            }}
          >
            {defaultRule && <option value="">General default · {describe(defaultRule)}</option>}
            {Object.entries(labels).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        {value && value.mode !== 'forever' && (
          <Count
            min={1}
            label={labels[value.mode]}
            value={value.value}
            set={n => onChange({ ...value, value: n })}
          />
        )}
      </div>
      {value && !['forever', 'watched'].includes(value.mode) && (
        <label className="cvp-check">
          <input
            type="checkbox"
            checked={value.protect}
            onChange={e => onChange({ ...value, protect: e.target.checked })}
          />
          Protect unwatched videos
        </label>
      )}
      <p>
        Review only. The existing automatic watched cleanup runs separately unless archive
        protection is on.
      </p>
    </>
  );
}
function Fields({
  rules: r,
  change,
  book,
  options,
  comments,
}: {
  comments?: React.ReactNode;
  options?: OptionsEditor;
  rules: Rules;
  change: (v: Partial<Rules>) => void;
  book: Book;
}) {
  const defaults = useAppSettingsStore(s => s.appSettingsConfig);
  const depth =
    options?.value.subscriptions_shorts_channel_size ?? defaults.subscriptions?.shorts_channel_size;
  const shortsOnly = r.shorts && !r.videos && !r.streams;
  const audio =
    (r.format || options?.value.download_format || defaults.downloads?.format) === audioOnly;
  const [tab, setTab] = useState('Downloads');
  const tabs = ['Downloads', 'Filters', 'Quality and audio', 'Retention', 'Schedule'];
  if (options) tabs.splice(1, 0, 'Scan depth');
  if (comments) tabs.push('Comments');
  const s = r.schedule;
  return (
    <>
      <div className="cvp-tabs">
        {tabs.map(t => (
          <button type="button" key={t} aria-pressed={tab === t} onClick={() => setTab(t)}>
            {t}
          </button>
        ))}
      </div>
      {tab === 'Comments' && comments}
      {tab === 'Downloads' && (
        <>
          {options && (
            <>
              <div className="cvp-tabs">
                <button
                  type="button"
                  aria-pressed={shortsOnly && depth !== 0}
                  onClick={() => {
                    change({ shorts: true, videos: false, streams: false });
                    if (depth === 0) options.update({ subscriptions_shorts_channel_size: 25 });
                  }}
                >
                  Shorts only
                </button>
                <button
                  type="button"
                  aria-pressed={audio}
                  onClick={() => change({ format: audioOnly })}
                >
                  Audio only
                </button>
              </div>
              <p>
                {shortsOnly
                  ? 'Only Shorts selected.'
                  : 'Shorts only changes future channel scans. Existing queue entries stay in place.'}{' '}
                {depth === 0
                  ? 'Shorts only enables a scan depth of 25.'
                  : shortsOnly && 'Shorts scan depth · ' + (depth ?? 'All') + '.'}
              </p>
              <p>
                {audio
                  ? 'AAC audio only, including queued downloads. Re-downloading can replace existing video. Change this under Quality and audio.'
                  : 'Audio only selects AAC for future transfers, including queued items. You can combine both choices.'}
              </p>
            </>
          )}
          <div className="cvp-types">
            {(['videos', 'shorts', 'streams', 'members'] as const).map((key, i) => (
              <label key={key} className="cvp-check">
                <input
                  type="checkbox"
                  checked={r[key]}
                  onChange={e => change({ [key]: e.target.checked })}
                />
                {['Videos', 'Shorts', 'Replays', 'Include members-only'][i]}
              </label>
            ))}
          </div>
          {r.members && (
            <p>
              Requires authorized access. Membership is an additional filter across the selected
              types.
            </p>
          )}
          <div className="cvp-row">
            <Count label="Published within (days)" value={r.days} set={n => change({ days: n })} />
            <Count
              label="Saved-video limit"
              value={r.saved_limit ?? 0}
              set={n => change({ saved_limit: n })}
            />
            <Count label="Newest uploads" value={r.limit} set={n => change({ limit: n })} />
            <label>
              Published on or after
              <input
                type="date"
                value={r.published_from ?? ''}
                onChange={e => change({ published_from: e.target.value })}
              />
            </label>
          </div>
          <p>
            Zero removes a limit. Scans use the smaller active limit within the scanned pages.
            Saved, queued, ignored and deleted matches count toward the newest uploads. Pending
            videos reserve space toward the saved-video limit. When full, new downloads pause.
            Existing files stay in place.
          </p>
          {r.published_from && (
            <p>
              Channel scans use {book.zone} and apply both date filters. YouTube may supply
              approximate dates. Undated uploads are skipped. Saved and queued videos stay in place.
            </p>
          )}
        </>
      )}
      {tab === 'Scan depth' && options && <ChannelScan {...options} />}
      {tab === 'Quality and audio' && (
        <>
          <ChannelFormat
            value={r.format}
            change={format => change({ format })}
            fallback={options?.value.download_format}
            clearFallback={() => options?.update({ download_format: null })}
            source={options?.formatSource}
          />
          {options && <SponsorBlock {...options} />}
        </>
      )}
      {tab === 'Filters' && (
        <>
          <label className="cvp-check">
            <input
              type="checkbox"
              checked={r.skip_watched}
              onChange={e => change({ skip_watched: e.target.checked })}
            />
            Skip locally watched videos before counting
          </label>
          <label>
            Only these indexed playlists
            <input
              type="text"
              maxLength={1024}
              placeholder="Exact playlist names or IDs, separated by commas"
              value={r.playlists}
              onChange={e => change({ playlists: e.target.value })}
            />
          </label>
          <p>
            Use exact names or IDs, for example Fallout 3, Elden Ring. Leave blank for all uploads.
            Playlists must be indexed for this channel. This filter leaves separate playlist
            subscriptions alone.
          </p>
          <div className="cvp-row">
            <label>
              Include any title phrase
              <input
                type="text"
                placeholder="rain, ocean"
                maxLength={1024}
                value={r.include}
                onChange={e => change({ include: e.target.value })}
              />
            </label>
            <label>
              Exclude any title phrase
              <input
                type="text"
                placeholder="trailer, teaser"
                maxLength={1024}
                value={r.exclude}
                onChange={e => change({ exclude: e.target.value })}
              />
            </label>
          </div>
          <div className="cvp-row">
            <Count label="Minimum minutes" value={r.minimum} set={n => change({ minimum: n })} />
            <Count label="Maximum minutes" value={r.maximum} set={n => change({ maximum: n })} />
          </div>
          <p>
            Separate phrases with commas. Matches ignore case and can be part of a word. Include
            rain, ocean and exclude trailer to skip Ocean Trailer. Set 10 and 30 to keep videos from
            10 through 30 minutes. Zero removes that bound.
          </p>
        </>
      )}
      {tab === 'Retention' && (
        <>
          <h3>Retention review</h3>
          <RetentionFields
            value={r.retention}
            onChange={retention => change({ retention })}
            defaultRule={book.retention}
          />
          {options && <WatchedCleanup {...options} />}
        </>
      )}
      {tab === 'Schedule' && (
        <>
          <label>
            When to download
            <select
              value={s.mode}
              onChange={e => change({ schedule: { ...s, mode: e.target.value } })}
            >
              <option value="global">Use application schedule</option>
              <option value="manual">Manual imports only</option>
              <option value="window">Daily channel window</option>
            </select>
          </label>
          {s.mode === 'manual' && (
            <p>
              Skip subscription scans for this channel. Existing queue entries and direct requests
              keep their normal schedule.
            </p>
          )}
          {s.mode === 'window' && (
            <div className="cvp-row">
              {(['start', 'end'] as const).map(k => (
                <label key={k}>
                  {k === 'start' ? 'Start' : 'End'}
                  <input
                    type="time"
                    required
                    value={s[k]}
                    onChange={e => change({ schedule: { ...s, [k]: e.target.value } })}
                  />
                </label>
              ))}
            </div>
          )}
          <p>
            {book.zone} ·{' '}
            {book.window
              ? 'Global window ' + book.window.start + ' to ' + book.window.end
              : 'No global daily window'}
            . Channel windows apply to queued and manual starts. Both windows must be open. Current
            files can finish.
          </p>
        </>
      )}
    </>
  );
}
function Report({ rows }: { rows: Row[] }) {
  const [filter, setFilter] = useState('');
  const [limit, setLimit] = useState(12);
  const counts = new Map<string, number>();
  rows.forEach(r => counts.set(r.reason, (counts.get(r.reason) || 0) + 1));
  const list = rows.filter(r => !filter || r.reason === filter);
  return (
    <div className="cvp-report">
      <h3>{rows.length} titles checked</h3>
      <div className="cvp-tabs">
        {[['', rows.length], ...counts.entries()].map(([text, n]) => (
          <button
            type="button"
            key={text}
            aria-pressed={filter === text}
            onClick={() => {
              setFilter(String(text));
              setLimit(12);
            }}
          >
            {text || 'All'} · {n}
          </button>
        ))}
      </div>
      {list.slice(0, limit).map(r => (
        <div className="cvp-result" key={r.id}>
          <span>{r.title}</span>
          <small>{r.reason}</small>
        </div>
      ))}
      {list.length > limit && (
        <button type="button" onClick={() => setLimit(limit + 30)}>
          More titles
        </button>
      )}
    </div>
  );
}
type Save = (action: Action, options?: ChannelOptions) => Promise<Book | undefined>;
function Protection({ book, id, save }: { book: Book; id: string; save: Save }) {
  const on = !!book.links[id]?.archive;
  return (
    <div className="cvp-guard">
      <label className="cvp-check">
        <input
          type="checkbox"
          role="switch"
          checked={on}
          onChange={() => {
            if (
              !on ||
              window.confirm(
                'Remove archive protection? Existing watched cleanup can permanently delete eligible videos on the next run.',
              )
            )
              void save({ action: 'archive', channel: id, archive: !on });
          }}
        />
        Always archive this channel
      </label>
      <p>
        {on
          ? 'Protected from automatic cleanup and retention review.'
          : 'Turn on to keep saved files regardless of cleanup rules.'}{' '}
        This saves immediately. No backfill. Manual deletion remains available.
      </p>
    </div>
  );
}
type Preview = { rows: Row[]; token: string };
type Removed = { id: number; video_id: string; title: string; created_at: string };
type RemovedPage = { rows: Removed[]; more: boolean };

function Exclusions({ channel }: { channel?: string }) {
  const [page, setPage] = useState<RemovedPage>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  async function load(before?: number) {
    setBusy(true);
    setError('');
    try {
      const query = new URLSearchParams({ exclusions: '1' });
      if (channel) query.set('channel', channel);
      if (before) query.set('before', String(before));
      const next = await request<RemovedPage>(undefined, '?' + query.toString());
      setPage({
        rows: before ? [...(page?.rows ?? []), ...next.rows] : next.rows,
        more: next.more,
      });
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  async function restore(row: Removed) {
    setBusy(true);
    setError('');
    try {
      await request({ action: 'restore', id: row.id, video_id: row.video_id });
      setNotice('Downloads allowed again for “' + row.title + '”.');
      setPage(prev => prev && { ...prev, rows: prev.rows.filter(r => r.id !== row.id) });
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <details
      className="cvp-guard"
      onToggle={e => {
        if (e.currentTarget.open) void load();
      }}
    >
      <summary>Do not download again{channel ? '' : ' · All channels'}</summary>
      <p>
        These videos were deleted from the library. Allowing downloads makes a title eligible for
        future scans and retries. It does not recover the file or start a download.
      </p>
      <fieldset disabled={busy}>
        {page?.rows.map(r => (
          <div key={r.id} className="cvp-result">
            <span>
              {r.title}{' '}
              <small>
                {' '}
                · {r.video_id} · Deleted {new Date(r.created_at).toLocaleDateString()}
              </small>
            </span>
            <button type="button" onClick={() => restore(r)}>
              Allow again
            </button>
          </div>
        ))}
        {page?.more && (
          <button type="button" onClick={() => load(page.rows.at(-1)?.id)}>
            More deletions
          </button>
        )}
        {page && !page.rows.length && !page.more && <p>No excluded videos.</p>}
      </fieldset>
      {error && <p role="alert">{error}</p>}
      <p role="status">{busy ? 'Updating…' : notice}</p>
    </details>
  );
}

function Newest({ channel }: { channel: string }) {
  const [count, setCount] = useState(10);
  const [preview, setPreview] = useState<Preview>();
  const [ids, setIds] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [job, setJob] = useState('');
  const matches = preview?.rows.filter(r => r.reason === 'New') ?? [];
  async function inspect() {
    setBusy(true);
    setError('');
    setPreview(undefined);
    setJob('');
    try {
      const next = await request<Preview>({ action: 'newest', channel, count });
      setPreview(next);
      setIds(next.rows.filter(r => r.reason === 'New').map(r => r.id));
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  async function queue() {
    setBusy(true);
    setError('');
    try {
      const result = await request<{ task_id: string }>({
        action: 'queue_newest',
        token: preview?.token,
        ids,
      });
      setPreview(undefined);
      setJob(result.task_id);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="cvp-guard">
      <summary>Download newest videos once</summary>
      <p>
        Uses saved filters, scan depth and channel limits. Saved, queued, ignored and deleted
        matches keep their places. Your subscription and schedule stay unchanged.
      </p>
      <fieldset disabled={busy}>
        <div className="cvp-actions">
          <label>
            Newest uploads (1 to 500)
            <input
              type="number"
              min={1}
              max={500}
              value={Number.isNaN(count) ? '' : count}
              onChange={e => {
                setCount(e.target.valueAsNumber);
                setPreview(undefined);
                setError('');
              }}
            />
          </label>
          <button
            type="button"
            disabled={!Number.isInteger(count) || count < 1 || count > 500}
            onClick={inspect}
          >
            Preview newest
          </button>
        </div>
        {preview && (
          <>
            {matches.length ? (
              <>
                <p>
                  {ids.length} of {matches.length} new titles selected. Review within 15 minutes.
                  Upload dates can be approximate.
                </p>
                <div className="cvp-choices">
                  {matches.map(r => (
                    <label key={r.id}>
                      <input
                        type="checkbox"
                        checked={ids.includes(r.id)}
                        onChange={e =>
                          setIds(e.target.checked ? [...ids, r.id] : ids.filter(i => i !== r.id))
                        }
                      />
                      {r.title}{' '}
                      <small>
                        {' '}
                        · {r.id}
                        {r.date ? ' · ' + new Date(r.date * 1000).toLocaleDateString() : ''}
                      </small>
                    </label>
                  ))}
                </div>
                <button type="button" className="cvp-save" disabled={!ids.length} onClick={queue}>
                  Queue selected ({ids.length})
                </button>
              </>
            ) : (
              <p>No new titles fit the current limits and filters.</p>
            )}
            {preview.rows.length > matches.length && (
              <details>
                <summary>Skipped titles ({preview.rows.length - matches.length})</summary>
                <Report rows={preview.rows.filter(r => r.reason !== 'New')} />
              </details>
            )}
          </>
        )}
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {busy && <p role="status">Working…</p>}
      {job && (
        <p role="status">
          Queue request submitted.{' '}
          <Link to={Routes.Jobs + '?job=' + encodeURIComponent(job)}>View job</Link>
        </p>
      )}
    </details>
  );
}

function ScanChannel({ channel }: { channel: string }) {
  const [job, setJob] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function scan() {
    setError('');
    setBusy(true);
    try {
      const result = await request<{ task_id: string }>({ action: 'scan', channel });
      setJob(result.task_id);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="cvp-guard">
      <p>
        Scan only this channel using saved filters, limits and scan depth. All missing matches go
        into the queue. For a smaller selection, preview the newest videos below.
      </p>
      {job ? (
        <p role="status">
          Scan requested.{' '}
          <Link to={Routes.Jobs + '?job=' + encodeURIComponent(job)}>View job log</Link>
        </p>
      ) : (
        <button type="button" disabled={busy} onClick={scan}>
          Scan and queue missing videos
        </button>
      )}
      {error && <p role="alert">{error}</p>}
    </div>
  );
}

function ChannelEditor({
  id,
  book,
  save,
  subscribed,
  options,
  feedback,
}: {
  feedback: React.ReactNode;
  options?: ChannelOptions;
  id: string;
  book: Book;
  save: Save;
  subscribed?: boolean;
}) {
  const link = book.links[id] || {};
  const savedLimit = book.comment_limits?.[id] ?? null;
  const [commentLimit, setCommentLimit] = useState(savedLimit);
  const invalidLimit =
    commentLimit !== null &&
    (!Number.isInteger(commentLimit) || commentLimit < 0 || commentLimit > 100000);
  const [savedOptions, setSavedOptions] = useState<ChannelOptions>(options ?? {});
  const [changes, setChanges] = useState<ChannelOptions>({});
  function update(patch: ChannelOptions) {
    const next = { ...changes, ...patch };
    for (const k of Object.keys(patch) as (keyof ChannelOptions)[]) {
      const original = savedOptions[k] ?? (k === 'index_playlists' ? false : null);
      if (original === next[k]) delete next[k];
    }
    setChanges(next);
    setPreview(undefined);
    setError('');
  }
  const [profile, setProfile] = useState(link.profile || '');
  const [overrides, setOverrides] = useState<Partial<Rules>>(link.overrides || {});
  const [futureOnly, setFutureOnly] = useState(!!link.follow_since);
  const [preview, setPreview] = useState<Row[]>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [commentBusy, setCommentBusy] = useState(false);
  const source = { ...book.base, ...book.profiles[profile]?.rules };
  const rules = { ...source, ...overrides };
  const { saved, queued } = book.inventory ?? {};
  const invalidDepth = depths.some(([key]) => {
    const n = changes[key];
    return n != null && (!Number.isInteger(n) || n < 0 || n > 100000);
  });
  const days = changes.autodelete_days;
  const invalidCleanup = days != null && (!Number.isInteger(days) || days < 1);
  const dirty =
    commentLimit !== savedLimit ||
    Object.keys(changes).length > 0 ||
    futureOnly !== !!link.follow_since ||
    profile !== (link.profile || '') ||
    JSON.stringify(overrides) !== JSON.stringify(link.overrides || {});
  function choose(key: string) {
    setProfile(key);
    setOverrides({});
    setPreview(undefined);
    setError('');
  }
  function change(values: Partial<Rules>) {
    const next = { ...overrides, ...values };
    for (const k of Object.keys(values) as (keyof Rules)[])
      if (JSON.stringify(next[k]) === JSON.stringify(source[k])) delete next[k];
    setOverrides(next);
    setPreview(undefined);
    setError('');
  }
  async function inspect(action: string) {
    setPreview(undefined);
    setError('');
    setBusy(true);
    try {
      const result = await request<{ rows: Row[] }>({
        action,
        channel: id,
        rules,
        depths:
          action === 'preview'
            ? Object.fromEntries(depths.map(([key]) => [key, changes[key]]))
            : undefined,
        future_only: futureOnly,
      });
      setPreview(result.rows);
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <Protection
        id={id}
        book={book}
        save={async action => {
          const result = await save(action);
          if (result) setPreview(undefined);
          return result;
        }}
      />
      {rules.saved_limit > 0 && (
        <p>
          {saved === undefined || queued === undefined ? (
            'Saved and pending totals unavailable.'
          ) : (
            <>
              {saved} saved · {queued} pending · Limit {rules.saved_limit}
              {dirty ? ' (draft)' : ''} ·{' '}
              {saved >= rules.saved_limit
                ? 'Full. Further downloads will pause.'
                : saved + queued >= rules.saved_limit
                  ? 'Pending videos reserve all remaining space.'
                  : rules.saved_limit - saved - queued + ' spaces available'}
            </>
          )}
        </p>
      )}
      <fieldset disabled={busy || commentBusy}>
        <ProfileSuggestion
          id={id}
          current={profile}
          choose={key => {
            if (!book.profiles[key]) {
              setError('The suggested profile changed. Reload to review it.');
              return;
            }
            setProfile(key);
            setPreview(undefined);
            setError('');
          }}
        />
        <label>
          Reusable profile
          <select value={profile} onChange={e => choose(e.target.value)}>
            <option value="">No profile · existing settings</option>
            {Object.entries(book.profiles).map(([k, p]) => (
              <option key={k} value={k}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <p>
          {Object.keys(overrides).length} channel overrides · Retention review ·{' '}
          {describe(rules.retention ?? book.retention)}. Changing the dropdown clears these
          overrides on save. Comments, scan depth, playlist indexing, SponsorBlock and watched
          cleanup stay with this channel.
        </p>
        <label className="cvp-check">
          <input
            type="checkbox"
            checked={futureOnly}
            onChange={e => {
              setFutureOnly(e.target.checked);
              setPreview(undefined);
              setError('');
            }}
          />
          Follow only future uploads
        </label>
        {futureOnly ? (
          <p>
            {link.follow_since
              ? 'Following uploads published after ' +
                new Date(link.follow_since * 1000).toLocaleString(undefined, {
                  timeZone: book.zone,
                }) +
                ' (' +
                book.zone +
                ').'
              : 'Starts when you save. Preview uses the current time.'}{' '}
            Scans and previews skip uploads without a confirmed publication time. Saved and queued
            videos stay in place.{' '}
            {!subscribed && 'Subscribe to this channel to enable automatic scans.'}
            {subscribed &&
              rules.schedule.mode === 'manual' &&
              'Manual imports only is still enabled.'}
          </p>
        ) : link.follow_since ? (
          <p>After saving, the next scan can queue older uploads that match your other filters.</p>
        ) : (
          <p>Skip the existing catalog and follow new uploads from the time you save.</p>
        )}
        <Fields
          key={profile}
          rules={rules}
          change={change}
          book={book}
          comments={
            <ChannelComments
              id={id}
              value={commentLimit}
              saved={savedLimit}
              change={setCommentLimit}
              busy={commentBusy}
              setBusy={setCommentBusy}
            />
          }
          options={{
            value: { ...savedOptions, ...changes },
            update,
            formatSource:
              overrides.format !== undefined
                ? 'Channel override'
                : book.profiles[profile]?.name || 'Channel',
          }}
        />
        {invalidLimit && <p role="alert">Enter a whole number of comments from 1 to 100,000.</p>}
        {invalidDepth && (
          <p role="alert">Enter a whole scan depth from 0 to 100000 or leave it blank.</p>
        )}
        {invalidCleanup && (
          <p role="alert">Use a positive whole number of days or leave watched cleanup blank.</p>
        )}
        <div className="cvp-actions">
          <button type="button" onClick={() => choose(profile)}>
            Reset profile overrides
          </button>
          <button type="button" onClick={() => choose('')}>
            Detach profile
          </button>
          <button
            type="button"
            onClick={() => {
              setProfile(link.profile || '');
              setOverrides(link.overrides || {});
              setFutureOnly(!!link.follow_since);
              setCommentLimit(savedLimit);
              setChanges({});
              setError('');
              setPreview(undefined);
            }}
          >
            Cancel
          </button>
          <button
            type="button"
            className="cvp-save"
            disabled={!dirty || invalidDepth || invalidCleanup || invalidLimit}
            onClick={async () => {
              if (
                days !== undefined &&
                !window.confirm(
                  (days === null
                    ? 'Restore application watched cleanup?'
                    : 'Automatically delete videos watched at least ' + days + ' days ago?') +
                    ' Unless archive protection is on, eligible files can be permanently deleted at the next cleanup.',
                )
              )
                return;
              const result = await save(
                {
                  action: 'assign',
                  channel: id,
                  profile,
                  overrides,
                  ...(commentLimit !== savedLimit ? { comment_limit: commentLimit } : {}),
                  future_only: futureOnly,
                },
                changes,
              );
              if (result) {
                setSavedOptions({ ...savedOptions, ...changes });
                setChanges({});
                setPreview(undefined);
                setError('');
              }
            }}
          >
            Save channel settings
          </button>
          {feedback}
        </div>
        <div className="cvp-actions">
          <button type="button" disabled={invalidDepth} onClick={() => inspect('preview')}>
            Preview uploads
          </button>
          <button type="button" onClick={() => inspect('retention')}>
            Review saved videos
          </button>
          <Link to={Routes.SettingsApplication + '#channel-profiles'}>Manage profiles</Link>
        </div>
        <p>
          The upload preview contacts YouTube. Results depend on visible tabs, scan depth and
          estimated upload dates. Previews never queue or delete files.
        </p>
        {busy && <p role="status">Checking titles…</p>}
        {error && <p role="alert">{error}</p>}
        {preview && <Report rows={preview} />}
      </fieldset>
      <hr />
      {!dirty && (
        <ChannelCleanup key={'cleanup-' + book.revision} id={id} archived={!!link.archive} />
      )}
      <h3>Channel downloads</h3>
      {!dirty && subscribed && rules.schedule.mode !== 'manual' && (
        <ScanChannel key={'scan-' + book.revision} channel={id} />
      )}
      {dirty ? (
        <p>
          Save or cancel to run a scan or a one-time download. Preview uploads checks your draft.
        </p>
      ) : (
        <Newest key={'newest-' + book.revision} channel={id} />
      )}
      <Exclusions channel={id} />
    </>
  );
}
function BulkChannels({ book, profile, save }: { book: Book; profile?: string; save: Save }) {
  const [channels, setChannels] = useState<Channel[]>([]);
  const [query, setQuery] = useState('');
  const [ids, setIds] = useState<string[]>([]);
  const [error, setError] = useState('');
  async function load() {
    setError('');
    try {
      setChannels((await request<{ channels: Channel[] }>(undefined, '?channels=1')).channels);
    } catch (err) {
      setError(message(err));
    }
  }
  async function apply(archive?: boolean) {
    const question = profile
      ? 'Apply ' +
        book.profiles[profile].name +
        ' to ' +
        ids.length +
        ' selected channels? This replaces their profile links. Overrides and archive protection stay in place.'
      : archive
        ? 'Protect ' + ids.length + ' channels from automatic cleanup?'
        : 'Remove archive protection from ' +
          ids.length +
          ' channels? Watched cleanup can permanently delete eligible files on the next run.';
    if (!window.confirm(question)) return;
    const action = profile ? { action: 'apply', profile } : { action: 'bulk_archive', archive };
    if (await save({ ...action, channels: ids })) setIds([]);
  }
  const disabled = !ids.length || ids.length > 100;
  const matches = channels.filter(c => c.channel_name.toLowerCase().includes(query.toLowerCase()));
  return (
    <details
      onToggle={e => {
        if (e.currentTarget.open && !channels.length) void load();
      }}
    >
      <summary>
        {profile ? 'Assign to multiple channels' : 'Archive protection for multiple channels'}
      </summary>
      <label>
        Filter channels
        <input type="search" value={query} onChange={e => setQuery(e.target.value)} />
      </label>
      {error && <p role="alert">{error}</p>}
      <div className="cvp-pick">
        {matches.map(c => {
          const link = book.links[c.channel_id];
          return (
            <label className="cvp-check" key={c.channel_id}>
              <input
                type="checkbox"
                checked={ids.includes(c.channel_id)}
                onChange={e =>
                  setIds(
                    e.target.checked
                      ? [...ids, c.channel_id]
                      : ids.filter(id => id !== c.channel_id),
                  )
                }
              />
              {c.channel_name} · {book.profiles[link?.profile ?? '']?.name ?? 'No profile'}{' '}
              {link?.archive ? ' · Protected' : ''}
            </label>
          );
        })}
      </div>
      <p>Individual overrides stay in place. Up to 100 channels per save.</p>
      {ids.length > 0 && (
        <p>
          Selected ·{' '}
          {channels
            .filter(c => ids.includes(c.channel_id))
            .map(c => c.channel_name)
            .join(', ')}
        </p>
      )}
      <div className="cvp-actions">
        {profile ? (
          <button type="button" disabled={disabled} onClick={() => apply()}>
            Apply {book.profiles[profile].name} to {ids.length} channels
          </button>
        ) : (
          <>
            <button type="button" disabled={disabled} onClick={() => apply(true)}>
              Protect selected ({ids.length})
            </button>
            <button type="button" disabled={disabled} onClick={() => apply(false)}>
              Remove protection ({ids.length})
            </button>
          </>
        )}
      </div>
    </details>
  );
}
function Manager({ book, save }: { book: Book; save: Save }) {
  const [key, setKey] = useState('gaming');
  const [draft, setDraft] = useState<Profile>(book.profiles.gaming);
  const [general, setGeneral] = useState(book.retention);
  const used = key ? Object.values(book.links).filter(link => link.profile === key).length : 0;
  const dirty = JSON.stringify(draft) !== JSON.stringify(book.profiles[key]);
  const custom = !!book.originals[key];
  function select(id: string, copy = false) {
    if (dirty && !window.confirm('Discard your unsaved profile edits?')) return;
    setKey(id);
    setDraft(id ? book.profiles[id] : { name: '', rules: copy ? draft.rules : book.base });
  }
  async function commit(action: string) {
    if (action === 'remove' && !window.confirm('Delete this unused custom profile?')) return;
    if (
      (used > 0 || action === 'reset') &&
      !window.confirm(
        (action === 'reset' ? 'Restore original values' : 'Update profile') +
          ' for ' +
          used +
          ' linked channels? Their individual overrides will stay in place.',
      )
    )
      return;
    const result = await save({ action, id: key || null, ...draft });
    if (result) {
      const next = result.saved || (action === 'remove' ? 'gaming' : key);
      setKey(next);
      setDraft(result.profiles[next]);
    }
  }
  return (
    <>
      <h3>General default retention</h3>
      <p>
        Applies to channels and profiles that inherit the default. An archive override always wins.
      </p>
      <RetentionFields value={general} onChange={v => setGeneral(v ?? forever)} />
      <div className="cvp-actions">
        <button type="button" onClick={() => setGeneral(forever)}>
          Reset to keep all
        </button>
        <button
          type="button"
          className="cvp-save"
          disabled={JSON.stringify(general) === JSON.stringify(book.retention)}
          onClick={() => save({ action: 'default', retention: general })}
        >
          Save default
        </button>
      </div>
      <hr />
      <h3>Reusable channel profiles</h3>
      <div className="cvp-row">
        <label>
          Profile
          <select value={key} onChange={e => select(e.target.value)}>
            {!key && <option value="">New profile</option>}
            {Object.entries(book.profiles).map(([k, p]) => (
              <option key={k} value={k}>
                {p.name}
              </option>
            ))}
          </select>
        </label>
        <div className="cvp-actions">
          <button type="button" onClick={() => select('')}>
            New
          </button>
          <button type="button" onClick={() => select('', true)}>
            Duplicate
          </button>
        </div>
      </div>
      <label>
        Profile name
        <input
          type="text"
          maxLength={60}
          value={draft.name}
          onChange={e => setDraft({ ...draft, name: e.target.value })}
        />
      </label>
      <p>
        {used} linked channels. Edits apply to linked channels except where an individual value is
        overridden.
      </p>
      <Fields
        key={key}
        book={book}
        rules={draft.rules}
        change={patch => setDraft({ ...draft, rules: { ...draft.rules, ...patch } })}
      />
      <div className="cvp-actions">
        {key && (
          <button type="button" onClick={() => commit('reset')}>
            Reset to original
          </button>
        )}
        {custom && (
          <button type="button" disabled={!!used} onClick={() => commit('remove')}>
            Delete unused profile
          </button>
        )}
        <button
          type="button"
          onClick={() => {
            const id = key || 'gaming';
            setKey(id);
            setDraft(book.profiles[id]);
          }}
        >
          Cancel
        </button>
        <button
          type="button"
          className="cvp-save"
          disabled={!dirty || !draft.name.trim()}
          onClick={() => commit('profile')}
        >
          {key ? 'Save profile' : 'Create profile'}
        </button>
      </div>
      <p>
        Assign a profile from Channels → About. Reset restores the original built-in or the values
        used when you created a custom profile.
      </p>
      {key && !dirty && <BulkChannels key={'apply-' + key} book={book} profile={key} save={save} />}
    </>
  );
}
type Mode = {
  mode: 'settings' | 'channel';
  channelId?: string;
  subscribed?: boolean;
  options?: ChannelOptions;
};
function Editor({ mode, channelId, subscribed, options }: Mode) {
  const [book, setBook] = useState<Book>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  useEffect(() => {
    let alive = true;
    request<Book>(undefined, channelId ? '?inventory=' + encodeURIComponent(channelId) : '')
      .then(value => {
        if (alive) setBook(value);
      })
      .catch(err => {
        if (alive) setError(message(err));
      });
    return () => {
      alive = false;
    };
  }, [mode, channelId]);
  async function save(body: Action, changes?: ChannelOptions) {
    if (busy || !book) return;
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const result = await request<Book>({ ...body, revision: book.revision });
      if (result.revision !== book.revision + 1)
        throw Error('Save was not verified. Reload to check settings.');
      const updated = { ...book, ...result };
      setBook(updated);
      if (channelId && changes && Object.keys(changes).length) {
        try {
          await updateChannelOverwrites(channelId, changes);
        } catch {
          setError(
            'Profile and download rules saved. Channel options could not be verified. Reload to check scan depth, playlist indexing, saved format, SponsorBlock and watched cleanup.',
          );
          return;
        }
      }
      setNotice(
        body.action === 'archive'
          ? body.archive
            ? 'Archive protection enabled.'
            : 'Archive protection removed.'
          : 'Saved.',
      );
      return updated;
    } catch (err) {
      setError(message(err));
    } finally {
      setBusy(false);
    }
  }
  const feedback = (
    <>
      {error && <p role="alert">{error}</p>}
      <div role="status">{busy ? 'Saving…' : notice}</div>
    </>
  );
  return (
    <div className="cvp">
      {book ? (
        <fieldset disabled={busy}>
          {mode === 'settings' ? (
            <>
              <BulkChannels book={book} save={save} />
              <Exclusions />
              <Manager book={book} save={save} />
            </>
          ) : (
            <ChannelEditor
              feedback={feedback}
              options={options}
              subscribed={subscribed}
              id={channelId!}
              book={book}
              save={save}
            />
          )}
        </fieldset>
      ) : (
        !error && <p>Loading policies…</p>
      )}
      {(!book || mode === 'settings') && feedback}
    </div>
  );
}
export default function ChannelPolicies(props: Mode) {
  const admin = useIsAdmin();
  if (!admin) return null;
  if (props.mode === 'channel')
    return (
      <div className="cvp-container cvp-channel" id="channel-settings">
        <h2>Channel settings</h2>
        <HelpLink topic="channels" section="inside-a-channel">
          Channel settings help
        </HelpLink>
        <Editor key={props.channelId} {...props} />
      </div>
    );
  return (
    <div className="info-box-item cvp-container" id="channel-profiles">
      <h2>Channel profiles</h2>
      <HelpLink topic="application" section="channel-downloads-and-profiles">
        Profile help
      </HelpLink>
      <Editor {...props} />
    </div>
  );
}
