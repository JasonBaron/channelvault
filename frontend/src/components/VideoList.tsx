import type { Playback } from '../functions/playlistPlayback';
import { ViewStylesEnum, ViewStylesType } from '../configuration/constants/ViewStyle';
import { VideoType } from '../pages/Home';
import VideoListItem from './VideoListItem';
import VideoListItemTable from './VideoListItemTable';
import LoadingIndicator from './LoadingIndicator';

type VideoListProps = {
  videoList: VideoType[] | undefined;
  viewStyle: ViewStylesType;
  playlistId?: string;
  playback?: Playback;
  showReorderButton?: boolean;
  allowInlinePlay?: boolean;
  onHidden?: (id: string) => void;
  refreshVideoList: (refresh: boolean) => void;
};

const VideoList = ({
  videoList,
  viewStyle,
  playlistId,
  playback,
  showReorderButton = false,
  allowInlinePlay = true,
  onHidden,
  refreshVideoList,
}: VideoListProps) => {
  if (!videoList) {
    return <LoadingIndicator />;
  }
  if (videoList.length === 0) {
    return <h2>No videos found...</h2>;
  }

  if (viewStyle === ViewStylesEnum.Table) {
    return (
      <VideoListItemTable
        selectable={!!playlistId}
        playback={playback}
        refreshVideoList={refreshVideoList}
        videoList={videoList}
        viewStyle={viewStyle}
      />
    );
  }

  return (
    <>
      {videoList.map(video => {
        return (
          <VideoListItem
            key={video.youtube_id}
            video={video}
            viewStyle={viewStyle}
            playlistId={playlistId}
            playback={playback}
            showReorderButton={showReorderButton}
            onHidden={onHidden}
            allowInlinePlay={allowInlinePlay}
            refreshVideoList={refreshVideoList}
          />
        );
      })}
    </>
  );
};

export default VideoList;
