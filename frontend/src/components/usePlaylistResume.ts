import { useLayoutEffect, useState, type RefObject } from 'react';
import { savePlaylistResume } from '../api/actions/savePlaylistResume';
import { bookmark, stepPlayback, type Playback } from '../functions/playlistPlayback';

export function usePlaylistResume(
  player: RefObject<HTMLVideoElement | null>,
  ready: boolean,
  queue?: Playback,
) {
  const [failed, setFailed] = useState(false);
  useLayoutEffect(() => {
    const media = player.current;
    if (!queue || !ready || !media) return;
    let started = !media.paused;
    let last = -1;
    let disposed = false;
    const write = (next?: Playback, time = 0) => {
      void savePlaylistResume(queue.id, next && bookmark(next, time)).then(ok => {
        if (!disposed) setFailed(!ok);
      });
    };
    const save = () => {
      if (!started || media.ended || !Number.isFinite(media.currentTime)) return;
      const seconds = Math.floor(media.currentTime);
      if (seconds === last) return;
      last = seconds;
      write(queue, seconds);
    };
    const play = () => {
      started = true;
      save();
    };
    const tick = () => {
      if (Math.abs(media.currentTime - last) >= 10) save();
    };
    const end = () => {
      started = false;
      last = -1;
      write(stepPlayback(queue, 1));
    };
    const hide = () => {
      if (document.hidden) save();
    };
    const controller = new AbortController();
    const { signal } = controller;
    media.addEventListener('playing', play, { signal });
    media.addEventListener('timeupdate', tick, { signal });
    media.addEventListener('pause', save, { signal });
    media.addEventListener('seeked', save, { signal });
    media.addEventListener('ended', end, { signal });
    window.addEventListener('pagehide', save, { signal });
    document.addEventListener('visibilitychange', hide, { signal });
    if (!media.paused) save();
    return () => {
      disposed = true;
      controller.abort();
      save();
    };
  }, [queue, player, ready]);
  return failed;
}
