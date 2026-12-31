import type { PlaylistType } from '../api/loader/loadPlaylistById';

export type Playback = {
  id: string;
  name: string;
  ids: string[];
  position: number;
  shuffled: boolean;
  selected?: boolean;
  audio?: boolean;
  offset?: number;
  paused?: boolean;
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
  return {
    id: playlist.playlist_id,
    name: playlist.playlist_name,
    ids,
    position: 0,
    shuffled,
    selected: !!selection,
  };
}

export function stepPlayback(queue: Playback, delta: 1 | -1) {
  const position = queue.position + delta;
  if (!queue.ids[position]) return;
  const next = { ...queue, position };
  if (queue.offset !== undefined) next.offset = 0;
  if (queue.paused !== undefined) next.paused = false;
  return next;
}

export function playbackState(playback: Playback | undefined, videoId: string) {
  if (!playback) return;
  const position = playback.ids.indexOf(videoId);
  if (position < 0) return;
  return { playback: { ...playback, position } };
}

export type Bookmark = {
  video: string;
  position: number;
  following?: string;
  seconds: number;
  audio: boolean;
  shuffled: boolean;
  order?: string[];
};

export function bookmark(queue: Playback, seconds: number): Bookmark {
  const { ids, position, shuffled, selected, audio } = queue;
  return {
    video: ids[position],
    position,
    following: ids[position + 1],
    seconds: Math.max(0, Math.floor(seconds)),
    audio: !!audio,
    shuffled,
    // Sequential playback follows edits to the playlist. Custom runs keep
    // their own order, limited to titles that are still available.
    order: shuffled || selected ? ids : undefined,
  };
}

export function resumePlayback(current: Playback, saved?: Bookmark): Playback | undefined {
  if (!saved) return;
  const playable = new Set(current.ids);
  if (saved.order) {
    const ids = saved.order.filter(id => playable.has(id));
    const position = saved.order.slice(0, saved.position).filter(id => playable.has(id)).length;
    if (!ids[position]) return;
    return {
      ...current,
      ids,
      position,
      selected: true,
      shuffled: saved.shuffled,
      audio: saved.audio,
      offset: ids[position] === saved.video ? saved.seconds : 0,
    };
  }
  const { ids } = current;
  const same = ids[saved.position] === saved.video;
  let position = same ? saved.position : ids.indexOf(saved.video);
  if (position < 0 && saved.following) position = ids.indexOf(saved.following);
  if (position < 0) return;
  return {
    ...current,
    position,
    audio: saved.audio,
    offset: ids[position] === saved.video ? saved.seconds : 0,
  };
}

// History always opens the requested video, even when the bookmark moved.
export function queueForVideo(playlist: PlaylistType, id: string, offset?: number) {
  const current = startPlayback(playlist, false);
  const saved = resumePlayback(current, playlist.resume);
  if (saved && saved.ids[saved.position] === id) return { ...saved, offset };
  const position = current.ids.indexOf(id);
  if (position < 0) return;
  return { ...current, position, offset };
}
