import './Queue.css';

type Scope = boolean | null;

export default function PlaylistScope({
  value,
  change,
}: {
  value: Scope;
  change: (value: Scope) => void;
}) {
  return (
    <div className="cv-queue-tabs" role="group" aria-label="Subscription status">
      {[true, null, false].map(scope => (
        <button
          type="button"
          key={String(scope)}
          aria-pressed={scope === value}
          onClick={() => change(scope)}
        >
          {scope === null ? 'All available' : scope ? 'Subscribed' : 'Unsubscribed'}
        </button>
      ))}
    </div>
  );
}
