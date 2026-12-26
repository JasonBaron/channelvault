import { useState } from 'react';
import { Link } from 'react-router-dom';
import type { NotificationType } from '../api/loader/loadNotifications';
import stopTaskByName from '../api/actions/stopTaskByName';
import Routes from '../configuration/routes/RouteList';
import useIsAdmin from '../functions/useIsAdmin';
import VaultIcon from './VaultIcon';
import './LiveDownload.css';

import { phases, size, duration, streamPercent } from '../functions/transfer';

export default function LiveDownload({
  notice,
  inJob = false,
}: {
  notice: NotificationType;
  inJob?: boolean;
}) {
  const admin = useIsAdmin();
  const [stop, setStop] = useState<'idle' | 'sending' | 'sent' | 'error'>('idle');
  const t = notice.transfer;
  const stopping = notice.command === 'STOP' || stop === 'sent';
  const running = t?.phase === 'transfer';
  const [stage, next] = (t && phases[t.phase]) || [];
  const percent = streamPercent(t);
  const failed = notice.level === 'error';
  async function requestStop() {
    setStop('sending');
    try {
      const response = await stopTaskByName(notice.id);
      setStop(response.status === 204 ? 'sent' : 'error');
    } catch {
      setStop('error');
    }
  }

  return (
    <section className="cv-live" aria-label="Download activity">
      <div className="cv-live-head">
        <span role="status" className={failed ? 'cv-live-error' : ''}>
          <VaultIcon name="downloads" />
          {stage || (failed ? 'Download needs attention' : 'Download activity')}
        </span>
        {t?.channel && <span>{t.channel}</span>}
        <div className="cv-live-actions">
          {admin && !inJob && (
            <Link to={Routes.Jobs + '?job=' + encodeURIComponent(notice.id)}>
              View job log <VaultIcon name="next" />
            </Link>
          )}
          {admin && t && !t.single && notice.api_stop && !stopping && (
            <button type="button" disabled={stop === 'sending'} onClick={requestStop}>
              {stop === 'sending' ? 'Requesting stop…' : 'Stop after this video'}
            </button>
          )}
        </div>
      </div>
      {t ? (
        <>
          <strong className="cv-live-title">{t.title}</strong>
          {running && (
            <>
              <div className="cv-live-metrics">
                {percent !== undefined && <b>{percent.toFixed(1)}%</b>}
                {t.downloaded !== undefined && (
                  <span>
                    {size(t.downloaded)}
                    {t.total
                      ? ' of ' + (t.estimated ? 'about ' : '') + size(t.total)
                      : ' downloaded'}
                  </span>
                )}
                {!!t.speed && <span>{size(t.speed)}/s</span>}
                {t.eta !== undefined && <span>{duration(t.eta)} left in stream</span>}
              </div>
              <progress aria-label="Current stream" max={100} value={percent} />
            </>
          )}
          <div className="cv-live-next">
            <span>
              {stopping
                ? 'Stop requested. The current video can finish.'
                : next && <>Next · {next}</>}
            </span>
            {t.steps && (
              <details>
                <summary>Steps</summary>
                <ol>
                  {Object.entries(phases)
                    .filter(([key]) => t.steps?.[key] !== undefined)
                    .sort(([a], [b]) => t.steps![a] - t.steps![b])
                    .map(([key, [label]]) => (
                      <li key={key} aria-current={key === t.phase ? 'step' : undefined}>
                        +{t.steps?.[key]}s · {label}
                        {key === t.phase ? ' (now)' : ''}
                      </li>
                    ))}
                </ol>
                <small>
                  Times from the start of this video. Audio and video can transfer separately. Each
                  stream has its own progress.
                </small>
              </details>
            )}
          </div>
        </>
      ) : (
        <div>
          {failed && !notice.messages[0]?.startsWith('Video not saved · ')
            ? 'Check the job log for the failed step.'
            : notice.messages.join(' · ')}
        </div>
      )}
      {stop === 'error' && (
        <div role="alert">Couldn’t confirm the stop request. Check the job log.</div>
      )}
    </section>
  );
}
