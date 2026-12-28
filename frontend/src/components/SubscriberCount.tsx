import type { ChannelType } from '../pages/Channels';
import formatDate from '../functions/formatDates';
import formatNumbers from '../functions/formatNumbers';

type Props = {
  count?: number | null;
  observation?: ChannelType['channel_observation'];
};

export default function SubscriberCount({ count, observation }: Props) {
  if (count == null || (count === 0 && !observation?.observed_at))
    return <p title="YouTube did not provide a usable subscriber count.">Subscribers unknown</p>;
  const date = observation?.observed_at ? formatDate(observation.observed_at * 1000) : null;
  const source =
    observation?.source === 'header' ? 'Public YouTube channel header' : 'YouTube metadata';
  return (
    <p title={source + '. YouTube may round subscriber counts.'}>
      Subscribers · {count >= 1000 ? '≈' : ''}
      {formatNumbers(count)}
      {date && (
        <small style={{ display: 'block' }}>
          {observation?.retained ? 'Last known' : 'Reported'} · {date}
        </small>
      )}
      {!date && <small style={{ display: 'block' }}>Observation date unknown</small>}
    </p>
  );
}
