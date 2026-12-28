import { useEffect, useRef, useState, type RefObject } from 'react';
import { loadAudio } from '../api/actions/loadAudio';
import getApiUrl from '../configuration/getApiUrl';

// Reuse the page's player, progress handlers and chapter picker. The original
// keeps playing while the server copies the audio track.
export function useListen(ref: RefObject<HTMLVideoElement | null>, id: string, path: string) {
  const [active, setActive] = useState(false);
  const [switched, setSwitched] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const request = useRef<AbortController | null>(null);
  const audio = useRef('');

  useEffect(
    () => () => {
      request.current?.abort();
      if (audio.current) URL.revokeObjectURL(audio.current);
      audio.current = '';
    },
    [id, path],
  );

  async function toggle() {
    const player = ref.current;
    if (!player || busy) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    const { signal } = controller;
    setBusy(true);
    setMessage('');
    try {
      if (!active) {
        const { data } = await loadAudio(id, signal);
        if (signal.aborted || !player.isConnected || player !== ref.current || player.ended) return;
        if (!player.canPlayType(data.type))
          throw Error('This browser cannot play this audio format.');
        audio.current = URL.createObjectURL(data);
      }
      const time = player.currentTime;
      const resume = !player.paused;
      const speed = player.playbackRate;
      const original = getApiUrl() + path;
      const switchTo = (listening: boolean) => {
        player.pause();
        player.autoplay = false;
        setSwitched(true);
        setActive(listening);
        const restore = () => {
          player.removeEventListener('error', failed);
          player.currentTime = Math.min(time, player.duration);
          player.playbackRate = speed;
          if (!listening) {
            URL.revokeObjectURL(audio.current);
            audio.current = '';
          }
          setBusy(false);
        };
        const failed = () => {
          player.removeEventListener('loadedmetadata', restore);
          if (listening) {
            setMessage('Audio unavailable. Returning to video.');
            switchTo(false);
          } else {
            setBusy(false);
            setMessage('Could not reload the video. Refresh the page to retry.');
          }
        };
        player.addEventListener('loadedmetadata', restore, { once: true, signal });
        player.addEventListener('error', failed, { once: true, signal });
        player.src = listening ? audio.current : original;
        player.load();
        if (resume)
          void player.play().catch(() => {
            if (!signal.aborted && player.paused) setMessage('Press play to continue.');
          });
      };
      switchTo(!active);
    } catch (error) {
      if (!signal.aborted)
        setMessage(error instanceof Error ? error.message : 'Could not prepare audio.');
    } finally {
      if (!signal.aborted && !audio.current) setBusy(false);
    }
  }

  return { active, switched, busy, message, toggle };
}
