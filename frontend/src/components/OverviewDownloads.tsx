import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import updateBulkChannelSubscriptions from '../api/actions/updateBulkChannelSubscriptions';
import updateDownloadQueue from '../api/actions/updateDownloadQueue';
import Routes from '../configuration/routes/RouteList';
import APIClient from '../functions/APIClient';
import { youtubeId } from '../functions/takeout';
import VaultIcon from './VaultIcon';

type Workflow = 'videos' | 'channel';
type Result = { id: string; message: string; job?: string };
const failed = 'Could not confirm this request. Check Jobs before retrying.';

function channelSource(raw: string) {
  let value = raw.trim();
  if (/^https?:\/\//i.test(value)) {
    try {
      const url = new URL(value);
      if (!['youtube.com', 'www.youtube.com', 'm.youtube.com'].includes(url.hostname)) return '';
      const parts = url.pathname.split('/').filter(Boolean);
      if (parts.length === 2 && parts[0] === 'channel') value = parts[1];
      else if (
        parts[0]?.startsWith('@') &&
        (parts.length === 1 ||
          (parts.length === 2 && ['videos', 'streams', 'shorts', 'featured'].includes(parts[1])))
      ) {
        value = decodeURIComponent(parts[0]);
      } else return '';
    } catch {
      return '';
    }
  }
  return /^(UC[\w-]{22}|@[\p{L}\p{M}\p{N}_.-]+)$/u.test(value) ? value : '';
}

async function requestVideo(id: string): Promise<Result> {
  try {
    const response = await APIClient<{ task_id: string; message: string }>(
      '/api/download/' + id + '/now/',
      { method: 'POST' },
    );
    if (response.status === 202 && response.data?.task_id)
      return { id, message: response.data.message, job: response.data.task_id };
    return { id, message: response.error?.error || failed };
  } catch {
    return { id, message: failed };
  }
}

export default function OverviewDownloads() {
  const [mode, setMode] = useState<Workflow>();
  const [videos, setVideos] = useState('');
  const [channel, setChannel] = useState('');
  const [subscribe, setSubscribe] = useState(false);
  const [results, setResults] = useState<Result[]>([]);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  function toggle(next: Workflow) {
    setMode(mode === next ? undefined : next);
    setSubscribe(false);
    setError('');
    setResults([]);
  }

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (busy) return;
    setError('');
    setResults([]);
    setBusy(true);
    try {
      if (mode === 'channel') {
        const id = channelSource(channel);
        if (!id) return setError('Enter one channel URL, @handle or channel ID.');
        const result = subscribe
          ? await updateBulkChannelSubscriptions(id, true, true)
          : await updateDownloadQueue({ youtubeIdStrings: id });
        const job = result.data?.task_id;
        if (result.status !== 200 || !job) return setError(result.error?.error || failed);
        setResults([
          {
            id,
            job,
            message: subscribe
              ? 'Subscription and upload scan requested.'
              : 'One-time channel scan requested.',
          },
        ]);
        setChannel('');
        setSubscribe(false);
      } else {
        const entries = videos.trim().split(/\s+/);
        const ids = [
          ...new Set(entries.map(raw => (/^[\w-]{11}$/.test(raw) ? raw : youtubeId(raw)))),
        ];
        if (ids.includes(''))
          return setError(
            'Enter only video links or IDs. Channel and playlist links are not accepted here.',
          );
        const outcomes: Result[] = [];
        for (const id of ids) {
          outcomes.push(await requestVideo(id));
          setResults([...outcomes]);
        }
        setVideos(
          outcomes
            .filter(r => !r.job)
            .map(r => r.id)
            .join('\n'),
        );
      }
    } catch {
      setError(failed);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="overview-downloads" aria-label="Quick downloads">
      <div className="dash-controls">
        <button
          type="button"
          aria-expanded={mode === 'videos'}
          disabled={busy}
          onClick={() => toggle('videos')}
        >
          <VaultIcon name="downloads" />
          Download videos
        </button>
        <button
          type="button"
          aria-expanded={mode === 'channel'}
          disabled={busy}
          onClick={() => toggle('channel')}
        >
          <VaultIcon name="channels" />
          Download channel
        </button>
      </div>
      {mode && (
        <form className="dash-card" onSubmit={submit} aria-busy={busy}>
          {mode === 'videos' ? (
            <>
              <label htmlFor="overview-videos">Video links or IDs</label>
              <textarea
                key="videos"
                autoFocus
                id="overview-videos"
                rows={2}
                required
                disabled={busy}
                value={videos}
                onChange={e => setVideos(e.target.value)}
                placeholder="Paste one or more YouTube links, one per line"
              />
              <p>
                Only these videos will download, even outside the schedule. Active transfers finish
                first. Live broadcasts need an available replay.
              </p>
            </>
          ) : (
            <>
              <label htmlFor="overview-channel">YouTube channel</label>
              <input
                key="channel"
                autoFocus
                id="overview-channel"
                required
                disabled={busy}
                value={channel}
                onChange={e => setChannel(e.target.value)}
                placeholder="Channel URL, @handle or channel ID"
              />
              <label>
                <input
                  type="checkbox"
                  disabled={busy}
                  checked={subscribe}
                  onChange={e => setSubscribe(e.target.checked)}
                />{' '}
                Also subscribe to future uploads
              </label>
              <p>
                This scan can add many videos to Downloads. Use Download videos for individual
                links.
              </p>
            </>
          )}
          <div className="dash-controls">
            <button disabled={busy} type="submit">
              {busy
                ? 'Requesting…'
                : mode === 'videos'
                  ? 'Download now'
                  : subscribe
                    ? 'Subscribe and scan'
                    : 'Queue channel once'}
            </button>
            <button disabled={busy} type="button" onClick={() => toggle(mode)}>
              Close
            </button>
          </div>
          {error && <p role="alert">{error}</p>}
          <div aria-live="polite">
            {results.map(r => (
              <p key={r.id}>
                <strong>{r.id}</strong> · {r.message}{' '}
                {r.job && (
                  <Link to={Routes.Jobs + '?job=' + encodeURIComponent(r.job)}>View job</Link>
                )}
              </p>
            ))}
            {results.length > 0 && <Link to={Routes.Downloads}>View downloads</Link>}
          </div>
        </form>
      )}
    </section>
  );
}
