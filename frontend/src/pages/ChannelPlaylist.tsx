import { Link, useOutletContext, useParams } from 'react-router-dom';
import PlaylistList from '../components/PlaylistList';
import { useEffect, useState } from 'react';
import { OutletContextType } from './Base';
import Pagination from '../components/Pagination';
import ScrollToTopOnNavigate from '../components/ScrollToTop';
import loadPlaylistList, { PlaylistsResponseType } from '../api/loader/loadPlaylistList';
import { useUserConfigStore } from '../stores/UserConfigStore';
import APIClient, { ApiResponseType } from '../functions/APIClient';
import LayoutPicker from '../components/LayoutPicker';
import { HiddenPlaylists } from '../components/PlaylistManagement';
import PlaylistScope from '../components/PlaylistScope';
import Routes from '../configuration/routes/RouteList';
import useIsAdmin from '../functions/useIsAdmin';

const ChannelPlaylist = () => {
  const { channelId } = useParams();
  return channelId ? <ChannelPlaylists key={channelId} channelId={channelId} /> : null;
};

function ChannelPlaylists({ channelId }: { channelId: string }) {
  const { userConfig } = useUserConfigStore();
  const { currentPage, setCurrentPage } = useOutletContext() as OutletContextType;
  const isAdmin = useIsAdmin();
  const [showHidden, setShowHidden] = useState(false);
  const [scope, setScope] = useState<boolean | null>(null);
  const [refreshPlaylists, setRefreshPlaylists] = useState(false);
  const [response, setResponse] = useState<ApiResponseType<PlaylistsResponseType>>();
  const [job, setJob] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const playlistList = response?.data?.data;
  const pagination = response?.data?.paginate;
  const viewStyle = userConfig.view_style_playlist;

  useEffect(() => {
    let cancelled = false;
    void loadPlaylistList({
      showHidden,
      channel: channelId,
      subscribed: scope,
      page: currentPage,
    }).then(result => {
      if (cancelled) return;
      if (
        currentPage > 1 &&
        !result.data?.data?.length &&
        result.data?.paginate?.last_page !== undefined
      )
        setCurrentPage(0);
      setResponse(result);
      setRefreshPlaylists(false);
    });
    return () => {
      cancelled = true;
    };
  }, [channelId, scope, currentPage, refreshPlaylists, showHidden, setCurrentPage]);

  useEffect(() => {
    if (!job || !busy) return;
    let cancelled = false;
    let timer: number;
    async function check() {
      try {
        const result = await APIClient<{ status: string }>(
          '/api/task/by-id/' + encodeURIComponent(job) + '/',
        );
        if (cancelled) return;
        const status = result.data?.status;
        if (
          status === 'SUCCESS' ||
          status === 'FAILED' ||
          status === 'FAILURE' ||
          status === 'REVOKED'
        ) {
          if (status !== 'SUCCESS') setError('Playlist scan interrupted. Check the job log.');
          setBusy(false);
          setRefreshPlaylists(true);
          return;
        }
        if (result.status !== 404 && result.status !== 200) throw Error();
        timer = window.setTimeout(check, 7000);
      } catch {
        if (!cancelled) {
          setError('Could not confirm scan status. Check the job log.');
          setBusy(false);
        }
      }
    }
    timer = window.setTimeout(check, 4000);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [job, busy]);

  async function scan() {
    setBusy(true);
    setJob('');
    setError('');
    try {
      const result = await APIClient<{ task_id: string }>('/api/channel/' + channelId + '/', {
        method: 'POST',
        body: { scan_playlists: true },
      });
      if (result.status !== 202 || !result.data?.task_id) throw Error();
      setJob(result.data.task_id);
      setScope(null);
      setCurrentPage(0);
    } catch {
      setError('Could not confirm the playlist scan. Check Jobs before retrying.');
      setBusy(false);
    }
  }

  return (
    <>
      <title>ChannelVault | Channel: Playlists</title>
      <ScrollToTopOnNavigate />
      <div className="boxed-content">
        <div className="cv-browse-tools">
          <div className="cv-playlist-filters">
            <PlaylistScope
              value={scope}
              change={next => {
                setScope(next);
                setCurrentPage(0);
              }}
            />
            <HiddenPlaylists
              rules={response?.data?.hidden_rules}
              show={showHidden}
              toggle={() => {
                setShowHidden(!showHidden);
                setCurrentPage(0);
              }}
              refresh={() => setRefreshPlaylists(true)}
            />
          </div>
          <LayoutPicker playlist />
        </div>
        {isAdmin && (
          <>
            <div className="cv-actions">
              <button type="button" disabled={busy} onClick={scan}>
                {busy ? 'Scanning…' : 'Scan playlists'}
              </button>
              {job && (
                <Link to={Routes.Jobs + '?job=' + encodeURIComponent(job)}>View job log</Link>
              )}
              <span>
                Find playlists from this channel without subscribing or queuing downloads.
              </span>
            </div>
            {error && <p role="alert">{error}</p>}
          </>
        )}
      </div>

      <div className={`boxed-content`}>
        <div className={`playlist-list ${viewStyle}`}>
          <PlaylistList
            rules={response?.data?.hidden_rules}
            playlistList={playlistList}
            setRefresh={setRefreshPlaylists}
          />
        </div>
      </div>

      <div className="boxed-content">
        {pagination && <Pagination pagination={pagination} setPage={setCurrentPage} />}
      </div>
    </>
  );
}

export default ChannelPlaylist;
