import APIClient from '../functions/APIClient';
import { type ReactNode, useState } from 'react';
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
  active: boolean;
  pinnedPosition?: number;
  queueControls?: ReactNode;
  paused: boolean;
  canDownload: boolean;
  verification: boolean;
  onStarted: (job: string, queued: boolean) => void;
  setRefresh: () => void;
};

const DownloadListItem = ({
  download,
  active,
  pinnedPosition,
  queueControls,
  setRefresh,
  paused,
  canDownload,
  verification,
  onStarted,
}: DownloadListItemProps) => {
  const { userConfig } = useUserConfigStore();
  const viewStyle = userConfig.view_style_downloads;
  const showIgnored = download.status === 'ignore';

  const position = !active && !showIgnored ? download.now_position : undefined;
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState('');
  async function downloadNow() {
    if (busy || verification) return;
    setBusy(true);
    setActionError('');
    try {
      const response = await APIClient<{ task_id: string; status?: string }>(
        `/api/download/${download.youtube_id}/`,
        { method: 'POST', body: { status: 'now' } },
      );
      if (response.status === 202 && response.data?.task_id) {
        onStarted(response.data.task_id, response.data.status === 'queued');
        setRefresh();
      } else {
        setActionError(
          response.error?.error || 'Couldn’t start this download. Refresh the queue and try again.',
        );
      }
    } catch {
      setActionError('Couldn’t confirm the request. Check Jobs before retrying.');
    } finally {
      setBusy(false);
    }
  }
  const issue = download.message ? queueIssue(download.message) : undefined;

  async function prioritize() {
    setBusy(true);
    setActionError('');
    try {
      const response = await updateDownloadQueueStatusById(download.youtube_id, 'priority');
      if (response.status !== 200 || response.error) throw new Error();
      setRefresh();
    } catch {
      setActionError('Couldn’t prioritize this item. Try again.');
    } finally {
      setBusy(false);
    }
  }

  const ignoreAction = (
    <div className="button-box">
      <Button
        label="Ignore"
        onClick={async () => {
          await updateDownloadQueueStatusById(download.youtube_id, 'ignore');

          setRefresh();
        }}
      />
    </div>
  );
  const deleteAction = download.message && !active && (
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
  );

  if (pinnedPosition) {
    return (
      <details id={'dl-' + download.youtube_id}>
        <summary>
          <b>{pinnedPosition}</b>
          <VideoThumbnail videoThumbUrl={download.vid_thumb_url} />
          <span>
            <strong>{download.title}</strong>
            <small>
              {download.channel_name} · {download.duration}
            </small>
            {download.blocked_reason && <small>{download.blocked_reason}</small>}
          </span>
        </summary>
        {queueControls}
        <div className="cv-next-actions">
          <a
            href={'https://www.youtube.com/watch?v=' + download.youtube_id}
            target="_blank"
            rel="noopener noreferrer"
          >
            View on YouTube
          </a>
          {download.channel_indexed && (
            <Link to={Routes.Channel(download.channel_id)}>View channel</Link>
          )}
          {ignoreAction}
          {deleteAction}
          {issue && (
            <details>
              <summary>Previous attempt · {issue[0]}</summary>
              <code>{download.message}</code>
            </details>
          )}
        </div>
      </details>
    );
  }

  return (
    <div className={`video-item ${viewStyle}`} id={`dl-${download.youtube_id}`}>
      <div className={`video-thumb-wrap ${viewStyle}`}>
        <div className="video-thumb">
          <VideoThumbnail videoThumbUrl={download.vid_thumb_url} />

          <div className="video-tags">
            {showIgnored && <span>ignored</span>}

            {!showIgnored && (
              <span>
                {active
                  ? 'in progress'
                  : position
                    ? position === 1
                      ? 'up next'
                      : 'queued #' + position
                    : download.blocked_reason
                      ? 'paused'
                      : issue
                        ? 'needs attention'
                        : 'ready'}
              </span>
            )}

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

        {download.blocked_reason && !active && (
          <p className="cv-queue-issue">{download.blocked_reason}</p>
        )}
        {issue && (active || position !== undefined) && (
          <details>
            <summary>Previous attempt · {issue[0]}</summary>
            <code>{download.message}</code>
          </details>
        )}
        {issue && !active && !position && (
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
        {actionError && <p role="alert">{actionError}</p>}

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
                  disabled={!!download.blocked_reason}
                  label="Add to queue"
                  onClick={async () => {
                    await updateDownloadQueueStatusById(download.youtube_id, 'pending');
                    setRefresh();
                  }}
                />
              </div>
            </>
          )}
          {!showIgnored && !active && (
            <>
              {ignoreAction}
              <div className="button-box">
                <Button
                  disabled={busy || !!position || !!download.blocked_reason}
                  label={paused ? 'Prioritize for next window' : 'Prioritize'}
                  onClick={prioritize}
                />
              </div>
              {canDownload && download.status === 'pending' && (
                <div className="button-box">
                  <Button
                    disabled={busy || !!position || verification || !!download.blocked_reason}
                    label={
                      position
                        ? position === 1
                          ? 'Up next'
                          : 'Queued #' + position
                        : 'Download now'
                    }
                    onClick={downloadNow}
                  />
                </div>
              )}
            </>
          )}

          {deleteAction}
        </div>
      </div>
    </div>
  );
};

export default DownloadListItem;
