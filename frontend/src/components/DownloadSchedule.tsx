import { HelpLink } from './HelpLink';
import { useState } from 'react';
import createTaskSchedule from '../api/actions/createTaskSchedule';
import deleteTaskSchedule from '../api/actions/deleteTaskSchedule';
import loadSchedule, { type ScheduleResponseType } from '../api/loader/loadSchedule';

type Props = { current?: ScheduleResponseType[number]; refresh: () => void };

export default function DownloadSchedule({ current, refresh }: Props) {
  const window = current?.config.window;
  const [daily, setDaily] = useState(Boolean(window));
  const [start, setStart] = useState(window?.start ?? '23:00');
  const [end, setEnd] = useState(window?.end ?? '07:00');
  const [cron, setCron] = useState(current?.schedule ?? '');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const invalid = daily ? !start || !end || start === end : !cron.trim();

  async function update(remove = false) {
    setBusy(true);
    setMessage('');
    const [hour, minute] = start.split(':').map(Number);
    const schedule = daily ? minute + ' ' + hour + ' *' : cron.trim();
    try {
      const result = remove
        ? await deleteTaskSchedule('download_pending')
        : await createTaskSchedule(
            'download_pending',
            daily ? { schedule, config: { window: { start, end } } } : { schedule },
          );
      if (result.error || result.status !== (remove ? 204 : 200)) throw new Error();
      const check = await loadSchedule();
      if (check.status !== 200 || !check.data) throw new Error();
      const actual = check.data.find(task => task.name === 'download_pending');
      if (
        remove
          ? actual !== undefined
          : !actual ||
            (daily
              ? actual.config.window?.start !== start || actual.config.window?.end !== end
              : !!actual.config.window ||
                actual.schedule !==
                  (schedule === 'auto' ? '0 16 *' : schedule.replace(/\s+/g, ' ')))
      )
        throw new Error();
      setMessage(remove ? 'Schedule removed.' : 'Schedule saved.');
      refresh();
    } catch {
      setMessage('Couldn’t verify the schedule. Check your times or cron expression and refresh.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="settings-group cv-schedule">
      <h2>Download schedule</h2>
      <HelpLink topic="scheduling" section="set-up-overnight-downloads">
        Set up overnight downloads
      </HelpLink>
      <p>
        <strong>Saved schedule</strong>{' '}
        {window
          ? `Daily from ${window.start} to ${window.end}${window.end < window.start ? ' the next day' : ''}`
          : current
            ? (current.schedule_human || current.schedule) + ' (start only)'
            : 'Off'}
        {current && ` · ${current.timezone || 'server time'}`}
      </p>
      <fieldset disabled={busy} style={{ border: 0 }} onChange={() => setMessage('')}>
        <label>
          Mode{' '}
          <select
            value={daily ? 'daily' : 'cron'}
            onChange={e => {
              setDaily(e.target.value === 'daily');
            }}
          >
            <option value="daily">Daily window</option>
            <option value="cron">Start only (cron)</option>
          </select>
        </label>
        {daily ? (
          <div className="cv-time-range">
            <label>
              Start <input type="time" value={start} onChange={e => setStart(e.target.value)} />
            </label>
            <label>
              End <input type="time" value={end} onChange={e => setEnd(e.target.value)} />
            </label>
            {invalid ? (
              <p role="alert">Choose two different times.</p>
            ) : (
              <p>
                {end < start ? 'Ends the next day. ' : ''}The queue starts daily at {start}. After{' '}
                {end}, the current file finishes and new downloads wait. This includes manual
                requests and subscription downloads.
              </p>
            )}
            {current && !window && <p>Saving replaces your current download trigger.</p>}
          </div>
        ) : (
          <div>
            <label>
              Minute, hour, weekday{' '}
              <input
                type="text"
                placeholder="0 16 *"
                value={cron}
                onChange={e => setCron(e.target.value)}
              />
            </label>
            <p>
              For example, <code>0 16 *</code> starts the queue daily at 4 PM. This mode has no stop
              time.
            </p>
            {window && <p>Saving will remove the current daily window.</p>}
          </div>
        )}
        <div className="button-box">
          <button type="button" disabled={invalid} onClick={() => update()}>
            {busy ? 'Updating…' : 'Save schedule'}
          </button>
          {current && (
            <button
              type="button"
              className="danger-button"
              onClick={() => {
                if (globalThis.confirm('Remove the download schedule and any time restrictions?'))
                  void update(true);
              }}
            >
              Remove schedule
            </button>
          )}
        </div>
      </fieldset>
      <p role="status">{message}</p>
    </div>
  );
}
