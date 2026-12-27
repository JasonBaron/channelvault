import { Link } from 'react-router-dom';
import Routes from '../configuration/routes/RouteList';
import updateChannelSubscription from '../api/actions/updateChannelSubscription';
import FormattedNumber from './FormattedNumber';
import Button from './Button';
import ChannelIcon from './ChannelIcon';
import creatorLinks from '../functions/creatorLinks';
import './ChannelOverview.css';
import useIsAdmin from '../functions/useIsAdmin';

type ChannelOverviewProps = {
  channelPage?: { description?: string | null };
  channelId: string;
  channelname: string;
  channelSubs: number | null;
  channelSubscribed: boolean;
  channelThumbUrl: string;
  setRefresh: (status: boolean) => void;
};

const ChannelOverview = ({
  channelPage,
  channelId,
  channelSubs,
  channelSubscribed,
  channelname,
  channelThumbUrl,
  setRefresh,
}: ChannelOverviewProps) => {
  const isAdmin = useIsAdmin();
  const links = creatorLinks(channelPage?.description);
  const youtube = 'https://www.youtube.com/channel/' + encodeURIComponent(channelId);
  const icon = <ChannelIcon channelId={channelId} channelThumbUrl={channelThumbUrl} />;

  return (
    <>
      <div className="info-box-item">
        <div className="round-img">
          {channelPage ? (
            <a
              href={youtube}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={'Open ' + channelname + ' on YouTube in a new tab'}
            >
              {icon}
            </a>
          ) : (
            <Link to={Routes.Channel(channelId)}>{icon}</Link>
          )}
        </div>
        <div>
          <h3>
            {channelPage ? (
              <a
                href={youtube}
                target="_blank"
                rel="noopener noreferrer"
                title="Open on YouTube in a new tab"
              >
                {channelname}
              </a>
            ) : (
              <Link to={Routes.ChannelVideo(channelId)}>{channelname}</Link>
            )}
          </h3>

          {channelSubs ? (
            <FormattedNumber text="Subscribers:" number={channelSubs} />
          ) : (
            <p>Subscribers unknown</p>
          )}

          {isAdmin && (
            <>
              {channelSubscribed ? (
                <Button
                  label="Unsubscribe"
                  className="unsubscribe"
                  type="button"
                  title={`Unsubscribe from ${channelname}`}
                  onClick={async () => {
                    await updateChannelSubscription(channelId, false);
                    setRefresh(true);
                  }}
                />
              ) : (
                <Button
                  label="Subscribe"
                  type="button"
                  title={`Subscribe to ${channelname}`}
                  onClick={async () => {
                    await updateChannelSubscription(channelId, true);
                    setRefresh(true);
                  }}
                />
              )}
            </>
          )}
        </div>
        {links.length > 0 && (
          <div className="cv-creator-links">
            <small>From the channel description</small>
            {links.map(link => (
              <a
                key={link.href}
                href={link.href}
                target="_blank"
                rel="noopener noreferrer"
                title={link.href}
              >
                <strong>{link.label} ↗</strong> <span>{link.host}</span>
              </a>
            ))}
          </div>
        )}
      </div>
    </>
  );
};

export default ChannelOverview;
