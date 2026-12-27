import { playbackState, type Playback } from '../functions/playlistPlayback';
import WatchedCheckBox from './WatchedCheckBox';
import { Link } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import { VideoType } from '../pages/Home';
import { ViewStylesType } from '../configuration/constants/ViewStyle';
import humanFileSize from '../functions/humanFileSize';
import { FileSizeUnits } from '../api/actions/updateUserConfig';
import { useUserConfigStore } from '../stores/UserConfigStore';
import { useVideoSelectionStore } from '../stores/VideoSelectionStore';
import bitsToBytes from '../functions/bitsToBytes';

const StreamsTypeEmun = {
  Video: 'video',
  Audio: 'audio',
};

type VideoListItemProps = {
  playback?: Playback;
  selectable?: boolean;
  videoList: VideoType[] | undefined;
  viewStyle: ViewStylesType;
  refreshVideoList: (refresh: boolean) => void;
};

const VideoListItemTable = ({
  playback,
  selectable,
  videoList,
  viewStyle,
  refreshVideoList,
}: VideoListItemProps) => {
  const { userConfig } = useUserConfigStore();
  const { showSelection, selectedVideoIds, removeVideoId, appendVideoId } =
    useVideoSelectionStore();

  const useSiUnits = userConfig.file_size_unit === FileSizeUnits.Metric;

  let pageIds: string[] = [];
  if (videoList) {
    pageIds = videoList.map(video => video.youtube_id);
  }

  const allSelected = pageIds.every(id => selectedVideoIds.includes(id));

  const handleToggleAllCheck = () => {
    if (allSelected) {
      pageIds.forEach(id => removeVideoId(id));
    } else {
      pageIds.forEach(id => appendVideoId(id));
    }
  };

  return (
    <div className={`video-item ${viewStyle}`}>
      <table>
        <thead>
          <tr>
            {(selectable || showSelection) && (
              <th>
                <input
                  type="checkbox"
                  name="select-page-videos"
                  aria-label={
                    allSelected ? 'Clear selections on this page' : 'Select all videos on this page'
                  }
                  checked={allSelected}
                  onChange={handleToggleAllCheck}
                />
              </th>
            )}
            <th>Title</th>
            <th>Channel</th>
            <th>Type</th>
            <th>Resolution</th>
            <th>Media size</th>
            <th>Video codec</th>
            <th>Video bitrate</th>
            <th>Audio codec</th>
            <th>Audio bitrate</th>
          </tr>
        </thead>

        <tbody>
          {videoList?.map(
            ({ youtube_id, title, player, channel, vid_type, media_size, streams }) => {
              const videoStream = streams?.find(s => s.type === StreamsTypeEmun.Video);
              const audioStream = streams?.find(s => s.type === StreamsTypeEmun.Audio);

              return (
                <tr key={youtube_id}>
                  {(selectable || showSelection) && (
                    <td>
                      <input
                        type="checkbox"
                        name="selected-video"
                        value={youtube_id}
                        aria-label={`Select ${title}`}
                        checked={selectedVideoIds.includes(youtube_id)}
                        onChange={e =>
                          e.target.checked ? appendVideoId(youtube_id) : removeVideoId(youtube_id)
                        }
                      />
                    </td>
                  )}
                  <td className="no-nowrap title">
                    <div className="cv-video-title">
                      <WatchedCheckBox
                        id={youtube_id}
                        title={title}
                        watched={player.watched}
                        onDone={() => refreshVideoList(true)}
                      />
                      <Link
                        state={playbackState(playback, youtube_id)}
                        to={Routes.Video(youtube_id)}
                      >
                        {title}
                      </Link>
                    </div>
                  </td>
                  <td className="no-nowrap">
                    <Link to={Routes.Channel(channel.channel_id)}>{channel.channel_name}</Link>
                  </td>
                  <td>{vid_type}</td>
                  <td>{`${videoStream?.width || '-'}x${videoStream?.height || '-'}`}</td>
                  <td>{humanFileSize(media_size, useSiUnits)}</td>
                  <td>{videoStream?.codec || '-'}</td>
                  <td>{humanFileSize(bitsToBytes(videoStream?.bitrate || 0), useSiUnits)}</td>
                  <td>{audioStream?.codec || '-'}</td>
                  <td>{humanFileSize(bitsToBytes(audioStream?.bitrate || 0), useSiUnits)}</td>
                </tr>
              );
            },
          )}
        </tbody>
      </table>
    </div>
  );
};

export default VideoListItemTable;
