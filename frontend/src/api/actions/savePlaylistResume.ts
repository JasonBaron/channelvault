import APIClient from '../../functions/APIClient';
import type { Bookmark } from '../../functions/playlistPlayback';

// Keep writes in playback order when the next episode starts immediately.
const writes = new Map<string, Promise<boolean>>();
export function pendingBookmark(id: string) {
  return writes.get(id);
}

export function savePlaylistResume(id: string, value?: Bookmark) {
  const send = async () => {
    try {
      const result = await APIClient('/api/playlist/' + encodeURIComponent(id) + '/resume/', {
        method: value ? 'POST' : 'DELETE',
        body: value,
        keepalive: !value?.order || value.order.length < 3000,
        signal: AbortSignal.timeout(8000),
      });
      return result.status === 204;
    } catch {
      return false;
    }
  };
  const next = writes.get(id)?.then(send) ?? send();
  writes.set(id, next);
  void next.then(() => {
    if (writes.get(id) === next) writes.delete(id);
  });
  return next;
}
