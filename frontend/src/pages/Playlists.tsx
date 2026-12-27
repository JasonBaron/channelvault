import { useEffect, useState } from 'react';
import { useOutletContext } from 'react-router-dom';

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
import PlaylistScope from '../components/PlaylistScope';
import { ApiResponseType } from '../functions/APIClient';
import LayoutPicker from '../components/LayoutPicker';

const Playlists = () => {
  const { userConfig } = useUserConfigStore();
  const { currentPage, setCurrentPage } = useOutletContext() as OutletContextType;
  const isAdmin = useIsAdmin();

  const [showAddForm, setShowAddForm] = useState(false);
  const [refresh, setRefresh] = useState(false);
  const [showNotification, setShowNotification] = useState(false);
  const [playlistsToAddText, setPlaylistsToAddText] = useState('');
  const [customPlaylistsToAddText, setCustomPlaylistsToAddText] = useState('');

  const [playlistResponse, setPlaylistReponse] = useState<ApiResponseType<PlaylistsResponseType>>();

  const { data: playlistResponseData } = playlistResponse ?? {};

  const playlistList = playlistResponseData?.data;
  const pagination = playlistResponseData?.paginate;

  const viewStyle = userConfig.view_style_playlist;
  const [scope, setScope] = useState<boolean | null>(true);

  function switchScope(value: boolean | null) {
    setScope(value);
    setCurrentPage(0);
  }

  useEffect(() => {
    let cancelled = false;
    void loadPlaylistList({ page: currentPage, subscribed: scope }).then(playlist => {
      if (cancelled) return;
      setPlaylistReponse(playlist);
      setRefresh(false);
      setShowNotification(false);
    });
    return () => {
      cancelled = true;
    };
  }, [refresh, scope, currentPage]);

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
                    switchScope(true);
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
                    switchScope(null);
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
          <PlaylistScope value={scope} change={switchScope} />
          <LayoutPicker playlist />
        </div>
        <div className={`playlist-list ${viewStyle}`}>
          <PlaylistList playlistList={playlistList} setRefresh={setRefresh} />
        </div>
      </div>

      <div className="boxed-content">
        {pagination && <Pagination pagination={pagination} setPage={setCurrentPage} />}
      </div>
    </>
  );
};

export default Playlists;
