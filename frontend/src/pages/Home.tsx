import { loadFailed } from '../stores/RequestNotice';
import useIsAdmin from '../functions/useIsAdmin';
import ChannelFilter from '../components/ChannelFilter';
import WatchHistory from '../components/WatchHistory';
import Cinema from '../components/Cinema';
import LayoutPicker from '../components/LayoutPicker';
import { useEffect, useMemo, useState } from 'react';
import { Link, useOutletContext, useSearchParams } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import Pagination from '../components/Pagination';
import loadVideoListByFilter, {
  VideoListByFilterResponseType,
  VideoTypes,
  WatchTypes,
  WatchTypesEnum,
} from '../api/loader/loadVideoListByPage';
import VideoList from '../components/VideoList';
import { ChannelType } from './Channels';
import { OutletContextType } from './Base';
import Filterbar from '../components/Filterbar';
import {
  ViewStyleNames,
  ViewStyleNamesType,
  ViewStylesEnum,
} from '../configuration/constants/ViewStyle';
import ScrollToTopOnNavigate from '../components/ScrollToTop';
import { PlaybackRequest } from '../components/PlaybackHost';
import { SponsorBlockType } from './Video';
import { useUserConfigStore } from '../stores/UserConfigStore';
import { useFilterBarTempConf } from '../stores/FilterbarTempConf';
import { HideWatchedName, HideWatchedType } from '../configuration/constants/HideWatched';

export type PlayerType = {
  resume_playlist?: string;
  watched: boolean;
  duration: number;
  duration_str: string;
  progress: number;
  position: number;
};

export type StatsType = {
  view_count: number;
  like_count: number;
  dislike_count: number;
  average_rating: number;
};

export type StreamType = {
  type: string;
  index: number;
  codec: string;
  width?: number;
  height?: number;
  bitrate: number;
};

export type Subtitles = {
  ext: string;
  url: string;
  name: string;
  lang: string;
  source: string;
  media_url: string;
};

export type VideoChapter = {
  startTime: number;
  endTime: number;
  text: string;
};

export type VideoType = {
  active: boolean;
  category: string[];
  channel: ChannelType;
  chapters?: VideoChapter[];
  preview_url?: string;
  date_downloaded: number;
  description: string;
  comment_count?: number;
  media_size: number;
  media_url: string;
  player: PlayerType;
  published: string;
  sponsorblock?: SponsorBlockType;
  playlist: string[];
  stats: StatsType;
  streams: StreamType[] | undefined;
  subtitles: Subtitles[];
  tags: string[];
  title: string;
  vid_last_refresh: string;
  vid_thumb_url: string;
  vid_type: string;
  youtube_id: string;
};

export type DownloadsType = {
  limit_speed: boolean;
  sleep_interval: number;
  autodelete_days: boolean;
  format: boolean;
  format_sort: boolean;
  add_metadata: boolean;
  subtitle: boolean;
  subtitle_source: boolean;
  subtitle_index: boolean;
  comment_max: boolean;
  comment_sort: string;
  cookie_import: boolean;
  throttledratelimit: boolean;
  extractor_lang: boolean;
  integrate_ryd: boolean;
  integrate_sponsorblock: boolean;
};

export type ConfigType = {
  enable_cast: boolean;
  downloads: DownloadsType;
};

