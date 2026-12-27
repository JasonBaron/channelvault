import { useEffect, useMemo, useState } from 'react';
import { useOutletContext, useSearchParams } from 'react-router-dom';

import VaultIcon from '../components/VaultIcon';

import { OutletContextType } from './Base';
import loadPlaylistList, { PlaylistsResponseType } from '../api/loader/loadPlaylistList';
import Pagination from '../components/Pagination';
import PlaylistList from '../components/PlaylistList';
import updateBulkPlaylistSubscriptions from '../api/actions/updateBulkPlaylistSubscriptions';
import createCustomPlaylist from '../api/actions/createCustomPlaylist';
import ScrollToTopOnNavigate from '../components/ScrollToTop';
import Button from '../components/Button';
import useIsAdmin from '../functions/useIsAdmin';
import { useUserConfigStore } from '../stores/UserConfigStore';
import Notifications from '../components/Notifications';
import PlaylistChannels from '../components/PlaylistChannels';
import { HiddenPlaylists } from '../components/PlaylistManagement';
import PlaylistScope from '../components/PlaylistScope';
import { ApiResponseType } from '../functions/APIClient';
import LayoutPicker from '../components/LayoutPicker';

const Playlists = () => {
  const { userConfig } = useUserConfigStore();
  const { currentPage, setCurrentPage } = useOutletContext() as OutletContextType;
  const isAdmin = useIsAdmin();

  const [showAddForm, setShowAddForm] = useState(false);
  const [revision, setRevision] = useState(0);
  function setRefresh(refresh: boolean) {
    if (refresh) setRevision(n => n + 1);
  }
  const [showNotification, setShowNotification] = useState(false);
  const [playlistsToAddText, setPlaylistsToAddText] = useState('');
  const [customPlaylistsToAddText, setCustomPlaylistsToAddText] = useState('');

  const [playlistResponse, setPlaylistResponse] =
    useState<ApiResponseType<PlaylistsResponseType>>();

  const { data: playlistResponseData } = playlistResponse ?? {};

  const playlistList = playlistResponseData?.data;
  const pagination = playlistResponseData?.paginate;

  const viewStyle = userConfig.view_style_playlist;
  const [params, setParams] = useSearchParams();
  const showHidden = params.get('hidden') === 'true';
  const scope = params.get('subscribed') === 'all' ? null : params.get('subscribed') !== 'false';
  const channels = useMemo(() => [...new Set(params.getAll('channel').filter(Boolean))], [params]);
  const [failed, setFailed] = useState(false);
  const pageFilters = new URLSearchParams(params);
  pageFilters.delete('page');

  function filter(value: boolean | null, ids: string[], hidden = showHidden) {
    const next = new URLSearchParams(params);
    next.delete('page');
    if (hidden) next.set('hidden', 'true');
    else next.delete('hidden');
    next.delete('channel');
    next.set('subscribed', value === null ? 'all' : String(value));
    ids.forEach(id => next.append('channel', id));
    setParams(next, { replace: true });
  }

  useEffect(() => {
    let cancelled = false;
    void loadPlaylistList({ showHidden, page: currentPage, subscribed: scope, channel: channels })
      .then(playlist => {
        if (cancelled) return;
        if (playlist.status !== 200 || !playlist.data) throw Error();
        if (
          currentPage > 1 &&
          !playlist.data.data?.length &&
          playlist.data.paginate?.last_page !== undefined
        ) {
          setCurrentPage(0);
        }
        setFailed(false);
        setPlaylistResponse(playlist);
      })
      .catch(() => {
        if (!cancelled) {
          setFailed(true);
          setPlaylistResponse(undefined);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setShowNotification(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [revision, scope, channels, currentPage, showHidden, setCurrentPage]);

  return (
    <>
      <title>ChannelVault | Playlists</title>
      <ScrollToTopOnNavigate />
      <div className="boxed-content">
        <div className="cv-heading">
          <h1>Playlists</h1>
          {isAdmin && (
            <div className="cv-actions">
              <button
                type="button"
                aria-expanded={showAddForm}
                onClick={() => setShowAddForm(!showAddForm)}
              >
                <VaultIcon name={showAddForm ? 'close' : 'plus'} />
                {showAddForm ? 'Cancel' : 'Add playlist'}
              </button>
            </div>
          )}
        </div>
        {isAdmin && showAddForm && (
          <div className="cv-add-form">
            <div>
              <label htmlFor="add-Playlists">Subscribe to playlists</label>
              <textarea
                id="add-Playlists"
                value={playlistsToAddText}
                onChange={event => {
                  setPlaylistsToAddText(event.target.value);
                }}
                rows={3}
                cols={40}
                placeholder="Playlist IDs or URLs"
              />

              <Button
                label="Subscribe"
                type="submit"
                onClick={async () => {
                  if (playlistsToAddText.trim()) {
                    await updateBulkPlaylistSubscriptions(playlistsToAddText, true);
                    filter(true, []);
                    setShowNotification(true);
                    setShowAddForm(false);
                  }
                }}
              />
            </div>

            <div>
              <label htmlFor="custom-name">Or create a custom playlist</label>
              <textarea
                id="custom-name"
                rows={1}
                cols={40}
                placeholder="Playlist name"
                value={customPlaylistsToAddText}
                onChange={event => {
                  setCustomPlaylistsToAddText(event.target.value);
                }}
              />

              <Button
                label="Create"
                type="submit"
                onClick={async () => {
                  if (customPlaylistsToAddText.trim()) {
                    await createCustomPlaylist(customPlaylistsToAddText);
                    filter(null, []);
                    setRefresh(true);
                  }
                }}
              />
            </div>
          </div>
        )}
        <Notifications
          pageName="all"
          update={showNotification}
          setShouldRefresh={isDone => {
            if (isDone || showNotification) {
              setRefresh(true);
            }
          }}
        />

        <div className="cv-browse-tools">
          <div className="cv-playlist-filters">
            <PlaylistScope value={scope} change={value => filter(value, channels)} />
            <PlaylistChannels
              revision={revision}
              selected={channels}
              change={ids => filter(scope, ids)}
            />
            <HiddenPlaylists
              rules={playlistResponseData?.hidden_rules}
              show={showHidden}
              toggle={() => filter(scope, channels, !showHidden)}
              refresh={() => setRefresh(true)}
            />
          </div>
          <LayoutPicker playlist />
        </div>
        <div className={`playlist-list ${viewStyle}`}>
          {failed ? (
            <p role="alert">
              Could not load playlists.{' '}
              <button type="button" onClick={() => setRefresh(true)}>
                Retry
              </button>
            </p>
          ) : (
            <PlaylistList
              playlistList={playlistList}
              rules={playlistResponseData?.hidden_rules}
              setRefresh={setRefresh}
            />
          )}
        </div>
      </div>

      <div className="boxed-content">
        {pagination && (
          <Pagination
            pagination={{ ...pagination, params: pageFilters.toString() }}
            setPage={setCurrentPage}
          />
        )}
      </div>
    </>
  );
};

export default Playlists;
