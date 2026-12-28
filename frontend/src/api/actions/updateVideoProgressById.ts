import APIClient from '../../functions/APIClient';

type VideoProgressResponseType = {
  watched: boolean;
  duration: number;
  duration_str: string;
  watched_date: number;
  position: number;
  youtube_id: string;
};

type VideoProgressProp = {
  youtubeId: string;
  currentProgress: number;
  playlistId?: string;
  ended?: boolean;
};

const writes = new Map<string, Promise<unknown>>();

const updateVideoProgressById = async ({
  youtubeId,
  currentProgress,
  playlistId,
  ended,
}: VideoProgressProp) => {
  const send = () =>
    APIClient<VideoProgressResponseType>(`/api/video/${youtubeId}/progress/`, {
      method: 'POST',
      body: { position: currentProgress, playlist_id: playlistId, ended },
      keepalive: true,
      signal: AbortSignal.timeout(8000),
    });
  // A late checkpoint must never overwrite the end of this video.
  const next = writes.get(youtubeId)?.then(send, send) ?? send();
  writes.set(youtubeId, next);
  try {
    return await next;
  } finally {
    if (writes.get(youtubeId) === next) writes.delete(youtubeId);
  }
};

export default updateVideoProgressById;
