import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import APIClient from '../functions/APIClient';
import formatTime from '../functions/formatTime';
import { resumeUrl } from '../functions/resumeUrl';
import VaultIcon from './VaultIcon';

type Entry = {
  id: string;
  title: string;
  playlist: string;
  position: number;
  last_played: number;
  duration: number;
  finished: boolean;
  available: boolean;
};
type History = { items: Entry[]; total: number; more?: boolean };

function HistoryPage({
  page,
  partial,
  change,
}: {
  page: number;
  partial: boolean;
  change: (page: number) => void;
}) {
  const [history, setHistory] = useState<History | null>();
  useEffect(() => {
    const controller = new AbortController();
    void APIClient<History>(`/api/video/history/?page=${page}&partial=${partial}`, {
      signal: controller.signal,
    })
      .then(({ status, data }) => {
        if (controller.signal.aborted) return;
        const valid = status === 200 && Array.isArray(data?.items);
        setHistory(valid ? data : null);
      })
      .catch(() => {
        if (!controller.signal.aborted) setHistory(null);
      });
    return () => controller.abort();
  }, [page, partial]);

  if (history === undefined) return <p role="status">Loading history…</p>;
  if (!history) return <p role="alert">Could not load watch history. Close and reopen to retry.</p>;
  return (
    <>
      {!history.items.length && (
        <p>{partial ? 'No videos in progress.' : 'No playback history yet.'}</p>
      )}
      <ul>
        {history.items.map(item => (
          <li key={item.id}>
            <div>
              <strong>{item.title}</strong>
              <small>
                {item.finished
                  ? 'Finished'
                  : formatTime(item.position) +
                    (item.duration ? ' of ' + formatTime(item.duration) : '')}
                {item.last_played > 0 && ' · ' + new Date(item.last_played * 1000).toLocaleString()}
                {item.playlist && ' · Playlist'}
              </small>
            </div>
            {item.available ? (
              <div className="cv-history-actions">
                {!item.finished && (
                  <Link to={resumeUrl(item.id, item.position, item.playlist)}>Resume</Link>
                )}
                <Link to={resumeUrl(item.id, 0, item.playlist)}>
                  {item.finished ? 'Replay' : 'Start over'}
                </Link>
              </div>
            ) : (
              <small>Unavailable</small>
            )}
          </li>
        ))}
      </ul>
      {(history.more || page > 1) && (
        <div className="cv-history-actions">
          <button type="button" disabled={page === 1} onClick={() => change(page - 1)}>
            Previous
          </button>
          <span>
            Page {page} · {history.total} videos
          </span>
          <button type="button" disabled={!history.more} onClick={() => change(page + 1)}>
            Next
          </button>
        </div>
      )}
    </>
  );
}

export default function WatchHistory() {
  const dialog = useRef<HTMLDialogElement>(null);
  const [open, setOpen] = useState(false);
  const [page, setPage] = useState(1);
  const [partial, setPartial] = useState(false);
  return (
    <>
      <button
        className="cv-history-open"
        type="button"
        onClick={() => {
          setPage(1);
          setOpen(true);
          dialog.current?.showModal();
        }}
      >
        <VaultIcon name="history" />
        Watch history
      </button>
      <dialog
        className="cv-confirm cv-history"
        ref={dialog}
        aria-label="Watch history"
        onClose={() => setOpen(false)}
      >
        <div className="cv-heading">
          <h2>Watch history</h2>
          <button type="button" onClick={() => dialog.current?.close()}>
            Close
          </button>
        </div>
        <label>
          <input
            type="checkbox"
            name="partial"
            checked={partial}
            onChange={e => {
              setPartial(e.target.checked);
              setPage(1);
            }}
          />{' '}
          In progress only
        </label>
        {open && (
          <HistoryPage key={page + ':' + partial} page={page} partial={partial} change={setPage} />
        )}
      </dialog>
    </>
  );
}
