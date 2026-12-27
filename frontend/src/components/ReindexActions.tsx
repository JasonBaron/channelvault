import { useContext, useState } from 'react';
import { Link } from 'react-router-dom';
import queueReindex, { type ReindexType } from '../api/actions/queueReindex';
import Routes from '../configuration/routes/RouteList';
import { ActivityContext } from './activityContext';
import useIsAdmin from '../functions/useIsAdmin';

export default function ReindexActions({
  id,
  type,
  title,
  custom = false,
}: {
  id: string;
  type: ReindexType;
  title: string;
  custom?: boolean;
}) {
  const { refresh } = useContext(ActivityContext);
  const [job, setJob] = useState('');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState(false);
  const admin = useIsAdmin();
  if (!admin) return null;
  async function start(videos: boolean) {
    setPending(true);
    setError(false);
    try {
      const { data } = await queueReindex([id], type, videos);
      if (!data?.task_id) throw Error();
      setJob(data.task_id);
      refresh();
    } catch {
      setError(true);
    } finally {
      setPending(false);
    }
  }
  if (job)
    return (
      <p role="status">
        Reindex requested ·{' '}
        <Link to={Routes.Jobs + '?job=' + encodeURIComponent(job)}>View job log</Link>
      </p>
    );
  return (
    <div className="button-box" id="reindex-button">
      {!custom && (
        <button
          type="button"
          disabled={pending}
          title={'Reindex ' + title}
          onClick={() => start(false)}
        >
          {type === 'channel' ? 'Reindex channel' : 'Reindex'}
        </button>
      )}
      {type !== 'video' && (
        <button
          type="button"
          disabled={pending}
          title={'Reindex videos of ' + title}
          onClick={() => start(true)}
        >
          {type === 'channel' ? 'Reindex saved videos' : 'Reindex videos'}
        </button>
      )}
      {error && (
        <p role="alert">
          Could not confirm the request. Check <Link to={Routes.Jobs}>Jobs</Link> before retrying.
        </p>
      )}
    </div>
  );
}
