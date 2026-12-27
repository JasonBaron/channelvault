import { useMemo, useEffect, useEffectEvent, useContext, useRef } from 'react';
import type { NotificationResponseType } from '../api/loader/loadNotifications';
import { ActivityContext } from './activityContext';
import useIsAdmin from '../functions/useIsAdmin';
import { Link } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import { phases, streamPercent, size, duration } from '../functions/transfer';

type NotificationsProps = {
  pageName: 'all' | 'download';
  update?: boolean;
  requestId?: string;
  onActivity?: (videoId?: string, jobId?: string) => void;
  setShouldRefresh?: (isDone: boolean) => void;
};

// Keep page-specific completion callbacks without separate polling loops.
export default function Notifications({
  pageName,
  update,
  requestId,
  onActivity,
  setShouldRefresh,
}: NotificationsProps) {
  const admin = useIsAdmin();
  const { notices, stale, refresh, open } = useContext(ActivityContext);
  const wasActive = useRef(false);
  const pending = useRef(false);
  useEffect(() => {
    if (update || requestId) {
      pending.current = true;
      refresh();
    }
  }, [update, requestId, refresh]);
  const onPoll = useEffectEvent((data: NotificationResponseType) => {
    const active = data.length > 0;
    const current =
      data.find(n => n.transfer) ||
      data.find(n => n.id === requestId) ||
      data.find(n => n.group === 'download:run');
    onActivity?.(current?.transfer?.video_id, current?.id);
    if (pending.current || wasActive.current !== active) setShouldRefresh?.(!active);
    pending.current = false;
    wasActive.current = active;
  });
  const data = useMemo(
    () => notices?.filter(n => n.group.startsWith('download:') === (pageName === 'download')),
    [notices, pageName],
  );
  useEffect(() => {
    if (data) onPoll(data);
  }, [data]);
  if (pageName !== 'download') return null;
  const run =
    data?.find(n => n.transfer) || data?.find(n => n.group === 'download:run') || data?.[0];
  const t = run?.transfer;
  const percent = streamPercent(t);
  const title = stale
    ? 'Activity unavailable. Retrying…'
    : !data
      ? 'Checking downloads…'
      : !run
        ? 'No active downloads'
        : t?.title || run.messages.join(' · ') || run.title;
  const stats = [
    t ? phases[t.phase]?.[0] : run?.title,
    percent !== undefined && percent.toFixed(1) + '%',
    t?.downloaded !== undefined &&
      size(t.downloaded) + (t.total ? ' of ' + (t.estimated ? 'about ' : '') + size(t.total) : ''),
    t?.speed && size(t.speed) + '/s',
    t?.eta !== undefined && duration(t.eta) + ' left in stream',
  ]
    .filter(Boolean)
    .join(' · ');
  return (
    <section className="cv-live cv-queue-activity" aria-label="Download activity">
      <div>
        <strong title={title}>
          {!stale && t?.video_id && t.title ? (
            <a
              href={'https://www.youtube.com/watch?v=' + encodeURIComponent(t.video_id)}
              target="_blank"
              rel="noopener noreferrer"
              title="Watch on YouTube"
            >
              {title}
            </a>
          ) : (
            title
          )}
        </strong>
        <span title={stats}>
          {!stale && run ? stats : 'Activity shows transfers, scans and other background tasks.'}
        </span>
      </div>
      <div className="cv-live-actions">
        {admin && run && !stale && (
          <Link to={Routes.Jobs + '?job=' + encodeURIComponent(run.id)}>View job log</Link>
        )}
        <button type="button" onClick={open}>
          Activity{data && data.length > 1 ? ' (' + data.length + ')' : ''}
        </button>
      </div>
      {!stale && percent !== undefined && (
        <progress aria-label="Current stream" max={100} value={percent} />
      )}
    </section>
  );
}
