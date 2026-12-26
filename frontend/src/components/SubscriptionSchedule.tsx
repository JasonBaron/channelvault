import { useState } from 'react';
import createTaskSchedule from '../api/actions/createTaskSchedule';
import deleteTaskSchedule from '../api/actions/deleteTaskSchedule';
import loadSchedule, { type ScheduleResponseType } from '../api/loader/loadSchedule';
const schedules = {
  update_subscribed: [
    'Check subscriptions for new uploads',
    '0 8 *',
    'Queued videos keep their download schedule.',
  ],
  check_reindex: [
    'Refresh older metadata',
    '0 12 *',
    'Checks existing library entries. This does not discover new uploads.',
  ],
  thumbnail_check: ['Check thumbnails', '0 17 *', 'Check the library for missing thumbnails.'],
  run_backup: [
    'Back up the index',
    '0 18 0',
    'Saves a ZIP of index data. Video files are separate. Set the number to keep to 0 to disable rotation.',
  ],
};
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
type Props = {
  task: keyof typeof schedules;
  current?: ScheduleResponseType[number];
  refresh: () => void;
};
export default function SubscriptionSchedule({ task, current, refresh }: Props) {
  const [label, defaultSchedule, hint] = schedules[task];
  const field = task === 'check_reindex' ? 'days' : task === 'run_backup' ? 'rotate' : undefined;
  const previous = field ? String(current?.config?.[field] ?? '') : '';
  const [value, setValue] = useState(previous);
  const saved = current?.schedule ?? '';
  const [minute, hour, days] = saved.split(' ');
  const standard = /^\d{1,2} \d{1,2} \S+$/.test(saved) && presets.some(([d]) => d === days);
  const [mode, setMode] = useState(!current ? 'manual' : standard ? days : 'custom');
  const [time, setTime] = useState(
    standard
      ? hour.padStart(2, '0') + ':' + minute.padStart(2, '0')
      : defaultSchedule.split(' ')[1].padStart(2, '0') + ':00',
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
  const changed = mode !== 'manual' && field && value !== previous;
  const invalid =
    mode !== 'manual' &&
    (!schedule || (changed && (!/^\d+$/.test(value) || !Number.isSafeInteger(Number(value)))));
  const disabled = !!invalid || (schedule === saved && !changed);
  async function save() {
    if (disabled || busy) return;
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const res = schedule
        ? await createTaskSchedule(task, {
            schedule: schedule === saved ? undefined : schedule,
            config: changed && field ? { [field]: Number(value) } : undefined,
          })
        : await deleteTaskSchedule(task);
      if (res.error || res.status !== (schedule ? 200 : 204)) throw Error();
      const check = await loadSchedule();
      if (check.status !== 200 || !check.data) throw Error();
      const row = check.data.find(t => t.name === task);
      const actual = row?.schedule ?? '';
      if (changed && field && Number(row?.config?.[field]) !== Number(value)) throw Error();
      if (actual !== (schedule === 'auto' ? defaultSchedule : schedule)) throw Error();
      setMessage('Schedule saved.');
      refresh();
    } catch {
      setError('Could not verify the saved schedule. Reload to check before retrying.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <details className="cv-schedule">
      <summary>
        <strong>{label}</strong>
        <span>
          {current
            ? (current.schedule_human || saved) + ' · ' + (current.timezone || 'server time')
            : 'Manual only'}
        </span>
      </summary>
      <p>{hint}</p>
      <fieldset
        disabled={busy}
        onChange={() => {
          setMessage('');
          setError('');
        }}
      >
        <div className="cv-time-range">
          <label>
            Frequency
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
              Minute, hour, weekday (0 is Sunday)
              <input
                placeholder={defaultSchedule}
                value={custom}
                onChange={e => setCustom(e.target.value)}
              />
            </label>
          ) : (
            mode !== 'manual' && (
              <label>
                Server time
                <input type="time" value={time} onChange={e => setTime(e.target.value)} />
              </label>
            )
          )}
          {field && mode !== 'manual' && (
            <label>
              {field === 'days' ? 'Refresh after (days)' : 'Automatic backups to keep'}
              <input
                type="number"
                min="0"
                placeholder="Server default"
                value={value}
                onChange={e => setValue(e.target.value)}
              />
            </label>
          )}
        </div>
        {mode === 'manual' && current && <p>Saving removes this schedule and its task options.</p>}
        {invalid && (
          <p role="alert">Enter a valid time and a whole number for any changed options.</p>
        )}
        <div className="button-box">
          <button type="button" disabled={disabled} onClick={() => void save()}>
            Save schedule
          </button>
        </div>
      </fieldset>
      {error && <p role="alert">{error}</p>}
      {message && <p role="status">{message}</p>}
    </details>
  );
}
