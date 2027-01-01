import { HelpLink } from '../components/HelpLink';
import { loadFailed } from '../stores/RequestNotice';
import PlaybackActions from '../components/PlaybackActions';
import { queueForVideo, stepPlayback, type Playback } from '../functions/playlistPlayback';
import type { WatchTarget } from '../components/PlaybackHost';
import { Link, useNavigate } from 'react-router-dom';
import loadVideoById, { VideoResponseType } from '../api/loader/loadVideoById';
import { Fragment, useCallback, useRef, useEffect, useState } from 'react';
import PlaylistAudio from '../components/PlaylistAudio';
import VideoPlayer from '../components/VideoPlayer';
import iconStarFull from '/img/icon-star-full.svg';
import iconStarEmpty from '/img/icon-star-empty.svg';
import iconStarHalf from '/img/icon-star-half.svg';
import Routes from '../configuration/routes/RouteList';
import Linkify from '../components/Linkify';
import loadSimilarVideosById from '../api/loader/loadSimilarVideosById';
import VideoList from '../components/VideoList';
import humanFileSize from '../functions/humanFileSize';
import ScrollToTopOnNavigate from '../components/ScrollToTop';
import ChannelOverview from '../components/ChannelOverview';
import deleteVideo from '../api/actions/deleteVideo';
import capitalizeFirstLetter from '../functions/capitalizeFirstLetter';
import formatDate from '../functions/formatDates';
import formatNumbers from '../functions/formatNumbers';
import GoogleCast from '../components/GoogleCast';
import WatchedCheckBox from '../components/WatchedCheckBox';
import convertStarRating from '../functions/convertStarRating';
import loadPlaylistList, { PlaylistsResponseType } from '../api/loader/loadPlaylistList';
import PaginationDummy from '../components/PaginationDummy';
import updateCustomPlaylist from '../api/actions/updateCustomPlaylist';
import loadCommentsbyVideoId, { CommentsResponseType } from '../api/loader/loadCommentsbyVideoId';
import CommentBox from '../components/CommentBox';
import Button from '../components/Button';
import loadVideoNav, { VideoNavResponseType } from '../api/loader/loadVideoNav';
import useIsAdmin from '../functions/useIsAdmin';
import ToggleConfig from '../components/ToggleConfig';
import loadPlaylistById, { PlaylistType } from '../api/loader/loadPlaylistById';
import { useAppSettingsStore } from '../stores/AppSettingsStore';
import { FileSizeUnits } from '../api/actions/updateUserConfig';
import { useUserConfigStore } from '../stores/UserConfigStore';
import NotFound from './NotFound';
import { ApiResponseType } from '../functions/APIClient';
import VideoThumbnail from '../components/VideoThumbail';
import { ViewStylesEnum, ViewStylesType } from '../configuration/constants/ViewStyle';
import bitsToBytes from '../functions/bitsToBytes';

const isInPlaylist = (videoId: string, playlist: PlaylistType) => {
  return playlist.playlist_entries.some(entry => {
    return entry.youtube_id === videoId;
  });
};

type VideoProps = {
  target: WatchTarget;
  mini: boolean;
  close: () => void;
  advance: (id: string, state: { playback?: Playback; playlistIdForAutoplay?: string }) => void;
};

type PlaylistNavPreviousItemType = {
  youtube_id: string;
  vid_thumb: string;
  idx: number;
  title: string;
};

type PlaylistNavNextItemType = {
  youtube_id: string;
  vid_thumb: string;
  idx: number;
  title: string;
};

type PlaylistNavItemType = {
  playlist_meta: {
    current_idx: string;
    playlist_id: string;
    playlist_name: string;
    playlist_channel: string;
  };
  playlist_previous: PlaylistNavPreviousItemType;
  playlist_next: PlaylistNavNextItemType;
};

export type PlaylistNavType = PlaylistNavItemType[];

