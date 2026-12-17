import APIClient from '../../functions/APIClient';
import { ChannelType } from '../../pages/Channels';
import { VideoType } from '../../pages/Home';
import { PlaylistType } from './loadPlaylistById';

type SearchResultType = {
  video_results: VideoType[];
  channel_results: ChannelType[];
  playlist_results: PlaylistType[];
  fulltext_results: import('../../components/SubtitleList').SubtitleListType[];
};

export type SearchResultsType = {
  results: SearchResultType;
  queryType: string;
};

const loadSearch = async (
  query: string,
  options: Record<string, string> = {},
  signal?: AbortSignal,
) => {
  const params = new URLSearchParams({ ...options, query });
  return APIClient<SearchResultsType>(`/api/search/?${params}`, { signal });
};

export default loadSearch;