const Home = () => {
  const isAdmin = useIsAdmin();
  const { userConfig } = useUserConfigStore();
  const { currentPage, setCurrentPage, cinema } = useOutletContext() as OutletContextType;
  const [searchParams, setSearchParams] = useSearchParams();
  const channels = useMemo(
    () => [...new Set(searchParams.getAll('channel').filter(Boolean))],
    [searchParams],
  );
  const pageFilters = new URLSearchParams(searchParams);
  pageFilters.delete('page');

  function changeChannels(ids: string[]) {
    const next = new URLSearchParams(pageFilters);
    next.delete('channel');
    for (const id of ids) next.append('channel', id);
    setSearchParams(next);
  }
  const videoId = searchParams.get('videoId');

  const [refreshVideoList, setRefreshVideoList] = useState(false);

  const [results, setResults] = useState<{
    channels: string[];
    page?: VideoListByFilterResponseType;
    resume?: VideoType[];
  }>();
  const { filterHeight } = useFilterBarTempConf();
  const current = results?.channels === channels ? results : undefined;
  const videoList = current?.page?.data;
  const pagination = current?.page?.paginate;
  const continueVideos = current?.resume;
  function hideSuggestion(id: string) {
    setResults(
      previous =>
        previous && {
          ...previous,
          resume: previous.resume?.filter(video => video.youtube_id !== id),
        },
    );
    setRefreshVideoList(true);
  }
  const hasVideos = videoList?.length !== 0;

  const isGridView = userConfig.view_style_home === ViewStylesEnum.Grid;
  const cinematic = cinema && isGridView;
  const inProgress = Boolean(continueVideos?.length);
  const gridView = isGridView ? `boxed-${userConfig.grid_items}` : '';
  const gridViewGrid = isGridView ? `grid-${userConfig.grid_items}` : '';
  const isTableView = userConfig.view_style_home === ViewStylesEnum.Table;

  useEffect(() => {
    let active = true;
    (async () => {
      const videos = await loadVideoListByFilter({
        page: currentPage,
        channel: channels,
        watch:
          userConfig.hide_watched === null
            ? null
            : ((userConfig.hide_watched
                ? WatchTypesEnum.Watched
                : WatchTypesEnum.Unwatched) as WatchTypes),
        type: userConfig.vid_type_filter as VideoTypes,
        sort: userConfig.sort_by,
        order: userConfig.sort_order,
        height: filterHeight,
      }).catch(() => undefined);
      if (!active) return;
      const resume = videos?.data
        ? await loadVideoListByFilter({ watch: 'continue', channel: channels }).catch(
            () => undefined,
          )
        : undefined;
      if (!active) return;
      setResults({ channels, page: videos?.data, resume: resume?.data?.data });
      setRefreshVideoList(false);
    })().catch(loadFailed);
    return () => {
      active = false;
    };
  }, [
    channels,
    refreshVideoList,
    userConfig.sort_by,
    userConfig.sort_order,
    userConfig.hide_watched,
    userConfig.vid_type_filter,
    filterHeight,
    currentPage,
    videoId,
  ]);

  return (
    <>
      <title>ChannelVault</title>
      <ScrollToTopOnNavigate />

      <PlaybackRequest videoId={videoId} />

      <div className={`boxed-content cv-library ${gridView}`}>
        <div className="cv-heading">
          <h1>Library</h1>
          <div className="cv-playlist-filters">
            <ChannelFilter source="video" selected={channels} change={changeChannels} />
            <WatchHistory />
            <LayoutPicker />
          </div>
        </div>
        {cinematic && !videoId && (
          <Cinema
            key={inProgress ? 'continue' : currentPage}
            videos={(inProgress ? continueVideos : videoList) ?? []}
            resume={inProgress}
            onHidden={hideSuggestion}
          />
        )}
        {continueVideos && inProgress && !isTableView && (
          <details
            key={cinematic ? 'cinema' : 'standard'}
            className="cv-continue"
            open={!cinematic || Boolean(videoId)}
          >
            <summary>Continue watching ({continueVideos.length})</summary>
            <div className={`video-list ${userConfig.view_style_home} ${gridViewGrid}`}>
              <VideoList
                videoList={continueVideos}
                onHidden={hideSuggestion}
                allowInlinePlay={false}
                viewStyle={userConfig.view_style_home}
                refreshVideoList={setRefreshVideoList}
              />
            </div>
          </details>
        )}
        <Filterbar
          videos={[...(videoList ?? []), ...(!isTableView ? (continueVideos ?? []) : [])]}
          onDeleted={() => setRefreshVideoList(true)}
          viewStyle={ViewStyleNames.Home as ViewStyleNamesType}
          hideWatched={HideWatchedName.Home as HideWatchedType}
          showTypeFilter={true}
          showLayouts={false}
          heading={
            userConfig.sort_by === 'downloaded' && userConfig.sort_order === 'desc'
              ? 'Recently added'
              : 'Videos'
          }
        />
      </div>

      <div className={`boxed-content cv-library ${gridView}`}>
        <div className={`video-list ${userConfig.view_style_home} ${gridViewGrid}`}>
          {current && !current.page ? (
            <p role="alert">
              Could not load videos.{' '}
              <button type="button" onClick={() => setRefreshVideoList(true)}>
                Retry
              </button>
            </p>
          ) : (
            <VideoList
              videoList={videoList}
              viewStyle={userConfig.view_style_home}
              refreshVideoList={setRefreshVideoList}
            />
          )}
          {!hasVideos && !channels.length && isAdmin && (
            <p>
              If you've already added a channel or playlist, try going to the{' '}
              <Link to={Routes.Downloads}>downloads page</Link> to start the scan and download
              tasks.
            </p>
          )}
        </div>
      </div>

      {pagination && (
        <div className="boxed-content">
          <Pagination
            pagination={{ ...pagination, params: pageFilters.toString() }}
            setPage={setCurrentPage}
          />
        </div>
      )}
    </>
  );
};

export default Home;
