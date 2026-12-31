import DismissResume from './DismissResume';
import { resumeUrl } from '../functions/resumeUrl';
import { playbackState, type Playback } from '../functions/playlistPlayback';
import { Link, useSearchParams } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import { VideoType } from '../pages/Home';
import iconPlay from '/img/icon-play.svg';
import iconDotMenu from '/img/icon-dot-menu.svg';
import iconClose from '/img/icon-close.svg';
import formatDate from '../functions/formatDates';
import WatchedCheckBox from './WatchedCheckBox';
import MoveVideoMenu from './MoveVideoMenu';
import { useState } from 'react';
import deleteVideoProgressById from '../api/actions/deleteVideoProgressById';
import VideoThumbnail from './VideoThumbail';
import { ViewStylesType } from '../configuration/constants/ViewStyle';
import { useVideoSelectionStore } from '../stores/VideoSelectionStore';

type VideoListItemProps = {
  playback?: Playback;
  video: VideoType;
  viewStyle: ViewStylesType;
  playlistId?: string;
  showReorderButton?: boolean;
  allowInlinePlay?: boolean;
  onHidden?: (id: string) => void;
  refreshVideoList: (refresh: boolean) => void;
};

const VideoListItem = ({
  playback,
  video,
  viewStyle,
  playlistId,
  showReorderButton = false,
  allowInlinePlay = true,
  onHidden,
  refreshVideoList,
}: VideoListItemProps) => {
  const [, setSearchParams] = useSearchParams();

  const [showReorderMenu, setShowReorderMenu] = useState(false);
  const { selectedVideoIds, appendVideoId, removeVideoId, showSelection } =
    useVideoSelectionStore();

  if (!video) {
    return <p>No video found.</p>;
  }

  return (
    <div className={`video-item ${viewStyle}`}>
      {onHidden && <DismissResume id={video.youtube_id} title={video.title} onHidden={onHidden} />}
      {(showSelection || !!playlistId) && (
        <div className="video-item-select-wrapper">
          <input
            type="checkbox"
            name="selected-video"
            value={video.youtube_id}
            className="cv-pick"
            aria-label={`Select ${video.title}`}
            checked={selectedVideoIds.includes(video.youtube_id)}
            onChange={e =>
              e.target.checked ? appendVideoId(video.youtube_id) : removeVideoId(video.youtube_id)
            }
          />
        </div>
      )}
      <Link
        to={
          onHidden
            ? resumeUrl(video.youtube_id, video.player.position, video.player.resume_playlist)
            : Routes.Video(video.youtube_id)
        }
        state={playbackState(playback, video.youtube_id)}
        onClick={event => {
          if (
            !playback &&
            allowInlinePlay &&
            !event.metaKey &&
            !event.ctrlKey &&
            !event.shiftKey &&
            !event.altKey
          ) {
            event.preventDefault();
            setSearchParams(params => {
              const newParams = new URLSearchParams(params);
              newParams.set('videoId', video.youtube_id);
              return newParams;
            });
          }
        }}
      >
        <div className={`video-thumb-wrap ${viewStyle}`}>
          <div className="video-thumb">
            <VideoThumbnail videoThumbUrl={video.vid_thumb_url} />

            {!!video.player.progress && (
              <div
                className="video-progress-bar"
                id={`progress-${video.youtube_id}`}
                style={{
                  width: `${video.player.progress}%`,
                }}
              ></div>
            )}
            {!video.player.progress && (
              <div
                className="video-progress-bar"
                id={`progress-${video.youtube_id}`}
                style={{ width: '0%' }}
              ></div>
            )}
          </div>
          {allowInlinePlay && (
            <div className="video-play">
              <img src={iconPlay} alt="play-icon" />
            </div>
          )}
        </div>
      </Link>
      <div className={`video-desc ${viewStyle}`}>
        <div className="video-desc-player" id={`video-info-${video.youtube_id}`}>
          {(!showSelection || !!playlistId) && (
            <>
              <WatchedCheckBox
                id={video.youtube_id}
                title={video.title}
                watched={video.player.watched}
                onDone={() => {
                  refreshVideoList(true);
                }}
              />
              {!onHidden && Boolean(video.player.progress) && (
                <img
                  src={iconClose}
                  className="video-popup-menu-close-button"
                  title="Delete watch progress"
                  onClick={async () => {
                    await deleteVideoProgressById(video.youtube_id);
                    refreshVideoList(true);
                  }}
                />
              )}
            </>
          )}
          <span>
            {formatDate(video.published)} | {video.player.duration_str}
          </span>
        </div>
        <div className="video-desc-details">
          <div>
            <Link to={Routes.Channel(video.channel.channel_id)}>
              <h3>{video.channel.channel_name}</h3>
            </Link>
            <Link
              state={playbackState(playback, video.youtube_id)}
              className="video-more"
              to={
                onHidden
                  ? resumeUrl(video.youtube_id, video.player.position, video.player.resume_playlist)
                  : Routes.Video(video.youtube_id)
              }
            >
              <h2>{video.title}</h2>
            </Link>
          </div>

          {showReorderButton && !showReorderMenu && (
            <img
              src={iconDotMenu}
              alt="dot-menu-icon"
              className="dot-button"
              title="More actions"
              onClick={() => {
                setShowReorderMenu(true);
              }}
            />
          )}
        </div>

        {showReorderButton && showReorderMenu && (
          <MoveVideoMenu
            playlistId={playlistId}
            videoId={video.youtube_id}
            setCloseMenu={status => setShowReorderMenu(!status)}
            setRefresh={refreshVideoList}
          />
        )}
      </div>
    </div>
  );
};

export default VideoListItem;
