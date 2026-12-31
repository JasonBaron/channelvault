import { saveFailed } from '../stores/RequestNotice';
import { type VideoType } from '../pages/Home';
import ConfirmAction from './ConfirmAction';
import deleteVideo from '../api/actions/deleteVideo';
import { deleteReviewed, reviewedVideos } from '../functions/libraryActions';
import useIsAdmin from '../functions/useIsAdmin';
import { useContext, useEffect, useRef, useState } from 'react';
import iconSort from '/img/icon-sort.svg';
import iconAdd from '/img/icon-add.svg';
import iconSubstract from '/img/icon-substract.svg';
import iconGridView from '/img/icon-gridview.svg';
import iconListView from '/img/icon-listview.svg';
import iconTableView from '/img/icon-tableview.svg';
import iconFilter from '/img/icon-filter.svg';
import iconMultiSelect from '/img/icon-multi-select.svg';
import { useUserConfigStore } from '../stores/UserConfigStore';
import { ViewStyleNamesType, ViewStylesEnum } from '../configuration/constants/ViewStyle';
import updateUserConfig, { UserConfigType } from '../api/actions/updateUserConfig';
import {
  SortByEnum,
  SortByType,
  SortOrderEnum,
  SortOrderType,
  VideoTypes,
} from '../api/loader/loadVideoListByPage';
import { useFilterBarTempConf } from '../stores/FilterbarTempConf';
import { useVideoSelectionStore } from '../stores/VideoSelectionStore';
import Button from './Button';
import updateDownloadQueue from '../api/actions/updateDownloadQueue';
import { HideWatchedType } from '../configuration/constants/HideWatched';
import updateWatchedState from '../api/actions/updateWatchedState';
import '../pages/Playlist.css';
import queueReindex from '../api/actions/queueReindex';
import { ActivityContext } from './activityContext';

type FilterbarProps = {
  viewStyle: ViewStyleNamesType;
  hideWatched: HideWatchedType;
  showSort?: boolean;
  showLayouts?: boolean;
  heading?: string;
  showTypeFilter?: boolean;
  selectionOnly?: boolean;
  onPlaySelected?: (ids: string[]) => void;
  playlistEntries?: { youtube_id: string; title: string }[];
  videos: VideoType[];
  onDeleted: (message: string) => void;
};

