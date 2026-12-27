import { useState } from 'react';
import updateWatchedState from '../api/actions/updateWatchedState';
import './WatchStatus.css';

export function Eye({ watched }: { watched: boolean }) {
  return (
    <svg
      aria-hidden="true"
      viewBox="0 0 24 24"
      width="20"
      height="20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.9"
      strokeLinecap="round"
    >
      <path d="M2 12Q12 -4 22 12Q12 28 2 12Z" />
      <circle cx="12" cy="12" r="3" />
      {!watched && <path d="M3 3L21 21" />}
    </svg>
  );
}

type Props = { id: string; title: string; watched: boolean; onDone: () => void };

export default function WatchedCheckBox({ id, title, watched, onDone }: Props) {
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const label = watched ? 'Mark as unwatched' : 'Mark as watched';
  async function toggle() {
    if (busy) return;
    setBusy(true);
    setFailed(false);
    try {
      const result = await updateWatchedState({ id, is_watched: !watched });
      if (result.status !== 200 || result.error) throw Error();
      onDone();
    } catch {
      setFailed(true);
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <button
        className="cv-eye"
        type="button"
        disabled={busy}
        aria-pressed={watched}
        title={label}
        aria-label={label + ' · ' + title}
        onClick={toggle}
      >
        <Eye watched={watched} />
      </button>
      {failed && <span role="alert">Couldn’t update watch status.</span>}
    </>
  );
}
