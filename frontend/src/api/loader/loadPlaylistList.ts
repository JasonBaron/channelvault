import { PaginationType } from '../../components/Pagination';
import APIClient from '../../functions/APIClient';
import { PlaylistType } from './loadPlaylistById';

import type { HiddenRule } from '../../components/PlaylistManagement';

export type PlaylistsResponseType = {
  hidden_rules?: HiddenRule[];
  data?: PlaylistType[];
  paginate?: PaginationType;
};

type PlaylistCategoryType = 'regular' | 'custom';

type LoadPlaylistListProps = {
  channel?: string | string[];
  page?: number | undefined;
  subscribed?: boolean | null;
  type?: PlaylistCategoryType;
  showHidden?: boolean;
};

const loadPlaylistList = async ({
  channel,
  page,
  subscribed,
  type,
  showHidden,
}: LoadPlaylistListProps) => {
  const searchParams = new URLSearchParams();

  if (showHidden !== undefined) {
    searchParams.set('visibility', showHidden ? 'all' : 'visible');
    // Only the catalog and channel cards need media checks, not the video editor.
    searchParams.set('counts', 'true');
  }
  if (channel) {
    for (const id of Array.isArray(channel) ? channel : [channel])
      searchParams.append('channel', id);
  }
  if (page) searchParams.append('page', page.toString());
  if (subscribed !== undefined && subscribed !== null)
    searchParams.append('subscribed', subscribed.toString());
  if (type) searchParams.append('type', type);

  const endpoint = `/api/playlist/${searchParams.toString() ? `?${searchParams.toString()}` : ''}`;
  return APIClient<PlaylistsResponseType>(endpoint);
};

export default loadPlaylistList;
