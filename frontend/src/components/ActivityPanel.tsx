import { HelpLink } from './HelpLink';
import { useContext, useState } from 'react';
import { Link } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import type { NotificationType } from '../api/loader/loadNotifications';
import stopTaskByName from '../api/actions/stopTaskByName';
import useIsAdmin from '../functions/useIsAdmin';
import VaultIcon from './VaultIcon';
import { ActivityContext } from './activityContext';
import { streamPercent } from '../functions/transfer';
import LiveDownload from './LiveDownload';
import './ActivityPanel.css';

function summary(item: NotificationType) {
  if (item.level === 'error') return 'Needs attention';
  const percent = streamPercent(item.transfer);
  return percent === undefined ? item.title : percent.toFixed(1) + '%';
}

export function ActivityButton() {
  const { notices, stale, open } = useContext(ActivityContext);
  const item =
    notices?.find(n => n.level === 'error') || notices?.find(n => n.transfer) || notices?.[0];
  const label = stale ? 'Unavailable' : item ? summary(item) : notices ? 'Idle' : 'Checking…';
  return (
    <button
      className="cv-activity-button"
      type="button"
      aria-haspopup="dialog"
      aria-label={'Activity · ' + label}
      title={'Activity · ' + label}
      onClick={open}
      data-state={stale || item?.level === 'error' ? 'error' : item ? 'busy' : 'idle'}
    >
      <VaultIcon name="activity" />
      <span>Activity</span>
      <b>{label}</b>
    </button>
  );
}

function Task({ item }: { item: NotificationType }) {
  const admin = useIsAdmin();
  const [stop, setStop] = useState<'idle' | 'pending' | 'failed'>('idle');
  async function requestStop() {
    setStop('pending');
    try {
      if ((await stopTaskByName(item.id)).status === 204) return;
    } catch {
      /* Allow a retry. */
    }
    setStop('failed');
  }
  if (item.group === 'download:run') return <LiveDownload notice={item} />;
  return (
    <section className="cv-live">
      <div className="cv-live-head">
        <strong className={item.level === 'error' ? 'cv-live-error' : ''}>{item.title}</strong>
        {admin && (
          <div className="cv-live-actions">
            <Link to={Routes.Jobs + '?job=' + encodeURIComponent(item.id)}>
              View job log <VaultIcon name="next" />
            </Link>
            {item.api_stop && (
              <button
                type="button"
                disabled={stop === 'pending' || item.command === 'STOP'}
                onClick={requestStop}
              >
                {stop === 'pending' || item.command === 'STOP' ? 'Stop requested' : 'Stop task'}
              </button>
            )}
          </div>
        )}
      </div>
      {item.messages.map((message, index) => (
        <div key={index}>{message}</div>
      ))}
      {item.progress > 0 && <progress aria-label={item.title} max={1} value={item.progress} />}
      {stop === 'failed' && <div role="alert">Could not stop the task. Try again.</div>}
    </section>
  );
}

export function ActivityDialog() {
  const { notices, stale, dialog, close } = useContext(ActivityContext);
  const admin = useIsAdmin();
  return (
    <dialog
      ref={dialog}
      className="cv-activity-dialog"
      aria-label="Activity"
      onClick={e => {
        if ((e.target as Element).closest('a')) close();
      }}
    >
      <div className="cv-heading">
        <h2>Activity</h2>
        <HelpLink topic="jobs">Activity help</HelpLink>
        <div className="cv-actions">
          {admin && <Link to={Routes.Jobs}>All jobs</Link>}
          <button type="button" aria-label="Close activity" onClick={close}>
            <VaultIcon name="close" />
          </button>
        </div>
      </div>
      {stale ? (
        <p role="alert">Updates unavailable. Retrying automatically.</p>
      ) : !notices ? (
        <p>Checking activity…</p>
      ) : !notices.length ? (
        <p>No current tasks.</p>
      ) : null}
      {!stale && notices?.map(item => <Task key={item.id} item={item} />)}
    </dialog>
  );
}

export function JobActivity({ id }: { id: string }) {
  const { notices, stale } = useContext(ActivityContext);
  const item = notices?.find(n => n.id === id && n.group === 'download:run');
  return item ? (
    stale ? (
      <p role="status">Live progress unavailable. Retrying…</p>
    ) : (
      <LiveDownload key={id} inJob notice={item} />
    )
  ) : null;
}
