import { useState } from 'react';
import APIClient from '../functions/APIClient';
import './DownloadSchedule.css';
import './ChannelOrder.css';

type Choice = { priority?: number; order?: string };
type Order = { enabled: boolean; default: string; channels: Record<string, Choice> };
type Snapshot = {
  revision: number;
  order: Order;
  channels: { id: string; name: string; count: number; errors?: number; subscribed?: boolean }[];
};
const url = '/api/channel/policies/';

function Dates({
  value,
  set,
  label,
  inherit,
}: {
  value: string;
  set: (value: string) => void;
  label: string;
  inherit?: string;
}) {
  return (
    <select aria-label={label} value={value} onChange={e => set(e.target.value)}>
      {inherit && <option value="">Default ({inherit === 'oldest' ? 'oldest' : 'newest'})</option>}
      <option value="newest">Newest first</option>
      <option value="oldest">Oldest first</option>
    </select>
  );
}

export default function ChannelOrder() {
  const [data, setData] = useState<Snapshot>();
  const [order, setOrder] = useState<Order>();
  const [term, search] = useState('');
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');
  const dirty = JSON.stringify(data?.order) !== JSON.stringify(order);
  function edit(next: Order) {
    setOrder(next);
    setMessage('');
    setError('');
  }
  async function load() {
    setBusy(true);
    setError('');
    setMessage('');
    try {
      const result = await APIClient<Snapshot>(url + '?queue=1', { cache: 'no-store' });
      if (result.status !== 200 || !result.data?.order) throw Error();
      setData(result.data);
      setOrder(result.data.order);
    } catch {
      setError('Could not load download order. Try again.');
    } finally {
      setBusy(false);
    }
  }
  async function save() {
    if (!data || !order) return;
    setBusy(true);
    setError('');
    try {
      const result = await APIClient<{ revision: number; queue_order: Order }>(url, {
        method: 'POST',
        body: { action: 'queue_order', revision: data.revision, queue_order: order },
      });
      if (result.status === 409) {
        setError('Channel settings changed elsewhere. Reload before saving.');
        return;
      }
      if (
        result.status !== 200 ||
        !result.data?.queue_order ||
        result.data.revision !== data.revision + 1
      )
        throw Error();
      const saved = result.data.queue_order;
      setData({ ...data, revision: result.data.revision, order: saved });
      setOrder(saved);
      setMessage('Saved. The current video can finish.');
    } catch {
      setError('Could not confirm the change. Reload to check.');
    } finally {
      setBusy(false);
    }
  }
  function change(id: string, choice: Choice) {
    if (!order) return;
    const channels = { ...order.channels };
    if (choice.priority === 2) delete choice.priority;
    if (!choice.order) delete choice.order;
    if (Object.keys(choice).length) channels[id] = choice;
    else delete channels[id];
    edit({ ...order, channels });
  }
  const rows =
    data?.channels.filter(c => c.name.toLowerCase().includes(term.toLowerCase().trim())) || [];
  return (
    <details
      className="cv-schedule cv-order"
      onToggle={e => {
        if (e.currentTarget.open && !dirty && !busy) void load();
      }}
    >
      <summary>
        Download order{order && (order.enabled ? ' · Rotate channels' : ' · Standard queue')}
      </summary>
      {busy && <p role="status">Working…</p>}
      {data && order && (
        <fieldset disabled={busy}>
          <label className="cv-order-toggle">
            <input
              type="checkbox"
              role="switch"
              checked={order.enabled}
              onChange={e => edit({ ...order, enabled: e.target.checked })}
            />
            Rotate channels
          </label>
          <p>
            Videos in subscribed playlists get High priority, including videos already queued. Other
            videos from the same channel keep their usual priority.
          </p>
          {!order.enabled ? (
            <p>
              Individual requests go first, then subscribed playlist videos, then the rest of the
              queue. Within each group, auto-start videos go first, then the oldest queue entries.
            </p>
          ) : (
            <>
              <p>
                High priority goes first. Channels at the same priority take turns, one video each.
                Lower priorities wait until higher ones are empty or outside their hours.
              </p>
              <div className="cv-time-range">
                <label>
                  Default by publish date
                  <Dates
                    label="Default by publish date"
                    value={order.default}
                    set={v => edit({ ...order, default: v })}
                  />
                </label>
                <label>
                  Find a channel
                  <input
                    type="search"
                    placeholder="Channel name"
                    value={term}
                    onChange={e => search(e.target.value)}
                  />
                </label>
              </div>
              <div className="cv-order-list">
                {rows.map(({ id, name, count, errors = 0, subscribed }) => {
                  const choice = order.channels[id] || {};
                  return (
                    <div key={id} className="cv-order-row">
                      <div>
                        <strong>{name}</strong>
                        <small>
                          {count} pending without errors
                          {errors > 0 && ' · ' + errors + ' with errors'}
                          {subscribed === false && ' · Unsubscribed'}
                        </small>
                      </div>
                      <select
                        aria-label={name + ' priority'}
                        value={choice.priority ?? 2}
                        onChange={e => change(id, { ...choice, priority: Number(e.target.value) })}
                      >
                        <option value={1}>1 · High</option>
                        <option value={2}>2 · Normal</option>
                        <option value={3}>3 · Low</option>
                      </select>
                      <Dates
                        value={choice.order ?? ''}
                        set={v => change(id, { ...choice, order: v })}
                        label={name + ' publish order'}
                        inherit={order.default}
                      />
                    </div>
                  );
                })}
                {!rows.length && <p>No matching channels.</p>}
              </div>
              <small>
                Applies to queued and future videos. Prioritized videos go first during allowed
                hours.
              </small>
            </>
          )}
          <div className="button-box">
            <button type="button" disabled={!dirty} onClick={() => void save()}>
              Save order
            </button>
            {dirty && (
              <button type="button" onClick={() => edit(data.order)}>
                Discard changes
              </button>
            )}
          </div>
        </fieldset>
      )}
      {error && (
        <div role="alert">
          {error}{' '}
          <button
            type="button"
            disabled={busy}
            onClick={() => {
              if (!dirty || window.confirm('Discard changes and reload?')) void load();
            }}
          >
            Reload
          </button>
        </div>
      )}
      {message && <p role="status">{message}</p>}
    </details>
  );
}
