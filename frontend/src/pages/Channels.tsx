import { loadFailed } from '../stores/RequestNotice';
import { useAuthStore } from '../stores/AuthDataStore';
import './LibraryTools.css';
import useLocalPreference from '../functions/useLocalPreference';
import Routes from '../configuration/routes/RouteList';
import { Link, useOutletContext } from 'react-router-dom';
import loadChannelList, { ChannelsListResponse } from '../api/loader/loadChannelList';

import { AddedChannels } from '../components/ProfileSuggestion';
import VaultIcon from '../components/VaultIcon';
import { useEffect, useState } from 'react';
import Pagination from '../components/Pagination';
import { OutletContextType } from './Base';
import ChannelList from '../components/ChannelList';
import ScrollToTopOnNavigate from '../components/ScrollToTop';
import Notifications from '../components/Notifications';
import Button from '../components/Button';
import updateBulkChannelSubscriptions from '../api/actions/updateBulkChannelSubscriptions';
import useIsAdmin from '../functions/useIsAdmin';
import { useUserConfigStore } from '../stores/UserConfigStore';
import updateUserConfig, { UserConfigType } from '../api/actions/updateUserConfig';
import { ApiResponseType } from '../functions/APIClient';
import { ViewStylesEnum, ViewStylesType } from '../configuration/constants/ViewStyle';

type ChannelOverwritesType = {
  download_format: string | null;
  autodelete_days: number | null;
  index_playlists: boolean | null;
  integrate_sponsorblock: boolean | null;
  subscriptions_channel_size: number | null;
  subscriptions_live_channel_size: number | null;
  subscriptions_shorts_channel_size: number | null;
};

export type ChannelType = {
  channel_active: boolean;
  channel_banner_url: string;
  channel_description: string;
  channel_id: string;
  channel_last_refresh: string;
  channel_name: string;
  channel_overwrites?: ChannelOverwritesType;
  channel_subs: number | null;
  channel_observation?: {
    observed_at: number | null;
    source: 'header' | 'extractor' | null;
    retained: boolean;
    links: string[];
  };
  inventory?: {
    saved?: number;
    media_size?: number;
    last_download_ms?: number;
    queued?: number;
    ignored?: number;
  };
  channel_subscribed: boolean;
  channel_scan_suspended?: boolean;
  channel_tags?: string[];
  channel_thumb_url: string;
  channel_tvart_url: string;
};

