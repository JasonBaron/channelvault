const directions = [
  ['top', 'Move to top', 'M5 4h14 M12 20V8 M6 14l6-6 6 6'],
  ['up', 'Move up', 'M12 20V4 M5 11l7-7 7 7'],
  ['down', 'Move down', 'M12 4v16 M5 13l7 7 7-7'],
  ['bottom', 'Move to bottom', 'M5 20h14 M12 4v12 M6 10l6 6 6-6'],
] as const;

type Direction = (typeof directions)[number][0];

type Props = {
  title: string;
  first: boolean;
  last: boolean;
  busy: boolean;
  move: (direction: Direction) => void;
  position?: string;
  reset?: () => void;
};

export default function QueueMoves({ title, first, last, busy, move, position, reset }: Props) {
  return (
    <div className="cv-queue-moves" role="group" aria-label={'Move ' + title}>
      {position && <strong>{position}</strong>}
      {directions.map(([action, label, path]) => (
        <button
          key={action}
          type="button"
          disabled={busy || (action === 'top' || action === 'up' ? first : last)}
          aria-label={label}
          title={label}
          onClick={() => move(action)}
        >
          <svg
            viewBox="0 0 24 24"
            width="17"
            height="17"
            fill="none"
            stroke="currentColor"
            strokeWidth="2"
            strokeLinecap="round"
            strokeLinejoin="round"
            aria-hidden="true"
          >
            <path d={path} />
          </svg>
        </button>
      ))}
      {reset && (
        <button
          type="button"
          title="Restore automatic order"
          aria-label="Restore automatic order"
          onClick={reset}
          disabled={busy}
        >
          Auto
        </button>
      )}
    </div>
  );
}
