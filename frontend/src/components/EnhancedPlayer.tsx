import type { ComponentPropsWithRef } from 'react';
import { useCreateTextTrack } from '@videojs/react';
import { Video, VideoPlayer, VideoSkin } from '@videojs/react/video';
import '@videojs/react/video/skin.css';
import type { VideoChapter } from '../pages/Home';

type Props = ComponentPropsWithRef<'video'> & { chapters?: VideoChapter[]; preview?: string };

function Chapters({ cues }: { cues: VideoChapter[] }) {
  useCreateTextTrack({ kind: 'chapters', cues });
  return null;
}

// Keep the controls independent of source IDs, download policies and storage.
export default function EnhancedPlayer({ chapters, preview, poster, children, ...media }: Props) {
  return (
    <VideoPlayer poster={poster}>
      {!!chapters?.length && <Chapters cues={chapters} />}
      <VideoSkin className="videojs-player-skin">
        <Video {...media}>
          {children}
          {preview && <track kind="metadata" label="thumbnails" src={preview} default />}
        </Video>
      </VideoSkin>
    </VideoPlayer>
  );
}