const Channels = () => {
  const id = useAuthStore(state => state.auth?.user);
  return id == null ? null : <ChannelBrowser key={id} userId={id} />;
};
const ChannelBrowser = ({ userId }: { userId: number }) => {
  const { userConfig, setUserConfig } = useUserConfigStore();
  const { currentPage, setCurrentPage } = useOutletContext() as OutletContextType;
  const isAdmin = useIsAdmin();

  const [channelListResponse, setChannelListResponse] =
    useState<ApiResponseType<ChannelsListResponse>>();
  const [scan, setScan] = useState(false);
  const [adding, setAdding] = useState(false);
  const [subscriptionError, setSubscriptionError] = useState('');
  const [subscriptionNotice, setSubscriptionNotice] = useState('');
  const [subscriptionJob, setSubscriptionJob] = useState('');
  const [showAddForm, setShowAddForm] = useState(false);
  const [compact, setCompact] = useLocalPreference(userId, 'compact-channels', false);
  const density = compact ? 'compact' : 'comfortable';
  const [refresh, setRefresh] = useState(true);
  const [showNotification, setShowNotification] = useState(false);
  const [channelsToSubscribeTo, setChannelsToSubscribeTo] = useState('');

  const { data: channelListResponseData } = channelListResponse ?? {};

  const channels = channelListResponseData?.data;
  const pagination = channelListResponseData?.paginate;

  const handleUserConfigUpdate = async (config: Partial<UserConfigType>) => {
    const updatedUserConfig = await updateUserConfig(config);
    const { data: updatedUserConfigData } = updatedUserConfig;

    if (updatedUserConfigData) {
      setUserConfig(updatedUserConfigData);
    }
  };

  useEffect(() => {
    (async () => {
      const channelListResponse = await loadChannelList(currentPage, userConfig.show_subed_only);

      setChannelListResponse(channelListResponse);
      setShowNotification(false);
      setRefresh(false);
    })().catch(loadFailed);
  }, [refresh, userConfig.show_subed_only, currentPage, pagination?.current_page]);

  return (
    <>
      <title>ChannelVault | Channels</title>
      <ScrollToTopOnNavigate />
      <div className="boxed-content">
        <div className="cv-heading">
          <h1>Channels</h1>
          {isAdmin && (
            <div className="cv-actions">
              <button
                type="button"
                aria-expanded={showAddForm}
                onClick={() => {
                  setShowAddForm(!showAddForm);
                  setScan(false);
                  setSubscriptionError('');
                  setSubscriptionNotice('');
                }}
                disabled={adding}
              >
                <VaultIcon name={showAddForm ? 'close' : 'plus'} />
                {showAddForm ? 'Cancel' : 'Add channel'}
              </button>
            </div>
          )}
        </div>
        {isAdmin && showAddForm && (
          <div className="cv-add-form">
            <div>
              <label htmlFor="add-Channels">Subscribe to channels</label>

              <textarea
                id="add-Channels"
                value={channelsToSubscribeTo}
                onChange={e => {
                  setChannelsToSubscribeTo(e.currentTarget.value);
                }}
                rows={3}
                placeholder="Channel IDs, channel URLs or video URLs"
              />
              <label>
                <input
                  type="checkbox"
                  checked={scan}
                  disabled={adding}
                  onChange={e => setScan(e.target.checked)}
                />{' '}
                Scan these channels now and queue missing videos
              </label>
              <p>
                {scan
                  ? 'Uses saved filters and scan depth. This can queue many videos.'
                  : 'The next scheduled rescan checks for uploads. For selected titles, use Download newest videos once on the channel’s About page.'}
              </p>
              <Button
                label={scan ? 'Subscribe and scan' : 'Subscribe'}
                type="button"
                disabled={adding || !channelsToSubscribeTo.trim()}
                onClick={async () => {
                  setAdding(true);
                  setSubscriptionError('');
                  try {
                    const result = await updateBulkChannelSubscriptions(
                      channelsToSubscribeTo,
                      true,
                      scan,
                    );
                    if (result.status !== 200 || (scan && !result.data?.task_id)) throw Error();
                    setSubscriptionJob(result.data?.task_id ?? '');
                    setSubscriptionNotice(
                      scan
                        ? 'Subscription and upload scan requested.'
                        : 'Subscription requested. Uploads will be checked on the next rescan.',
                    );
                    setChannelsToSubscribeTo('');
                    setShowNotification(true);
                    setShowAddForm(false);
                  } catch {
                    setSubscriptionError(
                      'Could not confirm the request. Check Jobs before retrying.',
                    );
                  } finally {
                    setAdding(false);
                  }
                }}
              />
              {subscriptionError && <p role="alert">{subscriptionError}</p>}
            </div>
          </div>
        )}
        {subscriptionNotice && (
          <p role="status">
            {subscriptionNotice}{' '}
            <Link
              to={
                Routes.Jobs + (subscriptionJob ? '?job=' + encodeURIComponent(subscriptionJob) : '')
              }
            >
              View jobs
            </Link>
          </p>
        )}
        {isAdmin && subscriptionJob && (
          <AddedChannels key={subscriptionJob} job={subscriptionJob} />
        )}
        <Notifications
          pageName="all"
          update={showNotification}
          setShouldRefresh={isDone => {
            if (isDone || showNotification) {
              setRefresh(true);
            }
          }}
        />

        <div className="cv-browse-tools">
          <select
            aria-label="Subscription status"
            value={String(userConfig.show_subed_only ?? '')}
            onChange={event => {
              const value = event.currentTarget.value;
              void handleUserConfigUpdate({
                show_subed_only: value === '' ? null : value === 'true',
              });
              setCurrentPage(0);
            }}
          >
            <option value="">All channels</option>
            <option value="true">Subscribed only</option>
            <option value="false">Unsubscribed only</option>
          </select>
          <div className="cv-modes" role="group" aria-label="Channels layout">
            {(['compact', 'comfortable', 'cards'] as const).map(size => (
              <button
                key={size}
                type="button"
                aria-pressed={
                  size ===
                  (userConfig.view_style_channel === ViewStylesEnum.Grid ? 'cards' : density)
                }
                onClick={() => {
                  const view = size === 'cards' ? ViewStylesEnum.Grid : ViewStylesEnum.List;
                  if (size !== 'cards') {
                    setCompact(size === 'compact');
                  }
                  if (view !== userConfig.view_style_channel)
                    void handleUserConfigUpdate({ view_style_channel: view as ViewStylesType });
                }}
              >
                {size === 'cards' ? 'Cards' : size === 'comfortable' ? 'Large list' : 'Compact'}
              </button>
            ))}
          </div>
        </div>
        <div
          className={`channel-list cv-channel-list cv-${density} ${userConfig.view_style_channel}`}
        >
          <ChannelList channelList={channels} refreshChannelList={setRefresh} />
        </div>

        {pagination && (
          <div className="boxed-content">
            <Pagination pagination={pagination} setPage={setCurrentPage} />
          </div>
        )}
      </div>
    </>
  );
};

export default Channels;
