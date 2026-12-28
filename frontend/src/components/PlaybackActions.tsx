import { useState, useRef, useContext, useEffect } from 'react';
import { Link } from 'react-router-dom';
import type { VideoResponseType, Rating } from '../api/loader/loadVideoById';
import APIClient from '../functions/APIClient';
import { loadIdentity, sendRating, validClientId } from '../functions/youtubeRating';
import Routes from '../configuration/routes/RouteList';
import getApiUrl from '../configuration/getApiUrl';
import VaultIcon, { type VaultIconName } from './VaultIcon';
import ExportAudio from './ExportAudio';
import { ActivityContext } from './activityContext';
import useIsAdmin from '../functions/useIsAdmin';
import './PlaybackActions.css';

type ActionProps = {
  icon: VaultIconName;
  label: string;
  click: () => void;
  pressed?: boolean;
  disabled?: boolean;
  title?: string;
};
function Action({ icon, label, click, pressed, disabled, title }: ActionProps) {
  return (
    <button
      type="button"
      className="cv-video-action"
      data-action={icon}
      title={title || label}
      aria-label={label}
      aria-pressed={pressed}
      disabled={disabled}
      onClick={click}
    >
      <VaultIcon name={icon} />
      <span>{label}</span>
    </button>
  );
}

function YoutubeVote({ id, rating, client }: { id: string; rating: Rating; client: string }) {
  const modal = useRef<HTMLDialogElement>(null);
  const [status, setStatus] = useState<
    'idle' | 'loading' | 'ready' | 'sending' | 'failed' | 'sent'
  >('idle');
  const action =
    rating === 'none'
      ? 'Remove YouTube rating'
      : rating === 'like'
        ? 'Like on YouTube'
        : 'Dislike on YouTube';
  async function open() {
    modal.current?.showModal();
    setStatus('loading');
    try {
      await loadIdentity();
      setStatus('ready');
    } catch {
      setStatus('failed');
    }
  }
  async function submit() {
    setStatus('sending');
    try {
      await sendRating(client, id, rating);
      setStatus('sent');
    } catch {
      setStatus('failed');
    }
  }
  return (
    <>
      <Action label={action} icon="external" click={open} />
      <dialog ref={modal} aria-label="YouTube rating" className="cv-confirm">
        <h2>{action}</h2>
        <p>
          Google will ask you to authorize your YouTube account. This changes your personal rating
          and Likes playlist. Public counts stay the same.
        </p>
        {status === 'failed' && (
          <p role="alert">
            Couldn’t confirm the YouTube rating. Check your Google account and client ID. Your local
            rating is unchanged.
          </p>
        )}
        {status === 'sent' && <p role="status">YouTube accepted your rating.</p>}
        <div className="cv-pl-actions">
          {status === 'ready' && <button onClick={submit}>Continue with Google</button>}
          {status === 'loading' && <span>Loading Google sign-in…</span>}
          {status === 'sending' && <span>Waiting for Google…</span>}
          <button onClick={() => modal.current?.close()}>Close</button>
        </div>
      </dialog>
    </>
  );
}

