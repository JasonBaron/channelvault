import { useEffect, useState, type ReactNode } from 'react';
import { loadAudio } from '../api/actions/loadAudio';
import useIsAdmin from '../functions/useIsAdmin';

// Mount only the requested track. Never start a fallback video automatically.
export default function PlaylistAudio({
  id,
  children,
  video,
}: {
  id?: string;
  children: (url?: string) => ReactNode;
  video: () => void;
}) {
  const admin = useIsAdmin();
  const [source, setSource] = useState<string>();
  const [error, setError] = useState('');
  const [attempt, retry] = useState(0);
  useEffect(() => {
    if (!id || !admin) return;
    const controller = new AbortController();
    let url = '';
    loadAudio(id, controller.signal)
      .then(({ data }) => {
        if (controller.signal.aborted) return;
        if (!document.createElement('video').canPlayType(data.type))
          throw Error('This browser cannot play the audio track.');
        url = URL.createObjectURL(data);
        setSource(url);
      })
      .catch(reason => {
        if (!controller.signal.aborted)
          setError(reason instanceof Error ? reason.message : 'Could not prepare audio.');
      });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [id, admin, attempt]);
  if (!id) return children();
  if (source && admin && !error)
    return (
      <div
        onErrorCapture={event => {
          if (event.target instanceof HTMLMediaElement && event.target.error)
            setError('The audio track could not be played.');
        }}
      >
        {children(source)}
      </div>
    );
  return (
    <div className="boxed-content cv-pl-actions">
      {admin && !error ? (
        <p role="status">Preparing audio…</p>
      ) : (
        <>
          <p role="alert">{admin ? error : 'Audio export requires an administrator.'}</p>
          {admin && (
            <button
              onClick={() => {
                setError('');
                setSource(undefined);
                retry(value => value + 1);
              }}
            >
              Retry audio
            </button>
          )}
        </>
      )}
      <button onClick={video}>Switch to video</button>
    </div>
  );
}
