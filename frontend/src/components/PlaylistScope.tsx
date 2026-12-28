import './PlaylistFilters.css';

type Scope = boolean | null;

export default function PlaylistScope({
  value,
  change,
}: {
  value: Scope;
  change: (value: Scope) => void;
}) {
  return (
    <select
      name="subscription-status"
      className="cv-playlist-status"
      aria-label="Subscription status"
      value={value === null ? 'all' : String(value)}
      onKeyDown={event => event.stopPropagation()}
      onChange={({ target }) => change(target.value === 'all' ? null : target.value === 'true')}
    >
      <option value="true">Subscribed</option>
      <option value="all">All available</option>
      <option value="false">Unsubscribed</option>
    </select>
  );
}
