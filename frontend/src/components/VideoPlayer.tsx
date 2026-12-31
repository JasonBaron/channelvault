import updateVideoProgressById from '../api/actions/updateVideoProgressById';
import { SponsorBlockSegmentType, SponsorBlockType } from '../pages/Video';
import {
  Dispatch,
  Fragment,
  SetStateAction,
  SyntheticEvent,
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from 'react';
import type { Playback } from '../functions/playlistPlayback';
import { usePlaylistResume } from './usePlaylistResume';
import { useListen } from './useListen';
import useIsAdmin from '../functions/useIsAdmin';
import VaultIcon from './VaultIcon';
import PlaybackSurface from './PlaybackSurface';
import formatTime from '../functions/formatTime';
import getApiUrl from '../configuration/getApiUrl';
import { useKeyPress } from '../functions/useKeypressHook';
import { VideoResponseType } from '../api/loader/loadVideoById';

const VIDEO_PLAYBACK_SPEEDS = [0.25, 0.5, 0.75, 1, 1.25, 1.5, 1.75, 2, 2.25, 2.5, 2.75, 3];

type VideoTag = SyntheticEvent<HTMLVideoElement, Event>;

export type SkippedSegmentType = {
  from: number;
  to: number;
};

export type SponsorSegmentsSkippedType = Record<string, SkippedSegmentType>;

type Subtitle = {
  name: string;
  source: string;
  lang: string;
  media_url: string;
};

type SubtitlesProp = {
  subtitles: Subtitle[];
};

const Subtitles = ({ subtitles }: SubtitlesProp) => {
  return subtitles.map((subtitle: Subtitle) => {
    let label = subtitle.name;

    if (subtitle.source === 'auto') {
      label += ' - auto';
    }

    return (
      <track
        key={subtitle.name}
        label={label}
        kind="subtitles"
        srcLang={subtitle.lang}
        src={`${getApiUrl()}${subtitle.media_url}`}
      />
    );
  });
};

const handleTimeUpdate =
  (
    youtubeId: string,
    watched: boolean,
    checkpoint: { current: number },
    playlistId?: string,
    sponsorBlock?: SponsorBlockType,
    setSponsorSegmentSkipped?: Dispatch<SetStateAction<SponsorSegmentsSkippedType>>,
    onWatchStateChanged?: (status: boolean) => void,
  ) =>
  async (videoTag: VideoTag) => {
    const currentTime = Number(videoTag.currentTarget.currentTime);

    if (sponsorBlock && sponsorBlock.segments) {
      sponsorBlock.segments.forEach((segment: SponsorBlockSegmentType) => {
        const actionType = segment.actionType;
        const doSkip = actionType == 'skip';
        const [from, to] = segment.segment;

        if (doSkip && currentTime >= from && currentTime <= from + 0.3) {
          videoTag.currentTarget.currentTime = to;

          setSponsorSegmentSkipped?.((segments: SponsorSegmentsSkippedType) => {
            return { ...segments, [segment.UUID]: { from, to } };
          });
        }

        if (currentTime > to + 10) {
          setSponsorSegmentSkipped?.((segments: SponsorSegmentsSkippedType) => {
            return { ...segments, [segment.UUID]: { from: 0, to: 0 } };
          });
        }
      });
    }

    const media = videoTag.currentTarget;
    if (!media.paused && !media.ended && Math.abs(currentTime - checkpoint.current) >= 10) {
      checkpoint.current = currentTime;
      const videoProgressResponse = await updateVideoProgressById({
        youtubeId,
        currentProgress: currentTime,
        playlistId,
      }).catch(() => undefined);

      const { data: videoProgressResponseData } = videoProgressResponse ?? {};

      if (videoProgressResponseData?.watched && watched !== videoProgressResponseData.watched) {
        onWatchStateChanged?.(true);
      }
    }
  };

// A new play event takes ownership from other players in this tab or another tab.
let currentPlayer: HTMLVideoElement | undefined;
const playbackChannel =
  typeof BroadcastChannel === 'function'
    ? new BroadcastChannel('channelvault.playback')
    : undefined;
playbackChannel?.addEventListener('message', () => currentPlayer?.pause());

function claimPlayback(element: HTMLVideoElement) {
  if (!element.isConnected) {
    element.pause();
    return;
  }
  if (element.paused) return;
  if (currentPlayer !== element) currentPlayer?.pause();
  currentPlayer = element;
  playbackChannel?.postMessage('playing');
}

// React can reattach a ref during the same commit. Only stop detached media.
function pauseIfRemoved(element: HTMLVideoElement) {
  queueMicrotask(() => {
    if (element.isConnected) return;
    if (currentPlayer === element) currentPlayer = undefined;
    // Cancel pending autoplay and network activity as well as playing audio.
    element.autoplay = false;
    element.pause();
    element.removeAttribute('src');
    element.querySelectorAll('source').forEach(source => source.removeAttribute('src'));
    element.load();
  });
}

type VideoPlayerProps = {
  startAt: string | null;
  queue?: Playback;
  audioSource?: string;
  changeMode?: (time: number, paused: boolean) => void;
  video: VideoResponseType;
  sponsorBlock?: SponsorBlockType;
  embed?: boolean;
  autoplay?: boolean;
  onWatchStateChanged?: (status: boolean) => void;
  onVideoEnd?: () => void;
  seekToTimestamp?: number;
  setSeekToTimestamp?: (timestamp: number | undefined) => void;
};

const VideoPlayer = ({
  queue,
  audioSource,
  changeMode,
  video,
  sponsorBlock,
  embed,
  autoplay = false,
  onWatchStateChanged,
  onVideoEnd,
  seekToTimestamp,
  setSeekToTimestamp,
  startAt,
}: VideoPlayerProps) => {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const admin = useIsAdmin();
  const listen = useListen(videoRef, video.youtube_id, video.media_url);
  const audioFile =
    video.streams?.some(s => s.type === 'audio') && !video.streams.some(s => s.type === 'video');
  const canListen =
    !embed &&
    admin &&
    !audioFile &&
    (!video.streams?.length || video.streams.some(s => s.type === 'audio'));
  const [ready, setReady] = useState(false);
  const resumeFailed = usePlaylistResume(videoRef, ready, queue);
  const [preferences] = useState(() => {
    const volume = Number(localStorage.getItem('playerVolume') ?? 1);
    const rate = Number(localStorage.getItem('playerSpeed') || 1);
    return {
      volume: volume >= 0 && volume <= 1 ? volume : 1,
      rate: VIDEO_PLAYBACK_SPEEDS.includes(rate) ? rate : 1,
    };
  });

  const [skippedSegments, setSkippedSegments] = useState<SponsorSegmentsSkippedType>({});
  const [isMuted, setIsMuted] = useState(false);
  const [playbackSpeedIndex, setPlaybackSpeedIndex] = useState(
    VIDEO_PLAYBACK_SPEEDS.indexOf(preferences.rate),
  );
  const [lastSubtitleTrack, setLastSubtitleTrack] = useState(0);
  const [showHelpDialog, setShowHelpDialog] = useState(false);
  const [showInfoDialog, setShowInfoDialog] = useState(false);
  const [infoDialogContent, setInfoDialogContent] = useState('');
  const [isTheaterMode, setIsTheaterMode] = useState(false);

  const checkpoint = useRef(0);
  const videoId = video.youtube_id;
  const videoUrl = video.media_url;
  const playlistId = queue?.id;
  useEffect(() => {
    const media = videoRef.current;
    if (!media || !ready) return;
    const saveOnExit = () => {
      const seconds = media.currentTime;
      if (media.ended || media.paused || seconds <= 5 || !Number.isFinite(seconds)) return;
      if (seconds === checkpoint.current) return;
      checkpoint.current = seconds;
      void updateVideoProgressById({
        youtubeId: videoId,
        currentProgress: seconds,
        playlistId,
      }).catch(() => undefined);
    };
    window.addEventListener('pagehide', saveOnExit);
    return () => {
      window.removeEventListener('pagehide', saveOnExit);
      saveOnExit();
    };
  }, [ready, videoId, playlistId]);
  const videoThumbUrl = video.vid_thumb_url;
  const watched = video.player.watched;
  const videoSubtitles = video.subtitles;

  let videoSrcProgress = Number(video.player?.position) > 0 ? Number(video.player?.position) : '';

  if (queue?.offset !== undefined) videoSrcProgress = queue.offset;

  if (startAt !== null) {
    videoSrcProgress = startAt;
  }

  // A suspended render can start an autoplaying <source> before React commits
  // the video. Bind media only once the player can receive playback events.
  const initialSource = `${audioSource ?? getApiUrl() + videoUrl}#t=${videoSrcProgress}`;
  const attachPlayer = useCallback(
    (element: HTMLVideoElement | null) => {
      const previous = videoRef.current;
      videoRef.current = element;
      // Some player wrappers detach refs with null instead of calling cleanup.
      if (previous && previous !== element) pauseIfRemoved(previous);
      if (!element) return;
      element.volume = preferences.volume;
      // Reattaching a ref must not overwrite a live audio-only switch or seek.
      if (!element.hasAttribute('src')) element.src = initialSource;
      const onReady = () => {
        element.playbackRate = preferences.rate;
        setReady(true);
      };
      if (element.readyState >= HTMLMediaElement.HAVE_METADATA) onReady();
      else element.addEventListener('loadedmetadata', onReady, { once: true });
      return () => {
        element.removeEventListener('loadedmetadata', onReady);
        pauseIfRemoved(element);
        if (videoRef.current === element) videoRef.current = null;
      };
    },
    [initialSource, preferences],
  );

  const infoDialog = (content: string) => {
    setInfoDialogContent(content);
    setShowInfoDialog(true);

    setTimeout(() => {
      setShowInfoDialog(false);
      setInfoDialogContent('');
    }, 500);
  };

  useEffect(() => {
    if (!ready || seekToTimestamp === undefined || !videoRef.current) {
      return;
    }

    const videoDuration = videoRef.current.duration;
    if (Number.isNaN(videoDuration) || seekToTimestamp > videoDuration) {
      return;
    }

    videoRef.current.currentTime = seekToTimestamp;

    if (videoRef.current.paused) {
      void videoRef.current.play().catch(() => infoDialog('Press play to continue'));
    }
    if (setSeekToTimestamp) setSeekToTimestamp(undefined);
    window.scroll(0, 0);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [seekToTimestamp, ready]);

  useKeyPress('m', () => {
    setIsMuted(current => !current);
  });

  useKeyPress('p', () => {
    if (videoRef.current?.paused) {
      videoRef.current.play();
    } else {
      videoRef.current?.pause();
    }
  });

  useKeyPress('>', () => {
    const newSpeed = playbackSpeedIndex + 1;

    if (videoRef.current && VIDEO_PLAYBACK_SPEEDS[newSpeed]) {
      const speed = VIDEO_PLAYBACK_SPEEDS[newSpeed];
      videoRef.current.playbackRate = speed;

      setPlaybackSpeedIndex(newSpeed);
      infoDialog(`${speed}x`);
    }
  });

  useKeyPress('<', () => {
    const newSpeedIndex = playbackSpeedIndex - 1;

    if (videoRef.current && VIDEO_PLAYBACK_SPEEDS[newSpeedIndex]) {
      const speed = VIDEO_PLAYBACK_SPEEDS[newSpeedIndex];
      videoRef.current.playbackRate = speed;

      setPlaybackSpeedIndex(newSpeedIndex);
      infoDialog(`${speed}x`);
    }
  });

  useKeyPress('=', () => {
    const newSpeedIndex = 3;

    if (videoRef.current && VIDEO_PLAYBACK_SPEEDS[newSpeedIndex]) {
      const speed = VIDEO_PLAYBACK_SPEEDS[newSpeedIndex];
      videoRef.current.playbackRate = speed;

      setPlaybackSpeedIndex(newSpeedIndex);
      infoDialog(`${speed}x`);
    }
  });

  useKeyPress('f', () => {
    const target = videoRef.current?.closest('.videojs-player-skin') ?? videoRef.current;
    if (target?.requestFullscreen && !document.fullscreenElement) {
      target.requestFullscreen().catch(e => {
        console.error(e);
        infoDialog('Unable to enter fullscreen');
      });
    } else if (document.fullscreenElement) {
      document.exitFullscreen().catch(e => {
        console.error(e);
        infoDialog('Unable to exit fullscreen');
      });
    }
  });

  useKeyPress('c', () => {
    if (!videoRef.current) {
      return;
    }

    const tracks = [...videoRef.current.textTracks].filter(
      track => track.kind === 'subtitles' || track.kind === 'captions',
    );

    if (tracks.length === 0) {
      return;
    }

    const lastIndex = tracks.findIndex(x => x.mode === 'showing');
    const active = tracks[lastIndex];

    if (!active) {
      const track = tracks[lastSubtitleTrack - 1] ?? tracks[0];
      track.mode = 'showing';
    } else if (active) {
      active.mode = 'hidden';

      setLastSubtitleTrack(lastIndex + 1);
    }
  });

  useKeyPress('ArrowLeft', () => {
    const currentCurrentTime = videoRef.current?.currentTime;

    if (currentCurrentTime !== undefined && videoRef.current) {
      infoDialog('- 5 seconds');
      videoRef.current.currentTime = currentCurrentTime - 5;
    }
  });

  useKeyPress('ArrowRight', () => {
    const currentCurrentTime = videoRef.current?.currentTime;

    if (currentCurrentTime !== undefined && videoRef.current) {
      infoDialog('+ 5 seconds');
      videoRef.current.currentTime = currentCurrentTime + 5;
    }
  });

  useKeyPress('?', () => {
    setShowHelpDialog(current => {
      const next = !current;

      if (next) {
        setTimeout(() => {
          setShowHelpDialog(false);
        }, 3000);
      }

      return next;
    });
  });

  useKeyPress('t', () => {
    if (embed) {
      return;
    }

    setIsTheaterMode(current => {
      const next = !current;
      infoDialog(next ? 'Theater mode' : 'Normal mode');

      return next;
    });
  });

  useKeyPress('Escape', () => {
    if (embed) {
      return;
    }

    setIsTheaterMode(current => {
      if (!current) {
        return current;
      }

      infoDialog('Normal mode');

      return false;
    });
  });

  const endCallback = useRef(onVideoEnd);
  useLayoutEffect(() => {
    endCallback.current = onVideoEnd;
  }, [onVideoEnd]);

  const handleVideoEnd =
    (
      youtubeId: string,
      watched: boolean,
      setSponsorSegmentSkipped?: Dispatch<SetStateAction<SponsorSegmentsSkippedType>>,
    ) =>
    async (videoTag: VideoTag) => {
      const element = videoTag.currentTarget;
      const currentTime = Number(element.currentTime);

      const videoProgressResponse = await updateVideoProgressById({
        youtubeId,
        playlistId: queue?.id,
        ended: true,
        currentProgress: currentTime,
      }).catch(() => undefined);

      const videoProgressResponseData = videoProgressResponse?.data;

      if (videoProgressResponseData?.watched && watched !== videoProgressResponseData.watched) {
        onWatchStateChanged?.(true);
      }

      setSponsorSegmentSkipped?.((segments: SponsorSegmentsSkippedType) => {
        const keys = Object.keys(segments);

        keys.forEach(uuid => {
          segments[uuid] = { from: 0, to: 0 };
        });

        return segments;
      });

      // A slow progress write must not reopen a player we already left.
      if (element.isConnected && element === videoRef.current && element.ended)
        endCallback.current?.();
    };

  return (
    <>
      <div
        id="player"
        data-listening={!!audioSource || listen.active || audioFile}
        className={embed ? '' : `player-wrapper ${isTheaterMode ? 'theater-mode' : ''}`}
      >
        <div className={embed ? '' : `video-main ${isTheaterMode ? 'theater-mode' : ''}`}>
          <PlaybackSurface
            chapters={video.chapters}
            preview={
              !audioSource && video.preview_url ? getApiUrl() + video.preview_url : undefined
            }
            ref={attachPlayer}
            key={`${getApiUrl()}${videoUrl}`}
            poster={audioSource ? undefined : `${getApiUrl()}${videoThumbUrl}`}
            onVolumeChange={(videoTag: VideoTag) => {
              localStorage.setItem('playerVolume', videoTag.currentTarget.volume.toString());
            }}
            onRateChange={({ currentTarget }) => {
              const index = VIDEO_PLAYBACK_SPEEDS.indexOf(currentTarget.playbackRate);
              if (index !== -1) setPlaybackSpeedIndex(index);
              localStorage.setItem('playerSpeed', currentTarget.playbackRate.toString());
            }}
            onTimeUpdate={event =>
              handleTimeUpdate(
                videoId,
                watched,
                checkpoint,
                queue?.id,
                sponsorBlock,
                setSkippedSegments,
                onWatchStateChanged,
              )(event)
            }
            onPlay={event => claimPlayback(event.currentTarget)}
            onPause={async (videoTag: VideoTag) => {
              const currentTime = Number(videoTag.currentTarget.currentTime);

              if (currentTime <= 5 || videoTag.currentTarget.ended) return;

              await updateVideoProgressById({
                youtubeId: videoId,
                playlistId: queue?.id,
                currentProgress: currentTime,
              }).catch(() => undefined);
            }}
            onEnded={handleVideoEnd(videoId, watched)}
            autoPlay={autoplay && !listen.switched}
            width="100%"
            playsInline
            data-title={video.title}
            id="video-item"
            muted={isMuted}
            crossOrigin="use-credentials"
          >
            {!audioSource && videoSubtitles && <Subtitles subtitles={videoSubtitles} />}
          </PlaybackSurface>
          {(canListen || !!video.chapters?.length) && !isTheaterMode && (
            <div className="cv-chapters">
              {canListen && (
                <button
                  type="button"
                  className="cv-listen"
                  aria-pressed={!!audioSource || listen.active}
                  title="Play the first audio track only, up to 256 MiB"
                  onClick={() => {
                    const player = videoRef.current;
                    if (changeMode && player) changeMode(player.currentTime, player.paused);
                    else void listen.toggle();
                  }}
                  disabled={!ready || listen.busy}
                >
                  <VaultIcon name="audio" />
                  {listen.busy
                    ? 'Preparing…'
                    : audioSource || listen.active
                      ? 'Back to video'
                      : 'Listen'}
                </button>
              )}
              {!!video.chapters?.length && (
                <select
                  name="chapter"
                  aria-label="Jump to chapter"
                  disabled={!ready}
                  value=""
                  onChange={event => {
                    const player = videoRef.current;
                    if (!player || !event.target.value) return;
                    player.currentTime = Number(event.target.value);
                    if (player.paused)
                      void player.play().catch(() => infoDialog('Press play to continue'));
                  }}
                >
                  <option value="" disabled>
                    Jump to chapter ({video.chapters.length})
                  </option>
                  {video.chapters.map(({ startTime, text }, index) => (
                    <option key={startTime} value={startTime}>
                      {formatTime(startTime)} · {text || `Chapter ${index + 1}`}
                    </option>
                  ))}
                </select>
              )}
              {listen.message && <small role="status">{listen.message}</small>}
            </div>
          )}
        </div>
      </div>

      {resumeFailed && <p role="alert">Couldn’t save your playlist position.</p>}
      <dialog className="video-modal" open={showHelpDialog}>
        <div className="video-modal-text">
          <table className="video-modal-table">
            <tbody>
              <tr>
                <td>Show help</td>
                <td>?</td>
              </tr>
              <tr>
                <td>Toggle pause play</td>
                <td>p</td>
              </tr>
              <tr>
                <td>Toggle mute</td>
                <td>m</td>
              </tr>
              <tr>
                <td>Toggle fullscreen</td>
                <td>f</td>
              </tr>
              {!embed && (
                <>
                  <tr>
                    <td>Toggle theater mode</td>
                    <td>t</td>
                  </tr>
                  <tr>
                    <td>Exit theater mode</td>
                    <td>Esc</td>
                  </tr>
                </>
              )}
              <tr>
                <td>Toggle subtitles (if available)</td>
                <td>c</td>
              </tr>
              <tr>
                <td>Increase speed</td>
                <td>&gt;</td>
              </tr>
              <tr>
                <td>Decrease speed</td>
                <td>&lt;</td>
              </tr>
              <tr>
                <td>Reset speed</td>
                <td>=</td>
              </tr>
              <tr>
                <td>Back 5 seconds</td>
                <td>←</td>
              </tr>
              <tr>
                <td>Forward 5 seconds</td>
                <td>→</td>
              </tr>
            </tbody>
          </table>

          <form className="video-modal-form" method="dialog">
            <button type="submit">Close</button>
          </form>
        </div>
      </dialog>

      <dialog className="video-modal" open={showInfoDialog}>
        <div className="video-modal-text">{infoDialogContent}</div>
      </dialog>

      <div className="sponsorblock" id="sponsorblock">
        {sponsorBlock?.is_enabled && (
          <>
            {sponsorBlock.segments.length == 0 && (
              <p>
                No SponsorBlock timestamps available. Playback continues without automatic skips.
              </p>
            )}
            {sponsorBlock.has_unlocked && (
              <h4>
                This video has unlocked sponsor segments. Go to{' '}
                <u>
                  <a
                    href={`https://www.youtube.com/watch?v=${videoId}`}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    this video on YouTube
                  </a>
                </u>{' '}
                and vote on the segments using the{' '}
                <u>
                  <a href="https://sponsor.ajay.app/" target="_blank" rel="noopener noreferrer">
                    SponsorBlock
                  </a>
                </u>{' '}
                extension.
              </h4>
            )}

            {Object.values(skippedSegments).map(({ from, to }, index) => {
              return (
                <Fragment key={`${from}-${to}-${index}`}>
                  {from !== 0 && to !== 0 && (
                    <h3>
                      Skipped sponsor segment from {formatTime(from)} to {formatTime(to)}.
                    </h3>
                  )}
                </Fragment>
              );
            })}
          </>
        )}
      </div>
    </>
  );
};

export default VideoPlayer;
