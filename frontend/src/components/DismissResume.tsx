import { useState } from 'react';
import APIClient from '../functions/APIClient';
import VaultIcon from './VaultIcon';

type Props = { id: string; title: string; onHidden: (id: string) => void };

export default function DismissResume({ id, title, onHidden }: Props) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  return (
    <>
      <button
        type="button"
        className="cv-dismiss"
        disabled={busy}
        aria-label={'Remove ' + title + ' from Continue watching'}
        title="Remove from Continue watching. Keep playback position and history."
        onClick={async () => {
          setBusy(true);
          setError(false);
          try {
            const response = await APIClient('/api/video/' + id + '/progress/', {
              method: 'PATCH',
            });
            if (response.status === 204) onHidden(id);
            else setError(true);
          } catch {
            setError(true);
          } finally {
            setBusy(false);
          }
        }}
      >
        <VaultIcon name="close" />
      </button>
      {error && (
        <span className="cv-dismiss-error" role="alert">
          Could not hide video. Try again.
        </span>
      )}
    </>
  );
}