export type SponsorBlockSegmentType = {
  category: string;
  actionType: string;
  segment: number[];
  UUID: string;
  videoDuration: number;
  locked: number;
  votes: number;
};

export type SponsorBlockType = {
  last_refresh: number;
  has_unlocked: boolean;
  is_enabled: boolean;
  segments: SponsorBlockSegmentType[];
  message?: string;
};

const Video = ({
  restored,
  target,
  mini,
  advance,
  close,
}: VideoProps & { restored?: Playback }) => {
  const {
    videoId,
    location: { state },
  } = target;
  const navigate = useNavigate();
  const queue: Playback | undefined = restored ?? state?.playback;
  const playback = queue?.ids[queue.position] === videoId ? queue : undefined;
  const [stopped, setStopped] = useState(false);
  function changeMode(time: number, paused: boolean) {
    if (!playback) return;
    const next = { ...playback, audio: !playback.audio, offset: time, paused };
    advance(videoId, { playback: next });
  }
  function step(direction: 1 | -1) {
    const next = playback && stepPlayback(playback, direction);
    if (next) advance(next.ids[next.position], { playback: next });
  }
  const isAdmin = useIsAdmin();
  const { appSettingsConfig } = useAppSettingsStore();
  const { userConfig } = useUserConfigStore();

  const [seekToTimestamp, setSeekToTimestamp] = useState<number>();
  const [playlistAutoplay, setPlaylistAutoplay] = useState(!!state?.playlistIdForAutoplay);
  const [playlistIdForAutoplay, setPlaylistIDForAutoplay] = useState<string | undefined>(
    state?.playlistIdForAutoplay ?? '',
  );
  const [descriptionExpanded, setDescriptionExpanded] = useState(false);
  const [excludeDeleted, setExcludeDeleted] = useState(true);
  const [deleteError, setDeleteError] = useState('');
  const deleteDialog = useRef<HTMLDialogElement>(null);
  const listDialog = useRef<HTMLDialogElement>(null);
  const [listError, setListError] = useState('');
  const [busy, setBusy] = useState(false);
  const [refreshVideoList, setRefreshVideoList] = useState(false);

  const reload = useCallback(() => setRefreshVideoList(true), []);
  const [videoResponse, setVideoResponse] = useState<ApiResponseType<VideoResponseType>>();
  const [similarVideos, setSimilarVideos] = useState<ApiResponseType<VideoResponseType[]>>();
  const [videoPlaylistNav, setVideoPlaylistNav] =
    useState<ApiResponseType<VideoNavResponseType[]>>();
  const [customPlaylistsResponse, setCustomPlaylistsResponse] =
    useState<ApiResponseType<PlaylistsResponseType>>();
  const [commentsResponse, setCommentsResponse] = useState<ApiResponseType<CommentsResponseType>>();

  const { data: videoResponseData, error: videoResponseError } = videoResponse ?? {};
  const { data: similarVideosResponseData } = similarVideos ?? {};
  const { data: videoPlaylistNavResponseData } = videoPlaylistNav ?? {};
  const { data: customPlaylistsResponseData } = customPlaylistsResponse ?? {};
  const { data: commentsResponseData } = commentsResponse ?? {};

  const handleTimestampClick = (seconds: number) => {
    setSeekToTimestamp(seconds);
  };

  useEffect(() => {
    let active = true;
    (async () => {
      if (refreshVideoList || videoId !== videoResponseData?.youtube_id) {
        const videoByIdResponse = await loadVideoById(videoId);
        if (!active) return;
        setVideoResponse(videoByIdResponse);

        const similarVideosResponse = await loadSimilarVideosById(videoId);
        const customPlaylistsResponse = await loadPlaylistList({ type: 'custom' });
        const videoNavResponse = await loadVideoNav(videoId);

        try {
          const commentsResponse = await loadCommentsbyVideoId(videoId);
          if (active) setCommentsResponse(commentsResponse);
        } catch (e) {
          console.log('Comments not found', e);
        }

        if (!active) return;
        setSimilarVideos(similarVideosResponse);
        setVideoPlaylistNav(videoNavResponse);
        setCustomPlaylistsResponse(customPlaylistsResponse);

        setRefreshVideoList(false);
      }
    })().catch(loadFailed);
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [videoId, refreshVideoList]);

  const errorMessage = videoResponseError?.error;

  if (errorMessage) {
    if (playback)
      return (
        <div className="boxed-content cv-pl-actions">
          <p role="alert">This playlist entry is unavailable.</p>
          <Link to={Routes.Playlist(playback.id)}>{playback.name}</Link>
          {stepPlayback(playback, 1) && <button onClick={() => step(1)}>Next</button>}
        </div>
      );
    return <NotFound failType="video" />;
  }

  if (!videoResponseData || videoResponseData.youtube_id !== videoId) {
    return [];
  }

  const video = videoResponseData;
  const watched = video.player.watched;
  const playlistNav = videoPlaylistNavResponseData;
  const sponsorBlock = video.sponsorblock;
  const customPlaylists = customPlaylistsResponseData?.data;
  const starRating = convertStarRating(video?.stats?.average_rating);
  const comments = commentsResponseData;
  const useSiUnits = userConfig.file_size_unit === FileSizeUnits.Metric;

  const cast = appSettingsConfig.application.enable_cast;
  const audioFile =
    video.streams?.some(s => s.type === 'audio') && !video.streams.some(s => s.type === 'video');
  const extract = playback?.audio && !audioFile;

  // The same keyed player stays mounted even when the details disappear.
  const player = (
    <PlaylistAudio
      key={[videoId, playback?.id, playback?.position, !!playback?.audio, !!extract].join(':')}
      id={extract ? videoId : undefined}
      video={() => changeMode(playback?.offset ?? 0, !!playback?.paused)}
    >
      {audioSource => (
        <VideoPlayer
          key={video.youtube_id}
          startAt={new URLSearchParams(target.location.search).get('t')}
          queue={playback}
          audioSource={audioSource}
          changeMode={playback ? changeMode : undefined}
          video={video}
          sponsorBlock={sponsorBlock}
          autoplay={playback ? !playback.paused && !stopped : playlistAutoplay}
          seekToTimestamp={seekToTimestamp}
          setSeekToTimestamp={setSeekToTimestamp}
          onWatchStateChanged={() => {
            setRefreshVideoList(true);
          }}
          onVideoEnd={() => {
            if (playback) {
              if (!stopped) step(1);
              return;
            }
            if (!playlistAutoplay) {
              return;
            }

            const playlist = videoPlaylistNavResponseData?.find(playlist => {
              return playlist.playlist_meta.playlist_id === playlistIdForAutoplay;
            });
            const nextYoutubeId = playlist?.playlist_next?.youtube_id;

            if (nextYoutubeId) {
              advance(nextYoutubeId, { playlistIdForAutoplay });
            }
          }}
        />
      )}
    </PlaylistAudio>
  );
  if (mini) return player;

  return (
    <>
      <title>{`ChannelVault | ${video.title}`}</title>
      <ScrollToTopOnNavigate />

      {playback && (
        <nav className="boxed-content" aria-label="Playlist playback">
          <div className="button-box">
            <Link to={Routes.Playlist(playback.id)}>{playback.name}</Link>
            <span>
              {playback.audio && 'Audio only · '}
              {playback.shuffled ? 'Shuffle · ' : ''}
              {playback.position + 1} of {playback.ids.length}
            </span>
            <Button label="Previous" disabled={playback.position === 0} onClick={() => step(-1)} />
            <Button
              label="Next"
              disabled={playback.position + 1 === playback.ids.length}
              onClick={() => step(1)}
            />
            <Button
              label={stopped ? 'Start autoplay' : 'Stop autoplay'}
              onClick={() => {
                setPlaylistAutoplay(false);
                setStopped(value => !value);
              }}
            />
          </div>
        </nav>
      )}
      {player}

      <div className="boxed-content">
        <section className="cv-watch" aria-labelledby="video-title">
          <div className="cv-watch-title">
            <h1 id="video-title">{video.title}</h1>
            {cast && <GoogleCast video={video} setRefresh={reload} onWatchStateChanged={reload} />}
          </div>
          <div className="cv-watch-meta">
            <span>Published {formatDate(video.published)}</span>
            {video.media_size != null && <span>{humanFileSize(video.media_size, useSiUnits)}</span>}
            {video.streams?.some(s => s.type === 'audio') &&
              !video.streams.some(s => s.type === 'video') && <span>Audio only</span>}
            {video.stats?.view_count != null && (
              <span>
                {formatNumbers(video.stats.view_count)}{' '}
                {video.stats.view_count === 1 ? 'view' : 'views'}
              </span>
            )}
            {video.stats?.like_count != null && (
              <span>
                {formatNumbers(video.stats.like_count)}{' '}
                {video.stats.like_count === 1 ? 'like' : 'likes'}
              </span>
            )}
            {video.stats?.dislike_count > 0 && (
              <span>
                {formatNumbers(video.stats.dislike_count)}{' '}
                {video.stats.dislike_count === 1 ? 'dislike' : 'dislikes'}
              </span>
            )}
            {video.active ? (
              <a
                href={'https://www.youtube.com/watch?v=' + videoId}
                target="_blank"
                rel="noopener noreferrer"
              >
                YouTube ↗
              </a>
            ) : (
              <span>Unavailable on YouTube</span>
            )}
            <span className="cv-watch-seen">
              <WatchedCheckBox id={videoId} title={video.title} watched={watched} onDone={reload} />
              {watched ? 'Watched' : 'Unwatched'}
            </span>
          </div>
          <div className="cv-watch-row">
            <HelpLink topic="player">Playback help</HelpLink>
            <ChannelOverview
              channelId={video.channel.channel_id}
              channelname={video.channel.channel_name}
              channelSubs={video.channel.channel_subs}
              channelSubscribed={video.channel.channel_subscribed}
              channelThumbUrl={video.channel.channel_thumb_url}
              setRefresh={setRefreshVideoList}
            />
            <PlaybackActions
              video={video}
              add={() => {
                setListError('');
                listDialog.current?.showModal();
              }}
              remove={() => {
                setExcludeDeleted(true);
                setDeleteError('');
                deleteDialog.current?.showModal();
              }}
              reload={reload}
            />
          </div>
          {isAdmin && (
            <dialog className="cv-confirm" ref={deleteDialog} aria-label="Delete video">
              <h2>Delete this video permanently?</h2>
              <p>{video.title}</p>
              <label>
                <input
                  name="exclude-deleted"
                  type="checkbox"
                  checked={excludeDeleted}
                  onChange={e => setExcludeDeleted(e.target.checked)}
                />{' '}
                Do not download again
              </label>
              {deleteError && <p role="alert">{deleteError}</p>}
              <div className="cv-pl-actions">
                <button disabled={busy} onClick={() => deleteDialog.current?.close()}>
                  Cancel
                </button>
                <button
                  className="danger-button"
                  disabled={busy}
                  onClick={async () => {
                    setBusy(true);
                    try {
                      const response = await deleteVideo(videoId, excludeDeleted);
                      if (response.status !== 204) throw Error();
                      close();
                      navigate(Routes.Channel(video.channel.channel_id));
                    } catch {
                      setDeleteError(
                        'Could not confirm deletion. Check the library before retrying.',
                      );
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  Delete
                </button>
              </div>
            </dialog>
          )}
          <dialog className="cv-confirm" ref={listDialog} aria-label="Add to playlist">
            <h2>Add to playlist</h2>
            {customPlaylists?.map(playlist => {
              const selected = isInPlaylist(videoId, playlist);
              return (
                <button
                  key={playlist.playlist_id}
                  className="cv-refresh-choice"
                  aria-pressed={selected}
                  disabled={busy || refreshVideoList}
                  onClick={async () => {
                    setBusy(true);
                    setListError('');
                    try {
                      const response = await updateCustomPlaylist(
                        selected ? 'remove' : 'create',
                        playlist.playlist_id,
                        videoId,
                      );
                      if (response.status < 200 || response.status >= 300) throw Error();
                      reload();
                    } catch {
                      setListError('Could not confirm this playlist change. Reload to check.');
                    } finally {
                      setBusy(false);
                    }
                  }}
                >
                  {selected ? '✓ ' : ''}
                  {playlist.playlist_name}
                </button>
              );
            })}
            {listError && <p role="alert">{listError}</p>}
            <div className="cv-pl-actions">
              <Link to={Routes.Playlists}>Create playlist</Link>
              <button onClick={() => listDialog.current?.close()}>Done</button>
            </div>
          </dialog>
          <div className="cv-watch-description">
            {video.description && (
              <p
                id={descriptionExpanded ? 'text-expand-expanded' : 'text-expand'}
                className="description-text"
              >
                <Linkify onTimestampClick={handleTimestampClick}>{video.description}</Linkify>
              </p>
            )}
            {descriptionExpanded && (
              <>
                <div className="cv-watch-meta">
                  {video.streams &&
                    video.streams.map(stream => {
                      return (
                        <p key={stream.index}>
                          {capitalizeFirstLetter(stream.type)}: {stream.codec}{' '}
                          {humanFileSize(bitsToBytes(stream.bitrate), useSiUnits)}/s
                          {stream.width && (
                            <>
                              <span className="space-carrot">|</span> {stream.width}x{stream.height}
                            </>
                          )}{' '}
                        </p>
                      );
                    })}
                  {video?.stats && starRating && (
                    <div className="rating-stars">
                      {starRating?.map?.((star, index) => {
                        if (star === 'full') {
                          return <img key={index} src={iconStarFull} alt={star} />;
                        }

                        if (star === 'half') {
                          return <img key={index} src={iconStarHalf} alt={star} />;
                        }

                        return <img key={index} src={iconStarEmpty} alt={star} />;
                      })}
                    </div>
                  )}

                  {video.vid_last_refresh && (
                    <small>Last refreshed {formatDate(video.vid_last_refresh)}</small>
                  )}
                </div>
                {!!video.tags?.length && (
                  <div className="video-tag-box">
                    {video.tags.map(tag => (
                      <span key={tag} className="video-tag">
                        {tag}
                      </span>
                    ))}
                  </div>
                )}
              </>
            )}
            <button
              type="button"
              aria-expanded={descriptionExpanded}
              onClick={() => setDescriptionExpanded(!descriptionExpanded)}
            >
              {descriptionExpanded ? 'Show less' : 'Show more'}
            </button>
          </div>
        </section>
        {playlistNav && (
          <>
            {playlistNav.map(playlistItem => {
              return (
                <div key={playlistItem.playlist_meta.playlist_id} className="playlist-wrap">
                  <Link to={Routes.Playlist(playlistItem.playlist_meta.playlist_id)}>
                    <h3>
                      Playlist [{playlistItem.playlist_meta.current_idx + 1}
                      ]: {playlistItem.playlist_meta.playlist_name}
                    </h3>
                  </Link>

                  {!playback && (
                    <ToggleConfig
                      name="playlist-autoplay"
                      text="Autoplay:"
                      value={
                        playlistAutoplay &&
                        playlistIdForAutoplay === playlistItem.playlist_meta.playlist_id
                      }
                      updateCallback={(_, checked) => {
                        if (checked) {
                          setPlaylistIDForAutoplay(playlistItem.playlist_meta.playlist_id);
                          setPlaylistAutoplay(true);

                          return;
                        }

                        setPlaylistIDForAutoplay('');
                        setPlaylistAutoplay(false);
                      }}
                    />
                  )}

                  <div className="playlist-nav">
                    <div className="playlist-nav-item">
                      {playlistItem.playlist_previous && (
                        <>
                          <Link to={Routes.Video(playlistItem.playlist_previous.youtube_id)}>
                            <VideoThumbnail
                              videoThumbUrl={playlistItem.playlist_previous.vid_thumb}
                            />
                          </Link>
                          <div className="playlist-desc">
                            <p>Previous:</p>
                            <Link to={Routes.Video(playlistItem.playlist_previous.youtube_id)}>
                              <h3>
                                [{playlistItem.playlist_previous.idx + 1}]{' '}
                                {playlistItem.playlist_previous.title}
                              </h3>
                            </Link>
                          </div>
                        </>
                      )}
                    </div>
                    <div className="playlist-nav-item">
                      {playlistItem.playlist_next && (
                        <>
                          <div className="playlist-desc">
                            <p>Next:</p>
                            <Link to={Routes.Video(playlistItem.playlist_next.youtube_id)}>
                              <h3>
                                [{playlistItem.playlist_next.idx + 1}]{' '}
                                {playlistItem.playlist_next.title}
                              </h3>
                            </Link>
                          </div>
                          <Link to={Routes.Video(playlistItem.playlist_next.youtube_id)}>
                            <VideoThumbnail videoThumbUrl={playlistItem.playlist_next.vid_thumb} />
                          </Link>
                        </>
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </>
        )}

        <div className="description-box">
          <h3>Similar Videos</h3>
          <div className="video-list grid grid-3" id="similar-videos">
            <VideoList
              videoList={similarVideosResponseData}
              viewStyle={ViewStylesEnum.Grid as ViewStylesType}
              refreshVideoList={setRefreshVideoList}
              allowInlinePlay={false}
            />
          </div>
        </div>

        {(commentsResponse?.status === 404 || comments?.length === 0) && (
          <div className="comments-section">
            <span>No comments are indexed for this video.</span>
          </div>
        )}

        {!!comments?.length && (
          <div className="comments-section">
            <h3>Comments: {video.comment_count || comments.length}</h3>
            <div id="comments-list" className="comments-list">
              {comments?.map(comment => {
                return (
                  <Fragment key={comment.comment_id}>
                    <CommentBox comment={comment} onTimestampClick={handleTimestampClick} />
                  </Fragment>
                );
              })}
            </div>
          </div>
        )}
        <div className="boxed-content-empty" />
      </div>

      <PaginationDummy />
    </>
  );
};

export default function VideoPage(props: VideoProps) {
  const {
    videoId,
    location: { search },
  } = props.target;
  const params = new URLSearchParams(search);
  const playlist = params.get('playlist');
  if (videoId && playlist && /^[a-zA-Z0-9_-]{1,200}$/.test(playlist)) {
    const seconds = Number(params.get('t'));
    return (
      <RestoreQueue
        {...props}
        key={videoId + search}
        video={videoId}
        id={playlist}
        offset={params.has('t') && Number.isFinite(seconds) && seconds >= 0 ? seconds : undefined}
      />
    );
  }
  return <Video key={videoId} {...props} />;
}

function RestoreQueue({
  video,
  id,
  offset,
  ...props
}: VideoProps & { video: string; id: string; offset?: number }) {
  const [queue, setQueue] = useState<Playback | null>();
  useEffect(() => {
    let active = true;
    void loadPlaylistById(id, true)
      .then(({ data }) => {
        if (active)
          setQueue(data?.playlist_id === id ? (queueForVideo(data, video, offset) ?? null) : null);
      })
      .catch(() => {
        if (active) setQueue(null);
      });
    return () => {
      active = false;
    };
  }, [id, video, offset]);
  if (queue === undefined) return <p role="status">Loading playlist…</p>;
  return (
    <>
      {!queue && <p role="status">Playlist unavailable. Playing this video on its own.</p>}
      <Video {...props} restored={queue ?? undefined} />
    </>
  );
}
