import OverviewDownloads from '../components/OverviewDownloads';
import LiveStats from '../components/LiveStats';
import MediaAudit from '../components/MediaAudit';
import { useEffect, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';

import loadStatsVideo from '../api/loader/loadStatsVideo';
import loadStatsChannel from '../api/loader/loadStatsChannel';
import loadStatsPlaylist from '../api/loader/loadStatsPlaylist';
import loadStatsDownload from '../api/loader/loadStatsDownload';
import loadStatsWatchProgress from '../api/loader/loadStatsWatchProgress';
import loadStatsBiggestChannels from '../api/loader/loadStatsBiggestChannels';
import loadActivity from '../api/loader/loadActivity';
import OverviewStats from '../components/OverviewStats';
import VideoTypeStats from '../components/VideoTypeStats';
import ApplicationStats from '../components/ApplicationStats';
import WatchProgressStats from '../components/WatchProgressStats';

import PaginationDummy from '../components/PaginationDummy';
import { useUserConfigStore } from '../stores/UserConfigStore';
import { FileSizeUnits } from '../api/actions/updateUserConfig';
import type { ApiResponseType } from '../functions/APIClient';
import Routes from '../configuration/routes/RouteList';
import VaultIcon from '../components/VaultIcon';
import ActivityChart from '../components/ActivityChart';
import { Ranking, Storage, QueueSnapshot } from '../components/LibraryMetrics';
import { periods } from '../functions/activity';
import humanFileSize from '../functions/humanFileSize';
import useIsAdmin from '../functions/useIsAdmin';
import DownloadHistory from './DownloadHistory';
import './Dashboard.css';

async function read<T>(request: Promise<ApiResponseType<T>>) {
  try {
    const { data, status } = await request;
    return status === 200 ? data : undefined;
  } catch {
    return undefined;
  }
}

async function loadDashboard() {
  const [video, channels, playlists, downloads, watch, activity, bySize, byCount, byDuration] =
    await Promise.all([
      read(loadStatsVideo()),
      read(loadStatsChannel()),
      read(loadStatsPlaylist()),
      read(loadStatsDownload()),
      read(loadStatsWatchProgress()),
      read(loadActivity()),
      read(loadStatsBiggestChannels('media_size')),
      read(loadStatsBiggestChannels('doc_count')),
      read(loadStatsBiggestChannels('duration')),
    ]);
  return { video, channels, playlists, downloads, watch, activity, bySize, byCount, byDuration };
}

export default function SettingsDashboard() {
  const [params] = useSearchParams();
  const admin = useIsAdmin();
  return admin && params.get('report') === 'history' ? <DownloadHistory /> : <Overview />;
}

function Overview() {
  const admin = useIsAdmin();
  const { userConfig } = useUserConfigStore();
  const si = userConfig.file_size_unit === FileSizeUnits.Metric;
  const [period, setPeriod] = useState(30);
  const [data, setData] = useState<Awaited<ReturnType<typeof loadDashboard>>>();
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let active = true;
    void loadDashboard().then(result => {
      if (active) setData(result);
    });
    return () => {
      active = false;
    };
  }, [refresh]);
  const { video, channels, watch, downloads, playlists, activity, bySize, byCount, byDuration } =
    data ?? {};
  const watched = watch?.watched?.items ?? 0;
  const valid = activity?.days?.length === 90 && activity?.hours?.length === 24;
  return (
    <>
      <title>ChannelVault | Library overview</title>
      <div className="boxed-content cv-dashboard">
        <div className="dash-head dash-title">
          <h1>Library overview</h1>
          <div className="dash-controls">
            {admin && (
              <Link className="history-button" to={Routes.Overview + '?report=history'}>
                <VaultIcon name="history" />
                Download history
              </Link>
            )}
            <select
              aria-label="Activity range"
              value={period}
              onChange={e => setPeriod(Number(e.target.value))}
            >
              {periods.map(p => (
                <option value={p} key={p}>
                  {p === 1 ? 'Last 24 hours' : 'Last ' + p + ' days'}
                </option>
              ))}
            </select>
            <button
              title="Refresh dashboard"
              aria-label="Refresh dashboard"
              disabled={!data}
              onClick={() => {
                setData(undefined);
                setRefresh(v => v + 1);
              }}
            >
              <VaultIcon name="refresh" />
            </button>
          </div>
        </div>
        {admin && <OverviewDownloads />}
        {admin && <LiveStats />}
        {!data ? (
          <p role="status">Loading library statistics…</p>
        ) : (
          <>
            {Object.values(data).some(v => !v) && (
              <p role="alert">Some statistics are unavailable. Refresh to try again.</p>
            )}
            <div className="dash-card dash-summary">
              <Link to={Routes.Library}>
                <span>
                  <VaultIcon name="cinema" />
                  Videos
                </span>
                <strong>{video?.doc_count?.toLocaleString() ?? 'N/A'}</strong>
                <small>{video?.duration_str}</small>
              </Link>
              <Link to={Routes.Channels}>
                <span>
                  <VaultIcon name="channels" />
                  Channels
                </span>
                <strong>{channels ? (channels.doc_count ?? 0).toLocaleString() : 'N/A'}</strong>
                <small>
                  {channels && (channels.subscribed_true ?? 0).toLocaleString() + ' subscribed'}
                </small>
              </Link>
              <a href="#storage">
                <span>
                  <VaultIcon name="library" />
                  Media size
                </span>
                <strong>{video ? humanFileSize(video.media_size, si) : 'N/A'}</strong>
                <small>
                  {activity?.volume
                    ? humanFileSize(activity.volume.free, si) + ' free'
                    : 'Indexed media'}
                </small>
              </a>
              <a href="#watch">
                <span>
                  <VaultIcon name="history" />
                  Watched
                </span>
                <strong>
                  {watch
                    ? (watch.total?.items ? Math.round((100 * watched) / watch.total.items) : 0) +
                      '%'
                    : 'N/A'}
                </strong>
                <small>{watch && watched.toLocaleString() + ' videos'}</small>
              </a>
            </div>
            <div className="dash-grid">
              {valid ? (
                <ActivityChart data={activity} period={period} si={si} />
              ) : (
                <section className="dash-card">
                  <h2>Download activity</h2>
                  <p>History unavailable. Try refreshing the dashboard.</p>
                </section>
              )}
              <div id="storage">
                {video ? (
                  <Storage volume={activity?.volume} video={video} si={si} />
                ) : (
                  <p>Storage unavailable.</p>
                )}
              </div>
              <Ranking lists={[bySize, byCount, byDuration]} si={si} />
              <QueueSnapshot activity={activity} downloads={downloads} />
            </div>
            {admin && <MediaAudit si={si} />}
            <div className="settings-item" id="watch">
              <h2>Watch progress by runtime</h2>
              {watch?.plex_plays && (
                <p>
                  {watch.plex_plays.toLocaleString()} imported Plex plays, including repeats.
                  Watched totals count each saved video once across ChannelVault and your Plex
                  account.
                </p>
              )}
              {watch ? (
                <div className="info-box info-box-2">
                  <WatchProgressStats watchProgressStats={watch} />
                </div>
              ) : (
                <p>Watch progress unavailable.</p>
              )}
            </div>
            <details className="settings-item">
              <summary>More library statistics</summary>
              {video && (
                <>
                  <h2>Availability</h2>
                  <div className="info-box info-box-3">
                    <OverviewStats videoStats={video} useSIUnits={si} />
                  </div>
                  <h2>Video types</h2>
                  <div className="info-box info-box-3">
                    <VideoTypeStats videoStats={video} useSIUnits={si} />
                  </div>
                </>
              )}
              {channels && playlists && downloads && (
                <>
                  <h2>Application</h2>
                  <div className="info-box info-box-3">
                    <ApplicationStats
                      channelStats={channels}
                      playlistStats={playlists}
                      downloadStats={downloads}
                    />
                  </div>
                </>
              )}
            </details>
          </>
        )}
      </div>
      <PaginationDummy />
    </>
  );
}
