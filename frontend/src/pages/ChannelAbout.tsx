import ChannelPolicies from '../components/ChannelPolicies';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import ChannelOverview from '../components/ChannelOverview';
import { useEffect, useState } from 'react';
import loadChannelById, { ChannelResponseType } from '../api/loader/loadChannelById';
import Linkify from '../components/Linkify';
import deleteChannel from '../api/actions/deleteChannel';
import Routes from '../configuration/routes/RouteList';
import ReindexActions from '../components/ReindexActions';
import formatDate from '../functions/formatDates';
import PaginationDummy from '../components/PaginationDummy';
import Button from '../components/Button';
import useIsAdmin from '../functions/useIsAdmin';
import { ApiResponseType } from '../functions/APIClient';

export type OutletContextType = {
  currentPage: number;
  setCurrentPage: (page: number) => void;
};

type ChannelAboutParams = {
  channelId: string;
};

const ChannelAbout = () => {
  const { channelId } = useParams() as ChannelAboutParams;
  const navigate = useNavigate();
  const isAdmin = useIsAdmin();

  const [showDeleteConfirm, setShowDeleteConfirm] = useState(false);
  const [descriptionExpanded, setDescriptionExpanded] = useState(false);
  const [refresh, setRefresh] = useState(true);

  const [channelResponse, setChannelResponse] = useState<ApiResponseType<ChannelResponseType>>();

  const channel = channelResponse?.data;
  const { hash } = useLocation();

  useEffect(() => {
    if (hash === '#channel-settings' && channel?.channel_id === channelId && isAdmin)
      document.getElementById('channel-settings')?.scrollIntoView();
  }, [hash, channel?.channel_id, channelId, isAdmin]);

  useEffect(() => {
    if (!refresh && channel?.channel_id === channelId) return;
    let alive = true;
    loadChannelById(channelId)
      .then(response => {
        if (alive) {
          setChannelResponse(response);
          setRefresh(false);
        }
      })
      .catch(() => {
        if (alive) setRefresh(false);
      });
    return () => {
      alive = false;
    };
  }, [refresh, channelId, channel?.channel_id]);

  if (!channel || channel.channel_id !== channelId) {
    return 'Channel not found!';
  }

  return (
    <>
      <title>{`ChannelVault | Channel: About ${channel.channel_name}`}</title>
      <div className="boxed-content">
        <div className="info-box info-box-3">
          <ChannelOverview
            channelPage={{
              description: channel.channel_description,
              observation: channel.channel_observation,
            }}
            channelId={channel.channel_id}
            channelname={channel.channel_name}
            channelSubs={channel.channel_subs}
            channelSubscribed={channel.channel_subscribed}
            channelThumbUrl={channel.channel_thumb_url}
            setRefresh={setRefresh}
          />

          <div className="info-box-item">
            <div>
              <p>Last refreshed: {formatDate(channel.channel_last_refresh)}</p>
              {channel.channel_scan_suspended && (
                <p>
                  YouTube removed this channel. Scans suspended. You can resume scans from Channels
                  if it returns.
                </p>
              )}
              {!channel.channel_scan_suspended && channel.channel_active && (
                <p>
                  Youtube:{' '}
                  <a
                    href={`https://www.youtube.com/channel/${channel.channel_id}`}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    Active
                  </a>
                </p>
              )}
              {!channel.channel_scan_suspended && !channel.channel_active && (
                <p>Youtube: Deactivated</p>
              )}
            </div>
          </div>

          <div className="info-box-item">
            <div>
              {isAdmin && (
                <>
                  <div className="button-box">
                    {!showDeleteConfirm && (
                      <Button
                        label="Delete Channel"
                        id="delete-item"
                        onClick={() => setShowDeleteConfirm(!showDeleteConfirm)}
                      />
                    )}

                    {showDeleteConfirm && (
                      <div className="delete-confirm">
                        <span>
                          Delete {channel.channel_name} including all videos? Deleted videos will be
                          excluded from future downloads.{' '}
                        </span>

                        <Button
                          label="Delete"
                          className="danger-button"
                          onClick={async () => {
                            await deleteChannel(channelId);
                            navigate(Routes.Channels);
                          }}
                        />

                        <Button
                          label="Cancel"
                          onClick={() => setShowDeleteConfirm(!showDeleteConfirm)}
                        />
                      </div>
                    )}
                  </div>
                  <br></br>
                  <p>
                    Reindexing refreshes metadata for this channel and its saved videos. Use Channel
                    policy below to queue missing uploads.
                  </p>
                  <ReindexActions
                    key={channelId}
                    id={channelId}
                    type="channel"
                    title={channel.channel_name}
                  />
                </>
              )}
            </div>
          </div>
        </div>

        {channel.channel_description && (
          <div className="description-box">
            <p
              id={descriptionExpanded ? 'text-expand-expanded' : 'text-expand'}
              className="description-text"
            >
              <Linkify>{channel.channel_description}</Linkify>
            </p>

            <Button
              label="Show more"
              id="text-expand-button"
              onClick={() => setDescriptionExpanded(!descriptionExpanded)}
            />
          </div>
        )}

        {channel?.channel_tags && channel.channel_tags.length > 0 && (
          <div className="description-box">
            <div className="video-tag-box">
              {channel.channel_tags.map(tag => {
                return (
                  <span key={tag} className="video-tag">
                    {tag}
                  </span>
                );
              })}
            </div>
          </div>
        )}

        {isAdmin && (
          <div className="info-box">
            <ChannelPolicies
              mode="channel"
              channelId={channel.channel_id}
              subscribed={channel.channel_subscribed}
              options={channel.channel_overwrites}
            />
          </div>
        )}
      </div>

      <PaginationDummy />
    </>
  );
};

export default ChannelAbout;
