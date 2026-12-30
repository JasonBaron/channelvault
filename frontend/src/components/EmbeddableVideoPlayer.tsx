import { loadFailed } from '../stores/RequestNotice';
import { useEffect, useRef, useState } from 'react';
import VideoPlayer from './VideoPlayer';
import loadVideoById, { VideoResponseType } from '../api/loader/loadVideoById';
import iconClose from '/img/icon-close.svg';
import iconEye from '/img/icon-eye.svg';
import iconThumb from '/img/icon-thumb.svg';
import WatchedCheckBox from './WatchedCheckBox';
import GoogleCast from './GoogleCast';
import formatNumbers from '../functions/formatNumbers';
import { Link, useSearchParams } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import loadPlaylistById from '../api/loader/loadPlaylistById';
import { useAppSettingsStore } from '../stores/AppSettingsStore';
import { ApiResponseType } from '../functions/APIClient';

type Playlist = {
  id: string;
  name: string;
};
type PlaylistList = Playlist[];

type EmbeddableVideoPlayerProps = {
  videoId: string;
  close: () => void;
  mini: boolean;
  startAt: string | null;
};

const EmbeddableVideoPlayer = ({ videoId, close, mini, startAt }: EmbeddableVideoPlayerProps) => {
  const inlinePlayerRef = useRef<HTMLDivElement>(null);
  const { appSettingsConfig } = useAppSettingsStore();

  const [, setSearchParams] = useSearchParams();

  const [refresh, setRefresh] = useState(true);

  const [videoResponse, setVideoResponse] = useState<ApiResponseType<VideoResponseType>>();
  const [playlists, setPlaylists] = useState<PlaylistList>();

  const { data: videoResponseData } = videoResponse ?? {};

  useEffect(() => {
    let active = true;
    (async () => {
      if (!videoId) {
        return;
      }

      if (!mini) inlinePlayerRef.current?.scrollIntoView();

      if (refresh || videoId !== videoResponseData?.youtube_id) {
        const videoResponse = await loadVideoById(videoId);

        const { data: videoResponseData } = videoResponse ?? {};

        if (!active || videoResponseData?.youtube_id !== videoId) return;
        const playlistIds = videoResponseData?.playlist || [];
        if (playlistIds !== undefined) {
          const playlists = await Promise.all(
            playlistIds.map(async playlistid => {
              const playlistResponse = await loadPlaylistById(playlistid);

              const { data: playlistResponseData } = playlistResponse ?? {};

              return playlistResponseData;
            }),
          );

          const playlistsFiltered = playlists
            .filter(playlist => {
              return playlist?.playlist_subscribed;
            })
            .map(playlist => {
              return {
                id: playlist?.playlist_id || '',
                name: playlist?.playlist_name || '',
              };
            });

          if (!active) return;
          setPlaylists(playlistsFiltered);
        }

        setVideoResponse(videoResponse);
        setRefresh(false);
      }
    })().catch(loadFailed);
    return () => {
      active = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [videoId, refresh]);

  if (videoResponseData?.youtube_id !== videoId || !videoId) {
    return <div ref={inlinePlayerRef} className="player-wrapper" />;
  }

  const video = videoResponseData;
  const name = video.title;
  const channelId = video.channel.channel_id;
  const channelName = video.channel.channel_name;
  const watched = video.player.watched;
  const sponsorblock = video.sponsorblock;
  const views = formatNumbers(video.stats.view_count);
  const hasLikes = video.stats.like_count;
  const likes = formatNumbers(video.stats.like_count);
  const hasDislikes = video.stats.dislike_count > 0 && appSettingsConfig.downloads.integrate_ryd;
  const dislikes = formatNumbers(video.stats.dislike_count);
  const cast = appSettingsConfig.application.enable_cast;

  return (
    <>
      <div ref={inlinePlayerRef} className="player-wrapper">
        <div className="video-player">
          <VideoPlayer
            key={video.youtube_id}
            video={videoResponseData}
            sponsorBlock={sponsorblock}
            startAt={startAt}
            embed={true}
            autoplay={true}
            onWatchStateChanged={() => {
              setRefresh(true);
            }}
          />

          {!mini && (
            <div className="player-title boxed-content">
              <img
                className="close-button"
                src={iconClose}
                alt="close-icon"
                title="Close player"
                onClick={() => {
                  close();
                  setSearchParams(params => {
                    const newParams = new URLSearchParams(params);
                    newParams.delete('videoId');
                    return newParams;
                  });
                  setRefresh(true);
                }}
              />

              <WatchedCheckBox
                id={videoId}
                title={video.title}
                watched={watched}
                onDone={() => {
                  setRefresh(true);
                }}
              />

              {cast && (
                <GoogleCast
                  video={video}
                  setRefresh={() => {
                    setRefresh(true);
                  }}
                  onWatchStateChanged={() => {
                    setRefresh(true);
                  }}
                />
              )}

              <div className="thumb-icon player-stats">
                <img src={iconEye} alt="views icon" />
                <span>{views}</span>
                {hasLikes && (
                  <>
                    <span>|</span>
                    <img src={iconThumb} alt="thumbs-up" />
                    <span>{likes}</span>
                  </>
                )}
                {hasDislikes && (
                  <>
                    <span>|</span>
                    <img className="dislike" src={iconThumb} alt="thumbs-down" />
                    <span>{dislikes}</span>
                  </>
                )}
              </div>

              <div className="player-channel-playlist">
                <h3>
                  <Link to={Routes.Channel(channelId)}>{channelName}</Link>
                </h3>

                {playlists?.map(({ id, name }) => {
                  return (
                    <h5 key={id}>
                      <Link to={Routes.Playlist(id)}>{name}</Link>
                    </h5>
                  );
                })}
              </div>

              <Link to={Routes.Video(videoId)}>
                <h2 id="video-title">{name}</h2>
              </Link>
            </div>
          )}
        </div>
      </div>
    </>
  );
};

export default EmbeddableVideoPlayer;