function PersonalRating({ video }: { video: VideoResponseType }) {
  const [rating, setRating] = useState<Rating>(video.my_rating ?? 'none');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const client = localStorage.getItem('channelvault.youtubeClient') || '';
  async function vote(value: Rating) {
    if (busy) return;
    const next = value === rating ? 'none' : value;
    setBusy(true);
    try {
      const response = await APIClient<{ rating: Rating }>(
        '/api/video/' + encodeURIComponent(video.youtube_id) + '/rating/',
        { method: 'POST', body: { rating: next } },
      );
      if (response.status !== 200 || response.data?.rating !== next) throw Error();
      setRating(next);
      setNotice(
        next === 'none' ? 'Rating cleared in ChannelVault.' : 'Rating saved in ChannelVault.',
      );
    } catch {
      setNotice('Could not confirm your rating. Reload to check.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <div className="cv-votes" role="group" aria-label="Your ChannelVault rating">
        <Action
          label="Like"
          title="Like in ChannelVault"
          icon="thumb"
          pressed={rating === 'like'}
          disabled={busy}
          click={() => vote('like')}
        />
        <Action
          label="Dislike"
          title="Dislike in ChannelVault"
          icon="thumb"
          pressed={rating === 'dislike'}
          disabled={busy}
          click={() => vote('dislike')}
        />
      </div>
      {validClientId(client) && !busy && (
        <YoutubeVote key={rating} client={client} id={video.youtube_id} rating={rating} />
      )}
      {notice && (
        <span className="cv-video-note" role="status">
          {notice}
        </span>
      )}
    </>
  );
}

const scopes = [
  ['details', 'Details only', 'Update title, description, tags, likes and views.'],
  ['comments', 'Comments only', 'Use the comment limit for this channel.'],
  ['all', 'Refresh all', 'Refresh metadata, artwork, chapters and enabled comments.'],
] as const;
function RefreshVideo({ id, onDone }: { id: string; onDone: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  const [job, setJob] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState('');
  const { refresh } = useContext(ActivityContext);
  useEffect(() => {
    if (!job) return;
    let active = true;
    let attempts = 0;
    let timer: number;
    async function check() {
      try {
        const result = await APIClient<{ events?: { stage: string }[] }>(
          '/api/task/history/?' + new URLSearchParams({ job }),
        );
        if (!active) return;
        const ended = result.data?.events?.find(e =>
          ['done', 'failed', 'cancelled', 'skipped'].includes(e.stage),
        );
        if (ended) {
          if (ended.stage === 'done') onDone();
          return;
        }
      } catch {
        return;
      }
      if (++attempts < 60) timer = window.setTimeout(check, 3000);
    }
    timer = window.setTimeout(check, 3000);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [job, onDone]);
  async function start(scope: string) {
    if (pending) return;
    setPending(true);
    setError('');
    try {
      const result = await APIClient<{ task_id: string }>('/api/refresh/?scope=' + scope, {
        method: 'POST',
        body: { video: [id] },
      });
      if (!result.data?.task_id) {
        setError(result.error?.error || 'Check Jobs before retrying.');
        return;
      }
      setJob(result.data.task_id);
      ref.current?.close();
      refresh();
    } catch {
      setError('Could not confirm the request. Check Jobs before retrying.');
    } finally {
      setPending(false);
    }
  }
  return (
    <>
      <Action
        label="Refresh"
        icon="refresh"
        click={() => {
          setError('');
          ref.current?.showModal();
        }}
        disabled={pending}
      />
      {job && (
        <Link className="cv-video-note" to={Routes.Jobs + '?job=' + encodeURIComponent(job)}>
          View refresh job
        </Link>
      )}
      <dialog ref={ref} className="cv-confirm" aria-label="Refresh video">
        <h2>Refresh video</h2>
        {scopes.map(([value, title, detail]) => (
          <button
            className="cv-refresh-choice"
            key={value}
            disabled={pending}
            onClick={() => start(value)}
          >
            <strong>{title}</strong>
            <small>{detail}</small>
          </button>
        ))}
        {error && <p role="alert">{error}</p>}
        <button disabled={pending} onClick={() => ref.current?.close()}>
          Cancel
        </button>
      </dialog>
    </>
  );
}

type Props = { video: VideoResponseType; add: () => void; remove: () => void; reload: () => void };
export default function PlaybackActions({ video, add, remove, reload }: Props) {
  const admin = useIsAdmin();
  const mode = localStorage.getItem('channelvault.actions') || 'both';
  return (
    <div className="cv-video-tools" data-display={mode} role="group" aria-label="Video actions">
      <PersonalRating video={video} />
      <Action label="Add to playlist" icon="addToList" click={add} />
      <a
        className="cv-video-action"
        aria-label="Download file"
        title="Download file"
        download=""
        href={getApiUrl() + video.media_url}
      >
        <VaultIcon name="downloads" />
        <span>Download file</span>
      </a>
      {admin && (
        <>
          <ExportAudio id={video.youtube_id} title={video.title} />
          <RefreshVideo id={video.youtube_id} onDone={reload} />
          <Action label="Delete video" icon="trash" click={remove} />
        </>
      )}
    </div>
  );
}
