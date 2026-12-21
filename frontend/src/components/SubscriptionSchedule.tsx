import { useState } from 'react';
import createTaskSchedule from '../api/actions/createTaskSchedule';
import deleteTaskSchedule from '../api/actions/deleteTaskSchedule';
import loadSchedule, { type ScheduleResponseType } from '../api/loader/loadSchedule';
const task = 'update_subscribed';
const presets = [
  ['*', 'Daily'],
  ['1,4', 'Monday and Thursday'],
  ['0', 'Sunday'],
  ['1', 'Monday'],
  ['2', 'Tuesday'],
  ['3', 'Wednesday'],
  ['4', 'Thursday'],
  ['5', 'Friday'],
  ['6', 'Saturday'],
];
type Props = { current?: ScheduleResponseType[number]; refresh: () => void };
export default function SubscriptionSchedule({ current, refresh }: Props) {
  const saved = current?.schedule ?? '';
  const [minute, hour, days] = saved.split(' ');
  const standard = /^\d{1,2} \d{1,2} \S+$/.test(saved) && presets.some(([d]) => d === days);
  const [mode, setMode] = useState(!current ? 'manual' : standard ? days : 'custom');
  const [time, setTime] = useState(
    standard ? hour.padStart(2, '0') + ':' + minute.padStart(2, '0') : '09:00',
  );
  const [custom, setCustom] = useState(saved);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [h, m] = time.split(':').map(Number);
  const schedule =
    mode === 'manual'
      ? ''
      : mode === 'custom'
        ? custom.trim().replace(/\s+/g, ' ')
        : time
          ? m + ' ' + h + ' ' + mode
          : '';
  const invalid = mode !== 'manual' && !schedule;
  async function save() {
    if (invalid || schedule === saved || busy) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = schedule
        ? await createTaskSchedule(task, { schedule })
        : await deleteTaskSchedule(task);
      if (res.error || res.status !== (schedule ? 200 : 204)) throw Error();
      const check = await loadSchedule();
      if (check.status !== 200 || !check.data) throw Error();
      const actual = check.data.find(t => t.name === task)?.schedule ?? '';
      if (actual !== (schedule === 'auto' ? '0 8 *' : schedule)) throw Error();
      setMessage('Subscription schedule saved.');
      refresh();
    } catch {
      setError('Could not verify your subscription schedule. Reload to check before retrying.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="settings-group cv-schedule">
      <h2>Check subscriptions for new uploads</h2>
      <p>
        Saved schedule ·{' '}
        {current
          ? (current.schedule_human || saved) + ' · ' + (current.timezone || 'server time')
          : 'Manual only'}
      </p>
      <fieldset
        disabled={busy}
        onChange={() => {
          setMessage('');
          setError('');
        }}
      >
        <div className="cv-time-range">
          <label>
            Check for uploads
            <select value={mode} onChange={e => setMode(e.target.value)}>
              <option value="manual">Manual only</option>
              {presets.map(([value, label]) => (
                <option key={value} value={value}>
                  {label}
                </option>
              ))}
              <option value="custom">Custom schedule</option>
            </select>
          </label>
          {mode === 'custom' ? (
            <label>
              Minute, hour, day of week
              <input value={custom} onChange={e => setCustom(e.target.value)} />
            </label>
          ) : (
            mode !== 'manual' && (
              <label>
                Server time
                <input type="time" value={time} onChange={e => setTime(e.target.value)} />
              </label>
            )
          )}
        </div>
        <p>
          {mode === 'manual'
            ? 'Use Rescan subscriptions on Downloads to check for new uploads. '
            : ''}
          Queued videos keep their download schedule.
        </p>
        <div className="button-box">
          <button
            type="button"
            disabled={invalid || schedule === saved}
            onClick={() => void save()}
          >
            Save subscription schedule
          </button>
        </div>
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
    </div>
  );
}
