import { loadFailed, saveFailed } from '../stores/RequestNotice';
import QueueMoves from '../components/QueueMoves';
import useBatch from '../components/useBatch';
import deleteDownloadById from '../api/actions/deleteDownloadById';
import updateDownloadQueueStatusById from '../api/actions/updateDownloadQueueStatusById';
import ChannelOrder from '../components/ChannelOrder';
import useIsAdmin from '../functions/useIsAdmin';
import LayoutPicker from '../components/LayoutPicker';
import VaultIcon from '../components/VaultIcon';
import Routes from '../configuration/routes/RouteList';
import '../components/Queue.css';
import iconAdd from '/img/icon-add.svg';
import iconSubstract from '/img/icon-substract.svg';
import { useEffect, useState } from 'react';
import { Link, useOutletContext, useSearchParams } from 'react-router-dom';
import { ConfigType } from './Home';
import loadDownloadQueue from '../api/loader/loadDownloadQueue';
import { OutletContextType } from './Base';
import Pagination, { PaginationType } from '../components/Pagination';
import { ViewStylesEnum } from '../configuration/constants/ViewStyle';
import updateDownloadQueue from '../api/actions/updateDownloadQueue';
import updateTaskByName from '../api/actions/updateTaskByName';
import Notifications from '../components/Notifications';
import ScrollToTopOnNavigate from '../components/ScrollToTop';
import Button from '../components/Button';
import DownloadListItem from '../components/DownloadListItem';
import loadDownloadAggs, { DownloadAggsType } from '../api/loader/loadDownloadAggs';
import { useUserConfigStore } from '../stores/UserConfigStore';
import updateUserConfig, { UserConfigType } from '../api/actions/updateUserConfig';
import APIClient, { ApiResponseType } from '../functions/APIClient';
import deleteDownloadQueueByFilter from '../api/actions/deleteDownloadQueueByFilter';
import updateDownloadQueueByFilter, {
  DownloadQueueStatus,
} from '../api/actions/updateDownloadQueueByFilter';

type Download = {
  auto_start: boolean;
  playlist_priority?: boolean;
  channel_id: string;
  channel_indexed: boolean;
  channel_name: string;
  duration: string;
  message?: string;
  blocked_reason?: string;
  now_position?: number;
  published: string | null;
  status: string;
  timestamp: number | null;
  title: string;
  vid_thumb_url: string | null;
  vid_type: string;
  youtube_id: string;
  _index: string;
  _score: number;
};

export type DownloadResponseType = {
  data?: Download[];
  up_next?: Download[];
  scheduled?: { first: string[]; last: string[]; revision: number };
  verification?: { retry_at: number | null } | null;
  window?: { start: string; end: string; zone: string; open: boolean } | null;
  config?: ConfigType;
  paginate?: PaginationType;
};

