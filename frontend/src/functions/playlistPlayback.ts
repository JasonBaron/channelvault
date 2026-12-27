import type { PlaylistType } from '../api/loader/loadPlaylistById';

export type Playback = {
  id: string;
  name: string;
  ids: string[];
  position: number;
  shuffled: boolean;
};

// The playlist response includes every entry in playback order, even when
// the page of video cards is filtered or paginated.
export function startPlayback(
  playlist: PlaylistType,
  shuffled: boolean,
  selection?: string[],
): Playback {
  const selected = selection && new Set(selection);
  const ids = playlist.playlist_entries
    .filter(
      e =>
        e.availability === 'saved' &&
        e.downloaded &&
        e.youtube_id &&
        (!selected || selected.has(e.youtube_id)),
    )
    .map(e => e.youtube_id);
  if (shuffled) {
    for (let i = ids.length - 1; i > 0; i--) {
      const j = Math.floor(Math.random() * (i + 1));
      [ids[i], ids[j]] = [ids[j], ids[i]];
    }
  }
  return { id: playlist.playlist_id, name: playlist.playlist_name, ids, position: 0, shuffled };
}

export function stepPlayback(queue: Playback, delta: 1 | -1) {
  const position = queue.position + delta;
  if (!queue.ids[position]) return;
  return { ...queue, position };
}

export function playbackState(playback: Playback | undefined, videoId: string) {
  if (!playback) return;
  const position = playback.ids.indexOf(videoId);
  if (position < 0) return;
  return { playback: { ...playback, position } };
}
