import { useState } from 'react';
import { Link } from 'react-router-dom';
import Download from '../pages/Download';
import { queueIssue } from '../functions/queueIssue';
import Routes from '../configuration/routes/RouteList';
import formatDate from '../functions/formatDates';
import Button from './Button';
import deleteDownloadById from '../api/actions/deleteDownloadById';
import updateDownloadQueueStatusById from '../api/actions/updateDownloadQueueStatusById';
import { useUserConfigStore } from '../stores/UserConfigStore';
import VideoThumbnail from './VideoThumbail';

type DownloadListItemProps = {
  download: Download;
  paused: boolean;
  setRefresh: () => void;
};

const DownloadListItem = ({ download, setRefresh, paused }: DownloadListItemProps) => {
  const { userConfig } = useUserConfigStore();
  const viewStyle = userConfig.view_style_downloads;
  const showIgnored = download.status === 'ignore';

  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState(false);
  const issue = download.message ? queueIssue(download.message) : undefined;

  async function prioritize() {
    setBusy(true);
    setActionError(false);
    try {
      const response = await updateDownloadQueueStatusById(download.youtube_id, 'priority');
      if (response.status !== 200 || response.error) throw new Error();
      setRefresh();
    } catch {
      setActionError(true);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className={`video-item ${viewStyle}`} id={`dl-${download.youtube_id}`}>
      <div className={`video-thumb-wrap ${viewStyle}`}>
        <div className="video-thumb">
          <VideoThumbnail videoThumbUrl={download.vid_thumb_url} />

          <div className="video-tags">
            {showIgnored && <span>ignored</span>}

            {!showIgnored && <span>{issue ? 'needs attention' : 'ready'}</span>}

            <span>{download.vid_type}</span>

            {!issue && !showIgnored && download.auto_start && <span>auto</span>}
          </div>
        </div>
      </div>

      <div className={`video-desc ${viewStyle}`}>
        <div>
          {download.channel_indexed && (
            <Link to={Routes.Channel(download.channel_id)}>{download.channel_name}</Link>
          )}

          {!download.channel_indexed && <span>{download.channel_name}</span>}

          <a
            href={`https://www.youtube.com/watch?v=${download.youtube_id}`}
            target="_blank"
            rel="noopener noreferrer"
          >
            <h3>{download.title}</h3>
          </a>
        </div>

        <p>
          {download.published && <span>Published: {formatDate(download.published)} | </span>}
          <span>Duration: {download.duration} | </span>
          <span>{download.youtube_id}</span>
        </p>

        {issue && (
          <div className="cv-queue-issue">
            <p>
              <strong>{issue[0]}</strong> · {issue[1]}
            </p>
            <details>
              <summary>Technical details</summary>
              <code>{download.message}</code>
            </details>
          </div>
        )}
        {actionError && <p role="alert">Couldn’t prioritize this item. Try again.</p>}

        <div>
          {showIgnored && (
            <>
              <div className="button-box">
                <Button
                  label="Forget"
                  onClick={async () => {
                    await deleteDownloadById(download.youtube_id);
                    setRefresh();
                  }}
                />
              </div>

              <div className="button-box">
                <Button
                  label="Add to queue"
                  onClick={async () => {
                    await updateDownloadQueueStatusById(download.youtube_id, 'pending');
                    setRefresh();
                  }}
                />
              </div>
            </>
          )}
          {!showIgnored && (
            <>
              <div className="button-box">
                <Button
                  label="Ignore"
                  onClick={async () => {
                    await updateDownloadQueueStatusById(download.youtube_id, 'ignore');

                    setRefresh();
                  }}
                />
              </div>

              <div className="button-box">
                <Button
                  disabled={busy}
                  label={
                    busy
                      ? 'Requesting…'
                      : paused
                        ? 'Prioritize for next window'
                        : issue
                          ? 'Retry'
                          : 'Download now'
                  }
                  onClick={prioritize}
                />
              </div>
            </>
          )}

          {download.message && (
            <div className="button-box">
              <Button
                label="Delete"
                className="danger-button"
                onClick={async () => {
                  await deleteDownloadById(download.youtube_id);
                  setRefresh();
                }}
              />
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default DownloadListItem;
