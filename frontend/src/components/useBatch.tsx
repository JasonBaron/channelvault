import { useState } from 'react';
import ConfirmAction from './ConfirmAction';
import '../pages/Playlist.css';

type Row = { id: string; title: string };
type Result = { status: number };
type Action = {
  name: string;
  warning?: string;
  disabledReason?: (ids: string[]) => string | undefined;
  preview?: (id: string) => Promise<{ title: string; token: string }>;
  run?: (ids: string[]) => Promise<Result>;
  each?: (id: string, token?: string) => Promise<Result>;
};
type Review = { action: Action; rows: (Row & { token?: string })[] };

export default function useBatch(
  label: string,
  rows: Row[],
  actions: Action[],
  refresh: () => void,
  full = false,
) {
  const [chosen, setChosen] = useState<string[]>([]);
  const [choice, setChoice] = useState('');
  const [busy, setBusy] = useState(false);
  const [review, setReview] = useState<Review>();
  const [message, setMessage] = useState('');
  const available = new Map(rows.map(row => [row.id, row]));
  const picked = new Set(chosen);
  const selected = [...available.values()].filter(row => picked.has(row.id));
  const ids = selected.map(row => row.id);
  const action = actions.find(a => a.name === choice);
  const blocked = action?.disabledReason?.(ids);
  const all = !!ids.length && ids.length === available.size;
  function pick(id: string) {
    if (!available.has(id)) return null;
    return (
      <input
        type="checkbox"
        name="selected-item"
        value={id}
        className="cv-bulk-pick"
        aria-label={'Select ' + available.get(id)?.title}
        disabled={busy}
        checked={picked.has(id)}
        onChange={e => setChosen(e.target.checked ? [...ids, id] : ids.filter(v => v !== id))}
      />
    );
  }
  async function apply(confirmed?: Review) {
    if (busy || !action || blocked || !ids.length) return;
    setMessage('');
    setBusy(true);
    let done = 0;
    let attempted = false;
    try {
      if (action.warning && !confirmed) {
        const reviewed = [];
        for (const row of selected) {
          reviewed.push(action.preview ? { ...row, ...(await action.preview(row.id)) } : row);
        }
        setReview({ action, rows: reviewed });
        return;
      }
      if (
        confirmed &&
        (confirmed.action.name !== choice ||
          confirmed.rows.length !== ids.length ||
          confirmed.rows.some((r, i) => r.id !== ids[i]))
      )
        throw Error();
      attempted = true;
      function check(res: Result) {
        if (res.status < 200 || res.status >= 300) throw Error();
      }
      if (action.run) {
        check(await action.run(ids));
        done = ids.length;
      } else if (action.each) {
        for (const id of ids) {
          check(await action.each(id, confirmed?.rows[done].token));
          done++;
        }
      }
      setMessage(action.name + ' · ' + done + ' processed');
      setChoice('');
    } catch {
      setMessage(
        'Stopped after ' + done + ' of ' + ids.length + '. Check the list before retrying.',
      );
    } finally {
      if (attempted) {
        setChosen([]);
        refresh();
      }
      if (confirmed) setReview(undefined);
      setBusy(false);
    }
  }
  const bar = (available.size > 0 || message || review) && (
    <div className="cv-batch" role="group" aria-label={label + ' actions'}>
      {!!available.size && (
        <>
          <label>
            <input
              type="checkbox"
              name="select-all-items"
              ref={input => {
                if (input) input.indeterminate = !!ids.length && !all;
              }}
              checked={all}
              disabled={busy}
              onChange={() => setChosen(all ? [] : [...available.keys()])}
            />
            {full ? 'Select all' : 'Select page'} ({available.size})
          </label>
          {ids.length > 0 && (
            <>
              <strong>{ids.length} selected</strong>
              <select
                name="bulk-action"
                aria-label={'Bulk ' + label}
                value={action ? choice : ''}
                disabled={busy}
                onChange={e => setChoice(e.target.value)}
              >
                <option value="">Choose an action</option>
                {actions.map(a => (
                  <option key={a.name}>{a.name}</option>
                ))}
              </select>
              <button type="button" disabled={busy || !action || !!blocked} onClick={() => apply()}>
                {busy ? 'Working…' : action?.warning ? 'Review' : 'Apply'}
              </button>
              <button type="button" disabled={busy} onClick={() => setChosen([])}>
                Clear
              </button>
              {blocked && <span role="status">{blocked}</span>}
            </>
          )}
        </>
      )}
      {message && <span role="status">{message}</span>}
      {review && (
        <ConfirmAction
          title={review.action.name + ' (' + review.rows.length + ')?'}
          label={review.action.name}
          busy={busy}
          onCancel={() => setReview(undefined)}
          onConfirm={() => apply(review)}
        >
          <p>{review.action.warning}</p>
          <ul>
            {review.rows.map(row => (
              <li key={row.id}>{row.title}</li>
            ))}
          </ul>
        </ConfirmAction>
      )}
    </div>
  );
  return { pick, bar, busy };
}