const Filterbar = ({
  viewStyle,
  hideWatched,
  showSort = true,
  showLayouts = true,
  heading,
  showTypeFilter = false,
  selectionOnly = false,
  onPlaySelected,
  playlistEntries,
  videos,
  onDeleted,
}: FilterbarProps) => {
  const { userConfig, setUserConfig } = useUserConfigStore();
  const {
    selectIds,
    selectedVideoIds,
    clearSelected,
    showSelection,
    setShowSelection,
    removeVideoId,
  } = useVideoSelectionStore();

  const [showHidden, setShowHidden] = useState(false);
  const { filterHeight, setFilterHeight, showFilterItems, setShowFilterItems } =
    useFilterBarTempConf();
  const { refresh: refreshActivity } = useContext(ActivityContext);

  const currentViewStyle = userConfig[viewStyle];
  const currentHideWatched = userConfig[hideWatched];
  const isGridView = currentViewStyle === ViewStylesEnum.Grid;

  useEffect(() => {
    if (!showSort) {
      return;
    }

    if (currentViewStyle === ViewStylesEnum.Table) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setShowHidden(true);
    } else {
      setShowHidden(false);
    }
  }, [currentViewStyle, showSort]);

  const handleUserConfigUpdate = async (config: Partial<UserConfigType>) => {
    const updatedUserConfig = await updateUserConfig(config);
    const { data: updatedUserConfigData } = updatedUserConfig;

    if (updatedUserConfigData) {
      setUserConfig(updatedUserConfigData);
    }
  };

  useEffect(() => () => clearSelected(), [clearSelected]);
  const pageIds = videos.map(v => v.youtube_id);
  const fullPage = pageIds.length > 0 && pageIds.every(id => selectedVideoIds.includes(id));
  const admin = useIsAdmin();
  const [action, setAction] = useState('');
  const [review, setReview] = useState<ReturnType<typeof reviewedVideos>>([]);
  const [message, setMessage] = useState('');
  const [busy, setBusy] = useState(false);
  const running = useRef(false);
  const current = reviewedVideos(selectedVideoIds, playlistEntries ?? videos);
  const handleSelectedActionRun = async () => {
    if (!selectedVideoIds.length) return;
    setMessage('');
    if (!current.length) {
      setMessage(
        'Some selections are outside this list. Clear the selection and choose videos here.',
      );
      return;
    }
    if (action === 'delete' && admin) {
      setReview(current);
      return;
    }
    if (running.current) return;
    running.current = true;
    setBusy(true);
    let count = 0;
    const check = (res: { status: number }) => {
      if (res.status < 200 || res.status >= 300) throw Error();
    };
    try {
      if (action === 'watched' || action === 'unwatched') {
        for (const id of selectedVideoIds) {
          check(await updateWatchedState({ id, is_watched: action === 'watched' }));
          removeVideoId(id);
          count++;
        }
      } else if (action === 'redownload' && admin) {
        check(
          await updateDownloadQueue({
            youtubeIdStrings: selectedVideoIds.join('\n'),
            autostart: true,
            force: true,
          }),
        );
      } else if (action === 'reindex' && admin) {
        check(await queueReindex(selectedVideoIds, 'video'));
      } else return;
      setMessage('Processed ' + selectedVideoIds.length + ' videos.');
      refreshActivity();
      setAction('');
      clearSelected();
    } catch {
      setMessage('Stopped after ' + count + ' confirmed. Check the list before retrying.');
    } finally {
      running.current = false;
      setBusy(false);
      if (count) onDeleted('Updated ' + count + ' videos.');
    }
  };
  const confirmDelete = async () => {
    if (running.current || !review.length || !admin) return;
    if (
      current.length !== review.length ||
      review.some((v, i) => v.youtube_id !== current[i].youtube_id)
    ) {
      setReview([]);
      setMessage('Selection changed. Please review it again.');
      return;
    }
    running.current = true;
    setBusy(true);
    try {
      const { deleted, failed } = await deleteReviewed(review, deleteVideo, removeVideoId);
      const outcome = failed
        ? `Confirmed ${deleted} of ${review.length} deletions. Stopped at “${failed.title}”. Check the library before retrying.`
        : `Deleted ${deleted} video${deleted === 1 ? '' : 's'}.`;
      setMessage(outcome);
      setAction('');
      setReview([]);
      if (!failed) setShowSelection(false);
      onDeleted(outcome);
    } finally {
      running.current = false;
      setBusy(false);
    }
  };

  const selection = (showSelection || playlistEntries) && (
    <div className="cv-batch">
      <label>
        <input
          type="checkbox"
          name="select-video-page"
          disabled={busy || !pageIds.length}
          ref={input => {
            if (input)
              input.indeterminate = !fullPage && pageIds.some(id => selectedVideoIds.includes(id));
          }}
          checked={fullPage}
          onChange={() =>
            selectIds(
              fullPage
                ? selectedVideoIds.filter(id => !pageIds.includes(id))
                : [...selectedVideoIds, ...pageIds],
            )
          }
        />
        Select page
      </label>
      {!!playlistEntries?.length && (
        <button disabled={busy} onClick={() => selectIds(playlistEntries.map(e => e.youtube_id))}>
          Select all saved ({playlistEntries.length})
        </button>
      )}
      {!!selectedVideoIds.length && (
        <>
          <strong>{selectedVideoIds.length} selected</strong>
          {onPlaySelected && (
            <button
              type="button"
              disabled={busy || !current.length}
              onClick={() => onPlaySelected(selectedVideoIds)}
            >
              Play selected
            </button>
          )}
          <Button
            disabled={busy}
            onClick={() => {
              clearSelected();
              setAction('');
              setMessage('');
            }}
          >
            Clear
          </Button>
          <select
            disabled={busy}
            name="video-action"
            aria-label="Apply action"
            value={action}
            onChange={e => setAction(e.target.value)}
          >
            <option value="">Choose an action</option>
            <option value="watched">Mark as watched</option>
            <option value="unwatched">Mark as unwatched</option>
            {admin && <option value="redownload">Redownload</option>}
            {admin && <option value="reindex">Reindex</option>}
            {admin && <option value="delete">Delete…</option>}
          </select>
          {action && (
            <Button disabled={!selectedVideoIds.length || busy} onClick={handleSelectedActionRun}>
              {action === 'delete' ? 'Review deletion' : 'Apply'}
            </Button>
          )}
        </>
      )}
    </div>
  );
  return (
    <>
      <div className={playlistEntries ? 'view-controls cv-pl-toolbar' : 'view-controls'}>
        {playlistEntries && selection}
        {heading && <h2 className="cv-section">{heading}</h2>}
        <div className="view-icons">
          {!playlistEntries && (
            <button
              type="button"
              className="cv-select"
              aria-pressed={showSelection}
              onClick={() => {
                setShowSelection(!showSelection);
                setAction('');
                setMessage('');
              }}
            >
              <img alt="" src={iconMultiSelect} />
              {showSelection ? 'Done' : 'Select'}
            </button>
          )}
          {!selectionOnly && (
            <>
              {showFilterItems && (
                <div>
                  <span>Filter:</span>
                  <select
                    name="watched-status"
                    aria-label="Watched status"
                    value={currentHideWatched === null ? '' : currentHideWatched.toString()}
                    onChange={event => {
                      handleUserConfigUpdate({
                        [hideWatched]:
                          event.target.value === '' ? null : event.target.value === 'true',
                      }).catch(saveFailed);
                    }}
                  >
                    <option value="">All watched state</option>
                    <option value="true">Watched only</option>
                    <option value="false">Unwatched only</option>
                  </select>
                  {showTypeFilter && (
                    <select
                      name="video-type"
                      aria-label="Video type"
                      value={userConfig.vid_type_filter === null ? '' : userConfig.vid_type_filter}
                      onChange={event => {
                        handleUserConfigUpdate({
                          vid_type_filter:
                            event.target.value === '' ? null : (event.target.value as VideoTypes),
                        }).catch(saveFailed);
                      }}
                    >
                      <option value="">All Types</option>
                      <option value="videos">Videos</option>
                      <option value="streams">Streams</option>
                      <option value="shorts">Shorts</option>
                    </select>
                  )}
                  <input
                    name="filter-height"
                    aria-label="Height in pixels"
                    placeholder="height in px"
                    value={filterHeight}
                    onChange={e => setFilterHeight(e.target.value)}
                  />
                </div>
              )}
              <img
                src={iconFilter}
                alt="icon filter"
                onClick={() => setShowFilterItems(!showFilterItems)}
              />
              {showHidden && (
                <div className="sort">
                  <span>Sort:</span>
                  <select
                    name="sort_by"
                    id="sort"
                    value={userConfig.sort_by}
                    onChange={event => {
                      handleUserConfigUpdate({ sort_by: event.target.value as SortByType }).catch(
                        saveFailed,
                      );
                    }}
                  >
                    {Object.entries(SortByEnum).map(([key, value], idx) => {
                      return (
                        <option key={idx} value={value}>
                          {key}
                        </option>
                      );
                    })}
                  </select>
                  <select
                    name="sort_order"
                    id="sort-order"
                    value={userConfig.sort_order}
                    onChange={event => {
                      handleUserConfigUpdate({
                        sort_order: event.target.value as SortOrderType,
                      }).catch(saveFailed);
                    }}
                  >
                    {Object.entries(SortOrderEnum).map(([key, value], idx) => {
                      return (
                        <option key={idx} value={value}>
                          {key}
                        </option>
                      );
                    })}
                  </select>
                </div>
              )}
              {showSort && (
                <img
                  src={iconSort}
                  alt="sort-icon"
                  onClick={() => {
                    setShowHidden(!showHidden);
                  }}
                  id="animate-icon"
                />
              )}
              {userConfig.grid_items !== undefined && isGridView && (
                <div className="grid-count">
                  {userConfig.grid_items < 7 && (
                    <img
                      src={iconAdd}
                      onClick={() => {
                        handleUserConfigUpdate({ grid_items: userConfig.grid_items + 1 }).catch(
                          saveFailed,
                        );
                      }}
                      alt="grid plus row"
                    />
                  )}
                  {userConfig.grid_items > 3 && (
                    <img
                      src={iconSubstract}
                      onClick={() => {
                        handleUserConfigUpdate({ grid_items: userConfig.grid_items - 1 }).catch(
                          saveFailed,
                        );
                      }}
                      alt="grid minus row"
                    />
                  )}
                </div>
              )}
              {showLayouts && (
                <>
                  <img
                    src={iconGridView}
                    onClick={() => {
                      handleUserConfigUpdate({ [viewStyle]: ViewStylesEnum.Grid }).catch(
                        saveFailed,
                      );
                    }}
                    alt="grid view"
                  />
                  <img
                    src={iconListView}
                    onClick={() => {
                      handleUserConfigUpdate({ [viewStyle]: ViewStylesEnum.List }).catch(
                        saveFailed,
                      );
                    }}
                    alt="list view"
                  />
                  <img
                    src={iconTableView}
                    onClick={() => {
                      handleUserConfigUpdate({ [viewStyle]: ViewStylesEnum.Table }).catch(
                        saveFailed,
                      );
                    }}
                    alt="table view"
                  />
                </>
              )}{' '}
            </>
          )}
        </div>
      </div>
      {!playlistEntries && selection}
      {message && <p role="status">{message}</p>}
      {!!review.length && (
        <ConfirmAction
          title={`Delete ${review.length} video${review.length === 1 ? '' : 's'}?`}
          label="Delete permanently"
          busy={busy}
          onCancel={() => {
            setReview([]);
            setAction('');
          }}
          onConfirm={confirmDelete}
        >
          <p>
            This permanently deletes video files, indexed captions and comments for everyone.
            Deleted videos are excluded from future downloads until you allow them again in
            Settings.
          </p>
          <ul>
            {review.map(v => (
              <li key={v.youtube_id}>
                {v.title} <small>({v.youtube_id})</small>
              </li>
            ))}
          </ul>
        </ConfirmAction>
      )}
    </>
  );
};
export default Filterbar;
