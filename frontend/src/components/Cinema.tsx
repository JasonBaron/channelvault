import { useState } from 'react';
import { Link } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import type { VideoType } from '../pages/Home';
import VaultIcon from './VaultIcon';
import VideoThumbnail from './VideoThumbail';

type Props = { videos: VideoType[]; resume: boolean };

export default function Cinema({ videos, resume }: Props) {
  const [index, setIndex] = useState(0);
  if (!videos.length) return null;
  const position = index % videos.length;
  const video = videos[position];
  const progress = Math.min(100, Math.max(0, Number(video.player.progress) || 0));
  const left = Math.ceil((video.player.duration - video.player.position) / 60);
  const change = (step: number) => setIndex((position + step + videos.length) % videos.length);

  return (
    <section className="cv-feature" aria-label={resume ? 'Continue watching' : 'Featured videos'}>
      <div className="cv-art">
        <VideoThumbnail videoThumbUrl={video.vid_thumb_url} />
      </div>
      <div aria-live="polite" aria-atomic="true">
        <div className="cv-kicker">
          <VaultIcon name={resume ? 'history' : 'play'} />
          {resume ? 'Continue watching' : 'From your library'}
        </div>
        <h2>
          <Link to={Routes.Video(video.youtube_id)} title={video.title}>
            {video.title}
          </Link>
        </h2>
        <Link to={Routes.Channel(video.channel.channel_id)}>{video.channel.channel_name}</Link> ·{' '}
        {video.player.duration_str}
        {resume && (
          <div className="cv-played">
            <progress value={progress} max={100} aria-label="Watch progress" />
            {left > 0 ? left + ' min left' : Math.round(progress) + '% watched'}
          </div>
        )}
      </div>
      <div className="cv-transport">
        <Link to={Routes.Video(video.youtube_id)}>
          <VaultIcon name="play" />
          {resume ? 'Resume' : 'Play'}
        </Link>
        {videos.length > 1 && (
          <>
            <span>
              {position + 1} / {videos.length}
            </span>
            <button type="button" aria-label="Previous video" onClick={() => change(-1)}>
              <VaultIcon name="prev" />
            </button>
            <button type="button" aria-label="Next video" onClick={() => change(1)}>
              <VaultIcon name="next" />
            </button>
          </>
        )}
      </div>
    </section>
  );
}
