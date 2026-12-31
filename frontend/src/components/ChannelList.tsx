import useBatch from './useBatch';
import useIsAdmin from '../functions/useIsAdmin';
import queueReindex from '../api/actions/queueReindex';
import { Link } from 'react-router-dom';
import { ChannelType } from '../pages/Channels';
import Routes from '../configuration/routes/RouteList';
import updateChannelSubscription from '../api/actions/updateChannelSubscription';
import formatDate from '../functions/formatDates';
import humanFileSize from '../functions/humanFileSize';
import { FileSizeUnits } from '../api/actions/updateUserConfig';
import SubscriberCount from './SubscriberCount';
import Button from './Button';
import ChannelIcon from './ChannelIcon';
import ChannelBanner from './ChannelBanner';
import LoadingIndicator from './LoadingIndicator';
import { useUserConfigStore } from '../stores/UserConfigStore';

type ChannelListProps = {
  channelList: ChannelType[] | undefined;
  refreshChannelList: (refresh: boolean) => void;
};

function ChannelInventory({ inventory }: Pick<ChannelType, 'inventory'>) {
  const metric = useUserConfigStore(
    state => state.userConfig.file_size_unit === FileSizeUnits.Metric,
  );
  if (!inventory) return null;
  const { saved, media_size, last_download_ms, queued, ignored } = inventory;
  const details = [
    saved === undefined ? 'Library totals unavailable' : saved.toLocaleString() + ' saved',
    media_size !== undefined && saved ? humanFileSize(media_size, metric) : null,
    queued !== undefined ? queued.toLocaleString() + ' queued' : null,
    ignored !== undefined ? ignored.toLocaleString() + ' ignored' : null,
    last_download_ms !== undefined ? 'Last download ' + formatDate(last_download_ms) : null,
  ];
  return <p className="cv-channel-inventory">{details.filter(Boolean).join(' · ')}</p>;
}

const ChannelList = ({ channelList, refreshChannelList }: ChannelListProps) => {
  const { userConfig } = useUserConfigStore();
  const viewStyle = userConfig.view_style_channel;

  const admin = useIsAdmin();
  const batch = useBatch(
    'channels',
    admin ? (channelList ?? []).map(c => ({ id: c.channel_id, title: c.channel_name })) : [],
    [
      { name: 'Subscribe', each: id => updateChannelSubscription(id, true) },
      {
        name: 'Unsubscribe',
        warning: 'Stop automatic channel subscriptions for these channels. Saved videos stay.',
        each: id => updateChannelSubscription(id, false),
      },
      { name: 'Reindex', run: ids => queueReindex(ids, 'channel') },
    ],
    () => refreshChannelList(true),
  );
  if (!channelList) {
    return <LoadingIndicator />;
  }
  if (channelList.length === 0) {
    return <h2>No channels found...</h2>;
  }

  return (
    <>
      {batch.bar}
      {channelList.map(channel => {
        return (
          <div key={channel.channel_id} className={`channel-item cv-pick-container ${viewStyle}`}>
            {batch.pick(channel.channel_id)}
            <div className={`channel-banner ${viewStyle}`}>
              <Link to={Routes.Channel(channel.channel_id)}>
                <ChannelBanner
                  channelId={channel.channel_id}
                  channelBannerUrl={channel.channel_banner_url}
                />
              </Link>
            </div>
            <div className={`info-box info-box-2 ${viewStyle}`}>
              <div className="info-box-item">
                <div className="round-img">
                  <Link to={Routes.Channel(channel.channel_id)}>
                    <ChannelIcon
                      channelId={channel.channel_id}
                      channelThumbUrl={channel.channel_thumb_url}
                    />
                  </Link>
                </div>
                <div>
                  <h3>
                    <Link to={Routes.Channel(channel.channel_id)}>{channel.channel_name}</Link>
                  </h3>
                  <SubscriberCount
                    count={channel.channel_subs}
                    observation={channel.channel_observation}
                  />
                  <ChannelInventory inventory={channel.inventory} />
                  {channel.channel_scan_suspended && (
                    <p>
                      YouTube removed this channel. Scans suspended. Saved videos are still
                      available.
                    </p>
                  )}
                  {channel.channel_subscribed &&
                    channel.inventory?.queued === 0 &&
                    channel.inventory.saved === 0 && (
                      <Link to={Routes.ChannelAbout(channel.channel_id)}>
                        Review download options
                      </Link>
                    )}
                </div>
              </div>
              <div className="info-box-item">
                <div>
                  <p>Last refreshed: {formatDate(channel.channel_last_refresh)}</p>
                  {admin && channel.channel_scan_suspended && (
                    <Button
                      label="Resume scans"
                      type="button"
                      title={`Resume scans for ${channel.channel_name}`}
                      onClick={async () => {
                        await updateChannelSubscription(channel.channel_id, true);
                        refreshChannelList(true);
                      }}
                    />
                  )}
                  {channel.channel_subscribed && (
                    <Button
                      label="Unsubscribe"
                      className="unsubscribe"
                      type="button"
                      title={`Unsubscribe from ${channel.channel_name}`}
                      onClick={async () => {
                        await updateChannelSubscription(channel.channel_id, false);
                        refreshChannelList(true);
                      }}
                    />
                  )}

                  {!channel.channel_subscribed && (
                    <Button
                      label="Subscribe"
                      type="button"
                      title={`Subscribe to ${channel.channel_name}`}
                      onClick={async () => {
                        await updateChannelSubscription(channel.channel_id, true);
                        refreshChannelList(true);
                      }}
                    />
                  )}
                </div>
              </div>
            </div>
          </div>
        );
      })}
    </>
  );
};

export default ChannelList;
