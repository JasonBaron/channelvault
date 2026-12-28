import APIClient from '../../functions/APIClient';
import type { ChannelType } from '../../pages/Channels';
import loadChannelById from '../loader/loadChannelById';

export type ChannelOptions = Partial<NonNullable<ChannelType['channel_overwrites']>>;

export const depths = [
  ['subscriptions_channel_size', 'channel_size', 'Videos'],
  ['subscriptions_shorts_channel_size', 'shorts_channel_size', 'Shorts'],
  ['subscriptions_live_channel_size', 'live_channel_size', 'Replays'],
] as const;

export default async function updateChannelOverwrites(channelId: string, changes: ChannelOptions) {
  const response = await APIClient('/api/channel/' + channelId + '/', {
    method: 'POST',
    body: { channel_overwrites: changes },
  });
  if (response.status !== 200 || response.error) throw Error('Channel options failed to save.');
  const read = await loadChannelById(channelId);
  const saved: ChannelOptions = read.data?.channel_overwrites ?? {};
  if (
    read.status !== 200 ||
    read.data?.channel_id !== channelId ||
    (Object.keys(changes) as (keyof ChannelOptions)[]).some(
      key => (saved[key] ?? null) !== changes[key],
    )
  ) {
    throw Error('Could not verify channel options. Reload to check them.');
  }
  return saved;
}
