import {
  createContext,
  useCallback,
  useContext,
  useLayoutEffect,
  useState,
  type ReactNode,
} from 'react';
import { Link, useLocation, useNavigate, useParams, type Location } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import type { Playback } from '../functions/playlistPlayback';
import VideoPage from '../pages/Video';
import InlinePlayer from './EmbeddableVideoPlayer';
import './PlaybackHost.css';

export type WatchTarget = {
  videoId: string;
  inline: boolean;
  location: Location;
};

const Register = createContext<(target: WatchTarget) => void>(() => {});

// Inline pages register only after their own availability checks have passed.
export function PlaybackRequest({ videoId }: { videoId?: string | null }) {
  const register = useContext(Register);
  const location = useLocation();
  const params = useParams();
  const id = videoId === undefined ? params.videoId : videoId;
  useLayoutEffect(() => {
    if (id) register({ videoId: id, inline: videoId !== undefined, location });
  }, [id, videoId, location, register]);
  return null;
}

// Keep one media subtree under the authenticated shell. A route change only
// changes its layout. Reparenting the video would interrupt buffered playback.
export default function PlaybackHost({ children }: { children: ReactNode }) {
  const [target, setTarget] = useState<WatchTarget & { title?: string }>();
  const title = target?.title;
  const current = useLocation();
  const navigate = useNavigate();
  const mini = target && target.location.key !== current.key;
  const close = useCallback(() => {
    setTarget(undefined);
  }, []);
  const register = useCallback((next: WatchTarget) => {
    setTarget(previous => {
      if (previous?.videoId !== next.videoId || previous.inline !== next.inline) return next;
      return { ...next, title: previous.title };
    });
  }, []);
  const advance = (
    videoId: string,
    state: { playback?: Playback; playlistIdForAutoplay?: string },
  ) => {
    const pathname = Routes.Video(videoId);
    if (!mini) {
      navigate(pathname, { replace: !!state.playback, state });
      return;
    }
    // Continue the queue without navigating away from the page being browsed.
    setTarget({
      videoId,
      inline: false,
      title: 'Loading next video…',
      location: { pathname, state, search: '', hash: '', key: 'mini' },
    });
  };

  return (
    <Register.Provider value={register}>
      {target && (!mini || title) && (
        <div
          className={mini ? 'cv-mini' : undefined}
          onPlayCapture={event => {
            if (!(event.target instanceof HTMLVideoElement)) return;
            const name = event.target.dataset.title || 'Now playing';
            if (name !== title) setTarget({ ...target, title: name });
          }}
        >
          {mini && (
            <div className="cv-mini-bar">
              <Link
                aria-label={'Expand player · ' + title}
                to={target.location}
                state={target.location.state}
              >
                <span>{title}</span>
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="M5 19 19 5M6 5h13v13" />
                </svg>
              </Link>
              <button type="button" onClick={close} aria-label="Close mini player">
                <svg viewBox="0 0 24 24" aria-hidden="true">
                  <path d="m5 5 14 14M5 19 19 5" />
                </svg>
              </button>
            </div>
          )}
          {target.inline ? (
            <InlinePlayer
              startAt={new URLSearchParams(target.location.search).get('t')}
              videoId={target.videoId}
              close={close}
              mini={!!mini}
            />
          ) : (
            <VideoPage target={target} mini={!!mini} advance={advance} close={close} />
          )}
        </div>
      )}
      {children}
    </Register.Provider>
  );
}
