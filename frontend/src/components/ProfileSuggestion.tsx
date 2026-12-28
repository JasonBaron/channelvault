import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import APIClient from '../functions/APIClient';

type Suggestion = {
  channel: string;
  name: string;
  matches: { group: string; reason: string }[];
  profile: string | null;
  profile_name: string | null;
};
type Props = { id: string; current?: string; choose?: (key: string) => void };

export default function ProfileSuggestion({ id, current, choose }: Props) {
  const [result, setResult] = useState<Suggestion | null>();
  useEffect(() => {
    let alive = true;
    APIClient<Suggestion>('/api/channel/policies/?suggestion=' + encodeURIComponent(id))
      .then(({ data, status }) => {
        if (alive) setResult(status === 200 && data?.channel === id ? data : null);
      })
      .catch(() => {
        if (alive) setResult(null);
      });
    return () => {
      alive = false;
    };
  }, [id]);
  if (result && result.channel !== id) return null;
  if (!result) return result === null ? <p>Profile suggestion unavailable.</p> : null;
  const { profile, matches } = result;
  return (
    <div className="cvp-guard">
      {!choose && <strong>{result.name}</strong>}
      <p>
        {profile
          ? 'Suggested profile · ' + result.profile_name
          : matches.length > 1
            ? 'Mixed categories. Choose a profile manually.'
            : matches.length
              ? 'No profile assigned to this category.'
              : 'No matching tags or categories.'}
        {matches.map(m => (
          <span key={m.group} style={{ display: 'block' }}>
            {m.group} · {m.reason}
          </span>
        ))}
      </p>
      {choose ? (
        profile &&
        profile !== current && (
          <>
            <button type="button" onClick={() => choose(profile)}>
              Try {result.profile_name} in draft
            </button>
            <p>Preserves channel overrides. Review filters, quality and retention before saving.</p>
          </>
        )
      ) : (
        <Link to={Routes.ChannelAbout(id) + '#channel-settings'}>Review channel settings</Link>
      )}
    </div>
  );
}

type History = { events: { stage: string; item?: string }[] };

export function AddedChannels({ job }: { job: string }) {
  const [ids, setIds] = useState<string[]>([]);
  const [selected, setSelected] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  async function review() {
    setBusy(true);
    setNotice('');
    try {
      const { data, status } = await APIClient<History>(
        '/api/task/history/?' + new URLSearchParams({ job }),
      );
      if (status !== 200 || !data?.events) throw Error();
      const channels = [
        ...new Set(
          data.events
            .filter(event => event.stage === 'subscribed')
            .map(event => event.item ?? '')
            .filter(id => /^UC[\w-]{22}$/.test(id)),
        ),
      ];
      setIds(channels);
      setSelected(channels[0] ?? '');
      if (!channels.length)
        setNotice('No subscribed channels in this log yet. Check the job and try again.');
    } catch {
      setNotice(
        'Could not read the subscription log. Review suggestions on each channel’s About page.',
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="cvp">
      <button type="button" disabled={busy} onClick={review}>
        Review profile suggestions
      </button>
      {notice && <p role="status">{notice}</p>}
      {ids.length > 1 && (
        <label>
          Channels in this job
          <select value={selected} onChange={e => setSelected(e.target.value)}>
            {ids.map((id, index) => (
              <option key={id} value={id}>
                {index + 1} · {id}
              </option>
            ))}
          </select>
        </label>
      )}
      {selected && <ProfileSuggestion key={selected} id={selected} />}
    </div>
  );
}