const Download = () => {
  const admin = useIsAdmin();
  const [activeVideo, setActiveVideo] = useState<string>();
  const [requested, setRequested] = useState<{
    id: string;
    title: string;
    video: string;
    queued: boolean;
  }>();
  useEffect(() => {
    if (!requested) return;
    const timeout = setTimeout(() => setRequested(undefined), 30000);
    return () => clearTimeout(timeout);
  }, [requested]);
  const [searchParams, setSearchParams] = useSearchParams();
  const { userConfig, setUserConfig } = useUserConfigStore();
  const { currentPage, setCurrentPage } = useOutletContext() as OutletContextType;

  const channelFilterFromUrl = searchParams.get('channel');
  const ignoredOnlyParam = searchParams.get('ignored');
  const vidTypeFilterFromUrl = searchParams.get('vid-type');
  const errorFilterFromUrl = searchParams.get('error');

  const [editingNext, setEditingNext] = useState(false);
  const [queueNotice, setQueueNotice] = useState('');
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [showHiddenForm, setShowHiddenForm] = useState(false);
  const [addAsAutoStart, setAddAsAutoStart] = useState(false);
  const [addAsFlat, setAddAsFlat] = useState(false);
  const [addAsForce, setAddAsForce] = useState(false);
  const [showQueueActions, setShowQueueActions] = useState(false);
  const [searchInput, setSearchInput] = useState('');
  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [downloadPending, setDownloadPending] = useState(false);
  const [rescanPending, setRescanPending] = useState(false);

  const [lastVideoCount, setLastVideoCount] = useState(0);

  const [downloadQueueText, setDownloadQueueText] = useState('');

  const [downloadResponse, setDownloadResponse] = useState<ApiResponseType<DownloadResponseType>>();
  const [downloadAggsResponse, setDownloadAggsResponse] =
    useState<ApiResponseType<DownloadAggsType>>();

  const { data: downloadResponseData } = downloadResponse ?? {};
  const { data: downloadAggsResponseData } = downloadAggsResponse ?? {};

  const upNext = (downloadResponseData?.up_next ?? []).filter(
    item => item.youtube_id !== activeVideo,
  );
  const pinned = new Set(upNext.map(item => item.youtube_id));
  const downloadList = downloadResponseData?.data?.filter(item => !pinned.has(item.youtube_id));
  const windowInfo = downloadResponseData?.window;
  const verification = downloadResponseData?.verification;
  const paused = windowInfo?.open === false;
  const retryAt = verification?.retry_at;
  const retryTime =
    retryAt && windowInfo
      ? new Date(retryAt * 1000).toLocaleTimeString(undefined, {
          hour: 'numeric',
          minute: '2-digit',
          timeZone: windowInfo.zone,
          timeZoneName: 'short',
        })
      : null;
  const pagination = downloadResponseData?.paginate;
  const channelAggsList = downloadAggsResponseData?.buckets;

  const downloadCount = pagination?.total_hits;

  const channel_filter_name =
    downloadResponseData?.data?.length && downloadResponseData?.data?.length > 0
      ? downloadResponseData?.data[0].channel_name
      : '';

  const viewStyle = userConfig.view_style_downloads;
  const gridItems = userConfig.grid_items;
  const showIgnored =
    ignoredOnlyParam !== null ? ignoredOnlyParam === 'true' : userConfig.show_ignored_only;

  const showIgnoredFilter = showIgnored ? 'ignore' : 'pending';

  const queueFilter = showIgnored
    ? 'Ignored'
    : errorFilterFromUrl === 'true'
      ? 'Needs attention'
      : errorFilterFromUrl === 'false'
        ? 'Ready'
        : 'All pending';

  function filterQueue(filter: string) {
    const params = new URLSearchParams(searchParams);
    params.delete('page');
    params.set('ignored', String(filter === 'Ignored'));
    if (filter === 'Ready' || filter === 'Needs attention')
      params.set('error', String(filter === 'Needs attention'));
    else params.delete('error');
    setShowDeleteConfirm(false);
    setSearchParams(params);
    if (showIgnored !== (filter === 'Ignored'))
      handleUserConfigUpdate({ show_ignored_only: filter === 'Ignored' }).catch(saveFailed);
  }

  const isGridView = viewStyle === ViewStylesEnum.Grid;
  const gridView = isGridView ? `boxed-${gridItems}` : '';
  const gridViewGrid = isGridView ? `grid-${gridItems}` : '';

  const handleUserConfigUpdate = async (config: Partial<UserConfigType>) => {
    const updatedUserConfig = await updateUserConfig(config);
    const { data: updatedUserConfigData } = updatedUserConfig;

    if (updatedUserConfigData) {
      setUserConfig(updatedUserConfigData);
    }
  };

  const refreshDownloadQueue = () => {
    setRefreshNonce(current => current + 1);
  };

  useEffect(() => {
    let stale = false;
    (async () => {
      const videosResponse = await loadDownloadQueue(
        currentPage,
        channelFilterFromUrl,
        vidTypeFilterFromUrl,
        errorFilterFromUrl,
        showIgnored,
        searchInput,
      );
      if (stale) return;
      const { data: channelResponseData } = videosResponse ?? {};
      const videoCount = channelResponseData?.paginate?.total_hits;

      if (videoCount !== undefined && lastVideoCount !== videoCount) {
        setLastVideoCount(videoCount);
      }

      setDownloadResponse(videosResponse);
    })().catch(loadFailed);
    return () => {
      stale = true;
    };

    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [
    channelFilterFromUrl,
    vidTypeFilterFromUrl,
    errorFilterFromUrl,
    currentPage,
    showIgnored,
    searchInput,
    activeVideo,
    refreshNonce,
  ]);

  useEffect(() => {
    (async () => {
      const downloadAggs = await loadDownloadAggs(showIgnored);

      setDownloadAggsResponse(downloadAggs);
    })().catch(loadFailed);
  }, [lastVideoCount, showIgnored]);

  useEffect(() => {
    if (!windowInfo && !activeVideo && !upNext.length) return;
    const timer = setInterval(
      () => setRefreshNonce(value => value + 1),
      activeVideo || upNext.length ? 15000 : 60000,
    );
    return () => clearInterval(timer);
  }, [windowInfo, activeVideo, upNext.length]);

  const handleBulkStatusUpdate = async (status: DownloadQueueStatus) => {
    await updateDownloadQueueByFilter(
      showIgnoredFilter,
      channelFilterFromUrl,
      vidTypeFilterFromUrl,
      errorFilterFromUrl,
      status,
    );
    refreshDownloadQueue();
  };

  const editNext = async (
    item: Download,
    action: 'before' | 'after' | 'remove',
    anchor?: Download,
  ) => {
    if (editingNext) return;
    setEditingNext(true);
    setQueueNotice('');
    try {
      const result = await APIClient('/api/download/' + item.youtube_id + '/', {
        method: 'PATCH',
        body: { action, anchor: anchor?.youtube_id },
      });
      if (result.status === 409) {
        setQueueNotice('Up next changed. Check the updated order.');
      } else if (result.status !== 204) {
        throw new Error();
      } else if (action === 'remove') {
        setRequested(current => (current?.video === item.youtube_id ? undefined : current));
        setQueueNotice(item.title + ' is still in the regular queue.');
      } else {
        setQueueNotice('Updated the order in Up next.');
      }
    } catch {
      setQueueNotice('Couldn’t confirm the change. Check Up next and try again.');
    } finally {
      setEditingNext(false);
      refreshDownloadQueue();
    }
  };

  const queueControls = (item: Download) => (
    <div className="cv-next-controls" role="group" aria-label={'Up next actions for ' + item.title}>
      <Button type="button" disabled={editingNext} onClick={() => editNext(item, 'remove')}>
        Remove from Up next
      </Button>
      <small>Removing keeps this video in the regular queue.</small>
    </div>
  );

  async function editGroup(ids: string[], action: string) {
    const result = await APIClient('/api/download/order/', {
      method: 'PATCH',
      body: { ids, action },
    });
    if (action === 'remove' && result.status === 204) {
      setRequested(current => (current && ids.includes(current.video) ? undefined : current));
      setQueueNotice('Removed from Up next. These videos stay in the regular queue.');
    }
    return result;
  }
  const moveLimit = (ids: string[]) =>
    ids.length > 500 ? 'Select up to 500 videos at a time.' : undefined;
  const waiting = useBatch(
    'Up next',
    admin ? upNext.map(item => ({ id: item.youtube_id, title: item.title })) : [],
    [
      { name: 'Move to top', disabledReason: moveLimit, run: ids => editGroup(ids, 'top') },
      { name: 'Move up', disabledReason: moveLimit, run: ids => editGroup(ids, 'up') },
      { name: 'Move down', disabledReason: moveLimit, run: ids => editGroup(ids, 'down') },
      { name: 'Move to bottom', disabledReason: moveLimit, run: ids => editGroup(ids, 'bottom') },
      {
        name: 'Remove from Up next',
        disabledReason: moveLimit,
        run: ids => editGroup(ids, 'remove'),
      },
    ],
    refreshDownloadQueue,
    true,
  );
  const schedule = downloadResponseData?.scheduled;
  const move = (ids: string[], action: string) =>
    APIClient('/api/download/order/', {
      method: 'POST',
      body: { ids, action, revision: schedule?.revision },
    });
  const [moveNotice, setMoveNotice] = useState('');
  async function moveOne(id: string, action: string) {
    if (!action || editingNext) return;
    setEditingNext(true);
    try {
      const result = await move([id], action);
      setMoveNotice(
        result.status === 204
          ? 'Scheduled order updated.'
          : 'Queue changed. Check the refreshed list.',
      );
    } catch {
      setMoveNotice('Could not verify the move. Check the refreshed list.');
    } finally {
      setEditingNext(false);
      refreshDownloadQueue();
    }
  }
  function moves(item: Download) {
    const id = item.youtube_id;
    if (!schedule || item.message || item.now_position) return null;
    const first = schedule.first.indexOf(id);
    const last = schedule.last.indexOf(id);
    const position =
      first >= 0 ? 'First #' + (first + 1) : last >= 0 ? 'Last #' + (last + 1) : undefined;
    return (
      <QueueMoves
        title={item.title}
        busy={editingNext || batch.busy}
        first={first === 0}
        last={last >= 0 && last === schedule.last.length - 1}
        move={action => moveOne(id, action)}
        position={position}
        reset={position ? () => moveOne(id, 'auto') : undefined}
      />
    );
  }
  const rows = (downloadList ?? []).filter(
    i => admin && i.youtube_id !== activeVideo && !i.now_position && i.status === showIgnoredFilter,
  );
  const errors = new Set(rows.filter(row => row.message).map(row => row.youtube_id));
  const checkMove = (ids: string[]) =>
    ids.some(id => errors.has(id))
      ? 'Clear errors or deselect those videos before moving.'
      : moveLimit(ids);
  const batch = useBatch(
    'downloads',
    rows.map(i => ({ id: i.youtube_id, title: i.title })),
    showIgnored
      ? [
          { name: 'Add to queue', each: id => updateDownloadQueueStatusById(id, 'pending') },
          {
            name: 'Forget',
            warning: 'Remove these ignore records. A future scan may add the videos again.',
            each: deleteDownloadById,
          },
        ]
      : [
          ...(schedule
            ? [
                {
                  name: 'Move to top',
                  disabledReason: checkMove,
                  run: (ids: string[]) => move(ids, 'top'),
                },
                {
                  name: 'Move up',
                  disabledReason: checkMove,
                  run: (ids: string[]) => move(ids, 'up'),
                },
                {
                  name: 'Move down',
                  disabledReason: checkMove,
                  run: (ids: string[]) => move(ids, 'down'),
                },
                {
                  name: 'Move to bottom',
                  disabledReason: checkMove,
                  run: (ids: string[]) => move(ids, 'bottom'),
                },
                {
                  name: 'Restore automatic order',
                  disabledReason: checkMove,
                  run: (ids: string[]) => move(ids, 'auto'),
                },
              ]
            : []),
          { name: 'Prioritize', each: id => updateDownloadQueueStatusById(id, 'priority') },
          {
            name: 'Ignore',
            warning: 'Move the selected videos out of the regular queue and into Ignored.',
            each: id => updateDownloadQueueStatusById(id, 'ignore'),
          },
          {
            name: 'Remove from queue',
            warning: 'Remove these pending entries. They may return on a future scan.',
            each: deleteDownloadById,
          },
        ],
    refreshDownloadQueue,
  );
  const renderItem = (download: Download, pinnedPosition?: number) => (
    <DownloadListItem
      key={download.youtube_id}
      selection={batch.pick(download.youtube_id)}
      pinnedPosition={pinnedPosition}
      queueControls={admin && (pinnedPosition ? queueControls(download) : moves(download))}
      paused={paused}
      verification={!!verification}
      canDownload={!!admin}
      active={download.youtube_id === activeVideo}
      onStarted={(id, queued) =>
        setRequested({ id, queued, title: download.title, video: download.youtube_id })
      }
      download={download}
      setRefresh={refreshDownloadQueue}
    />
  );

  return (
    <>
      <title>ChannelVault | Downloads</title>
      <ScrollToTopOnNavigate />
      <div className={`boxed-content cv-downloads ${gridView}`}>
        <div className="cv-heading">
          <h1>
            Downloads{' '}
            {channelFilterFromUrl && (
              <>
                for{' '}
                {downloadResponseData?.data?.[0]?.channel_indexed ? (
                  <Link to={Routes.Channel(channelFilterFromUrl)}>
                    {channel_filter_name || channelFilterFromUrl}
                  </Link>
                ) : (
                  channel_filter_name || channelFilterFromUrl
                )}
              </>
            )}
          </h1>
          <div className="cv-queue-links">
            {admin && (
              <Link to={Routes.Jobs}>
                <VaultIcon name="list" />
                Jobs
              </Link>
            )}
            {admin && (
              <Link to={Routes.Overview + '?report=history'}>
                <VaultIcon name="history" />
                Download history
              </Link>
            )}
            {admin && !windowInfo && (
              <Link to={Routes.SettingsScheduling}>
                <VaultIcon name="schedule" />
                Schedule
              </Link>
            )}
            <LayoutPicker queue />
          </div>
        </div>
        <Notifications
          pageName="download"
          update={rescanPending || downloadPending}
          requestId={requested?.id}
          onActivity={(video, job) => {
            setActiveVideo(video);
            if (
              requested &&
              (video === requested.video || (!requested.queued && job === requested.id))
            )
              setRequested(undefined);
          }}
          setShouldRefresh={isDone => {
            setRescanPending(false);
            setDownloadPending(false);
            if (isDone) refreshDownloadQueue();
          }}
        />
        {queueNotice && (
          <p className="cv-next-notice" role="status">
            {queueNotice}{' '}
            <Button type="button" onClick={() => setQueueNotice('')}>
              Dismiss
            </Button>
          </p>
        )}
        {upNext.length > 0 && (
          <section className="cv-up-next" aria-labelledby="up-next-heading">
            <h2 id="up-next-heading">
              Up next <span>{upNext.length}</span>
            </h2>
            {waiting.bar}
            <ol>
              {upNext.map((download, index) => (
                <li key={download.youtube_id}>
                  {waiting.pick(download.youtube_id)}
                  {renderItem(download, index + 1)}
                  {admin && upNext.length > 1 && (
                    <QueueMoves
                      title={download.title}
                      busy={editingNext || waiting.busy}
                      first={index === 0}
                      last={index === upNext.length - 1}
                      move={action => {
                        const before = action === 'top' || action === 'up';
                        const anchor = {
                          top: 0,
                          up: index - 1,
                          down: index + 1,
                          bottom: upNext.length - 1,
                        }[action];
                        return editNext(download, before ? 'before' : 'after', upNext[anchor]);
                      }}
                    />
                  )}
                </li>
              ))}
            </ol>
          </section>
        )}
        {requested && !pinned.has(requested.video) && (
          <p role="status">
            {requested.queued
              ? 'Queued after the current download'
              : 'Waiting for the worker to pick up'}{' '}
            {requested.title}.{' '}
            <Link to={Routes.Jobs + '?job=' + requested.id}>Follow download in Jobs</Link>
          </p>
        )}
        {windowInfo && (
          <div className="cv-window">
            <div role="status">
              <div className="cv-kicker">
                <VaultIcon name="moon" /> Daily schedule
              </div>
              <h2>
                {windowInfo.start} to {windowInfo.end} · {windowInfo.zone}
              </h2>
              {paused
                ? `The queue resumes at ${windowInfo.start}. Download now follows the order in Up next.`
                : `Open until ${windowInfo.end}. Anything already downloading can finish.`}
            </div>
            {admin && <Link to={Routes.SettingsScheduling}>Edit schedule</Link>}
          </div>
        )}
        {verification && (
          <div className="cv-window" role="status">
            <div>
              <h2>YouTube requested sign-in verification</h2>
              Your videos are still queued.{' '}
              {retryTime
                ? `The queue will try again once at ${retryTime}. If verification is still required, downloads will wait for the next window.`
                : 'Downloads will wait for the next window. Check your YouTube sign-in before then.'}
            </div>
          </div>
        )}
        {admin && <ChannelOrder />}
        <div id="downloadControl" className="cv-actions">
          <button
            type="button"
            id="rescan-icon"
            aria-busy={rescanPending}
            onClick={async () => {
              setRescanPending(!rescanPending);
              await updateTaskByName('update_subscribed');
            }}
          >
            <VaultIcon name="refresh" />
            Rescan subscriptions
          </button>
          <button
            type="button"
            id="download-icon"
            aria-busy={downloadPending}
            disabled={paused || !!verification}
            onClick={async () => {
              if (paused || verification) return;
              setDownloadPending(!downloadPending);
              await updateTaskByName('download_pending');
            }}
          >
            <VaultIcon name="downloads" />
            {verification
              ? 'Queue paused'
              : paused
                ? 'Queue resumes at ' + windowInfo?.start
                : 'Start download'}
          </button>
          <button
            type="button"
            className="cv-add"
            aria-expanded={showHiddenForm}
            onClick={() => setShowHiddenForm(!showHiddenForm)}
          >
            <VaultIcon name={showHiddenForm ? 'close' : 'plus'} />
            {showHiddenForm ? 'Close form' : 'Add to queue'}
          </button>
        </div>
        {showHiddenForm && (
          <div className="show-form">
            <div>
              <div className="toggle">
                <div className="toggleBox">
                  <input
                    id="cv-flat"
                    aria-label="Fast add"
                    type="checkbox"
                    checked={addAsFlat}
                    onChange={() => setAddAsFlat(!addAsFlat)}
                  />
                  {addAsFlat ? (
                    <label htmlFor="" className="onbtn">
                      On
                    </label>
                  ) : (
                    <label htmlFor="" className="ofbtn">
                      Off
                    </label>
                  )}
                </div>
                <span>Fast add</span>
              </div>
              <div className="toggle">
                <div className="toggleBox">
                  <input
                    id="add_force"
                    aria-label="Re-download"
                    type="checkbox"
                    checked={addAsForce}
                    onChange={() => setAddAsForce(!addAsForce)}
                  />
                  {addAsForce ? (
                    <label htmlFor="" className="onbtn">
                      On
                    </label>
                  ) : (
                    <label htmlFor="" className="ofbtn">
                      Off
                    </label>
                  )}
                </div>
                <span>Re-Download</span>
              </div>
              <div className="toggle">
                <div className="toggleBox">
                  <input
                    id="cv-auto"
                    aria-label="Auto download"
                    type="checkbox"
                    checked={addAsAutoStart}
                    onChange={() => setAddAsAutoStart(!addAsAutoStart)}
                  />
                  {addAsAutoStart ? (
                    <label htmlFor="" className="onbtn">
                      On
                    </label>
                  ) : (
                    <label htmlFor="" className="ofbtn">
                      Off
                    </label>
                  )}
                </div>
                <span>Auto Download</span>
              </div>
              <textarea
                value={downloadQueueText}
                onChange={e => setDownloadQueueText(e.target.value)}
                cols={40}
                rows={4}
                placeholder="Enter at least one video, channel or playlist id/URL here..."
              />
              <Button
                label="Add to queue"
                onClick={async () => {
                  if (downloadQueueText.trim()) {
                    await updateDownloadQueue({
                      youtubeIdStrings: downloadQueueText,
                      autostart: addAsAutoStart,
                      flat: addAsFlat,
                      force: addAsForce,
                    });
                    setDownloadQueueText('');
                    refreshDownloadQueue();
                    setShowHiddenForm(false);
                  }
                }}
              />{' '}
            </div>
          </div>
        )}
        <div className="cv-queue-tools">
          <div className="cv-queue-tabs" role="group" aria-label="Queue status">
            {['All pending', 'Ready', 'Needs attention', 'Ignored'].map(filter => (
              <button
                type="button"
                key={filter}
                aria-pressed={queueFilter === filter}
                onClick={() => filterQueue(filter)}
              >
                {filter}
              </button>
            ))}
          </div>
          <div className="view-icons">
            <Button onClick={() => setShowQueueActions(!showQueueActions)}>
              {showQueueActions ? 'Hide Advanced' : 'Show Advanced'}
            </Button>

            {isGridView && (
              <div className="grid-count">
                {gridItems < 7 && (
                  <img
                    src={iconAdd}
                    onClick={() => {
                      handleUserConfigUpdate({ grid_items: gridItems + 1 }).catch(saveFailed);
                    }}
                    alt="grid plus row"
                  />
                )}
                {gridItems > 3 && (
                  <img
                    src={iconSubstract}
                    onClick={() => {
                      handleUserConfigUpdate({ grid_items: gridItems - 1 }).catch(saveFailed);
                    }}
                    alt="grid minus row"
                  />
                )}
              </div>
            )}
          </div>
        </div>
        <h3>
          {queueFilter} · {downloadCount ?? '…'}
          {downloadCount == 10000 && '+'}{' '}
          {channelFilterFromUrl && (
            <>
              {' - from channel '}
              <i>{channel_filter_name}</i>
            </>
          )}
          {vidTypeFilterFromUrl && (
            <>
              {' - by type '}
              <i>{vidTypeFilterFromUrl}</i>
            </>
          )}
        </h3>
        {queueFilter === 'Needs attention' && (
          <p>Downloads with an error are skipped until you retry them or clear the error.</p>
        )}
        {showQueueActions && (
          <div className="settings-group">
            <h3>Search & Filter</h3>
            <select
              name="vid_type_filter"
              id="vid_type_filter"
              value={vidTypeFilterFromUrl || 'all'}
              onChange={async event => {
                const value = event.currentTarget.value;
                const params = new URLSearchParams(searchParams);
                params.delete('page');
                setShowDeleteConfirm(false);
                if (value !== 'all') {
                  params.set('vid-type', value);
                } else {
                  params.delete('vid-type');
                }
                setSearchParams(params);
              }}
            >
              <option value="all">all types</option>
              <option value="videos">Videos</option>
              <option value="streams">Streams</option>
              <option value="shorts">Shorts</option>
            </select>
            {channelAggsList && channelAggsList.length > 1 && (
              <select
                name="channel_filter"
                id="channel_filter"
                value={channelFilterFromUrl || 'all'}
                onChange={async event => {
                  const value = event.currentTarget.value;

                  const params = new URLSearchParams(searchParams);
                  params.delete('page');
                  setShowDeleteConfirm(false);
                  if (value !== 'all') {
                    params.set('channel', value);
                  } else {
                    params.delete('channel');
                  }

                  setSearchParams(params);
                }}
              >
                <option value="all">all channels</option>
                {channelAggsList.map(channel => {
                  const [name, id] = channel.key;
                  const count = channel.doc_count;

                  return (
                    <option key={id} value={id}>
                      {name} ({count})
                    </option>
                  );
                })}
              </select>
            )}
            <input
              type="text"
              aria-label="Search the download queue"
              placeholder="Search the queue"
              value={searchInput}
              onChange={e => {
                setSearchInput(e.target.value);
                setCurrentPage(0);
                setShowDeleteConfirm(false);
              }}
            />
            {searchInput && <Button onClick={() => setSearchInput('')}>Clear</Button>}

            <h3>Bulk actions</h3>
            {searchInput ? (
              <p>
                Clear the text search to enable bulk actions. Individual actions remain available.
              </p>
            ) : (
              <>
                <p>
                  Applies to all pages in <i>{queueFilter}</i>
                  {vidTypeFilterFromUrl && (
                    <span>
                      {' '}
                      and by type: <i>'{vidTypeFilterFromUrl}'</i>
                    </span>
                  )}
                  {channelFilterFromUrl && (
                    <span>
                      {' '}
                      and by channel: <i>'{channel_filter_name}'</i>
                    </span>
                  )}
                </p>
                <div>
                  {showIgnored ? (
                    <div className="button-box">
                      <Button onClick={() => handleBulkStatusUpdate('pending')}>
                        Add to Queue
                      </Button>
                    </div>
                  ) : (
                    <div className="button-box">
                      <Button onClick={() => handleBulkStatusUpdate('ignore')}>Ignore</Button>
                      <Button onClick={() => handleBulkStatusUpdate('priority')}>
                        {paused ? 'Prioritize for next window' : 'Prioritize'}
                      </Button>
                      <Button onClick={() => handleBulkStatusUpdate('clear_error')}>
                        Clear Errors
                      </Button>
                    </div>
                  )}
                </div>
                {errorFilterFromUrl ? (
                  <p>
                    Bulk removal is unavailable with an error filter. Remove items individually.
                  </p>
                ) : (
                  <div className="button-box">
                    {showDeleteConfirm ? (
                      <>
                        <Button
                          className="danger-button"
                          onClick={async () => {
                            await deleteDownloadQueueByFilter(
                              showIgnoredFilter,
                              channelFilterFromUrl,
                              vidTypeFilterFromUrl,
                            );
                            refreshDownloadQueue();
                            setShowDeleteConfirm(false);
                          }}
                        >
                          Forget all matching items
                        </Button>
                        <Button onClick={() => setShowDeleteConfirm(false)}>Cancel</Button>
                      </>
                    ) : (
                      <Button onClick={() => setShowDeleteConfirm(!showDeleteConfirm)}>
                        Forget
                      </Button>
                    )}
                  </div>
                )}
              </>
            )}
          </div>
        )}
      </div>

      <div className={`boxed-content cv-downloads ${gridView}`}>
        {batch.bar}
        {admin && schedule && !showIgnored && !!rows.length && (
          <p className="cv-order-hint">
            Scheduled order · Up puts automatic items at the end of First. Down puts them at the
            start of Last. Auto restores rotation.
          </p>
        )}
        {moveNotice && <p role="status">{moveNotice}</p>}
        <div className={`video-list ${viewStyle} ${gridViewGrid}`}>
          {downloadList?.length === 0 && (
            <p>
              {downloadResponseData?.data?.length
                ? 'The videos on this page are listed under Up next.'
                : 'No items match this view.'}
            </p>
          )}
          {downloadList?.map(download => renderItem(download))}
        </div>
      </div>

      <div className="boxed-content">
        {pagination && <Pagination pagination={pagination} setPage={setCurrentPage} />}
      </div>
    </>
  );
};

export default Download;
