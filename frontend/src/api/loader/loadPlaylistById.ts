import type { Bookmark } from '../../functions/playlistPlayback';
import { pendingBookmark } from '../actions/savePlaylistResume';
import APIClient from '../../functions/APIClient';

export type PlaylistEntryType = {
  youtube_id: string;
  title: string;
  uploader: string;
  idx: number;
  downloaded: boolean;
  watched?: boolean;
  availability?: 'saved' | 'missing' | 'queued' | 'ignored' | 'excluded' | 'unavailable';
};

export type PlaylistType = {
  resume?: Bookmark;
  playlist_counts?: { downloaded: number; total: number; watched: number; unwatched: number };
  playlist_active: boolean;
  playlist_channel: string;
  playlist_channel_id: string;
  playlist_description: string | null;
  playlist_entries: PlaylistEntryType[];
  playlist_sort_order: 'top' | 'bottom';
  playlist_id: string;
  playlist_last_refresh: string;
  playlist_published?: string;
  playlist_updated?: string;
  first_saved_upload?: string;
  last_saved_upload?: string;
  playlist_name: string;
  playlist_subscribed: boolean;
  playlist_thumbnail: string;
  playlist_type: string;
  _index: string;
  _score: number;
};

export type PlaylistResponseType = PlaylistType;

const loadPlaylistById = async (playlistId: string | undefined, availability = false) => {
  if (availability && playlistId) await pendingBookmark(playlistId);
  return APIClient<PlaylistResponseType>(
    `/api/playlist/${playlistId}/${availability ? '?availability=1' : ''}`,
  );
};

export default loadPlaylistById;
