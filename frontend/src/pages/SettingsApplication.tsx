import { HelpLink } from '../components/HelpLink';
import UpdateSettings from '../components/UpdateSettings';
import { loadFailed, saveFailed } from '../stores/RequestNotice';
import PerformanceSettings from '../components/PerformanceSettings';
import { useLocation } from 'react-router-dom';
import '../components/DownloadSchedule.css';
import { ExperimentalSettings } from '../components/Experiments';
import ChannelPolicies from '../components/ChannelPolicies';
import WatchedCleanup from '../components/WatchedCleanup';
import DownloadControls from '../components/DownloadControls';
import { useEffect, useState } from 'react';
import loadSnapshots, { SnapshotListType } from '../api/loader/loadSnapshots';

import PaginationDummy from '../components/PaginationDummy';
import SettingsNavigation from '../components/SettingsNavigation';
import restoreSnapshot from '../api/actions/restoreSnapshot';
import queueSnapshot from '../api/actions/queueSnapshot';
import deleteApiToken from '../api/actions/deleteApiToken';
import Button from '../components/Button';
import loadAppsettingsConfig, { AppSettingsConfigType } from '../api/loader/loadAppsettingsConfig';
import updateAppsettingsConfig from '../api/actions/updateAppsettingsConfig';
import loadApiToken from '../api/loader/loadApiToken';
import InputConfig from '../components/InputConfig';
import ToggleConfig from '../components/ToggleConfig';
import updateCookie from '../api/actions/updateCookie';
import loadCookie, { CookieStateType } from '../api/loader/loadCookie';
import deleteCookie from '../api/actions/deleteCookie';
import validateCookie from '../api/actions/validateCookie';
import { useUserConfigStore } from '../stores/UserConfigStore';

type SettingsApplicationReponses = {
  snapshots?: SnapshotListType;
  appSettingsConfig?: AppSettingsConfigType;
  apiToken?: string;
  cookieState?: CookieStateType;
};

const SettingsApplication = () => {
  const { userConfig } = useUserConfigStore();
  const [response, setResponse] = useState<SettingsApplicationReponses>();
  const [refresh, setRefresh] = useState(false);
  const [visibleSnapshotCount, setVisibleSnapshotCount] = useState(10);

  const snapshots = response?.snapshots;
  const appSettingsConfig = response?.appSettingsConfig;
  const apiToken = response?.apiToken;

  // Subscriptions
  const [videoPageSize, setVideoPageSize] = useState<number | null>(null);
  const [livePageSize, setLivePageSize] = useState<number | null>(null);
  const [shortPageSize, setShortPageSize] = useState<number | null>(null);
  const [playlistPageSize, setPlaylistPageSize] = useState<number | null>(null);
  const [playlistHours, setPlaylistHours] = useState<number | null>(null);
  const [channelHours, setChannelHours] = useState<number | null>(null);
  const [isAutostart, setIsAutostart] = useState<boolean>(false);
  const [isExtractFlat, setIsExtractFlat] = useState<boolean>(true);

  // Downloads
  const [currentScrapingSleep, setCurrentScrapingSleep] = useState<number | null>(null);

  // Download Format
  const [downloadsExtractorLang, setDownloadsExtractorLang] = useState<string | null>(null);
  const [embedMetadata, setEmbedMetadata] = useState(false);

  // Subtitles
  const [subtitleLang, setSubtitleLang] = useState<string | null>(null);
  const [subtitleSource, setSubtitleSource] = useState<string | null>(null);
  const [indexSubtitles, setIndexSubtitles] = useState(false);

  // Comments
  const [commentsMax, setCommentsMax] = useState<string | null>(null);
  const [commentsSort, setCommentsSort] = useState<string>('');

  // Cookie
  const [cookieFormData, setCookieFormData] = useState<string>('');
  const [showCookieForm, setShowCookieForm] = useState<boolean>(false);
  const [cookieBusy, setCookieBusy] = useState(false);
  const [cookieError, setCookieError] = useState('');
  const [potProviderUrl, setPotProviderUrl] = useState<string | null>(null);

  // Integrations
  const [showApiToken, setShowApiToken] = useState(false);
  const [downloadDislikes, setDownloadDislikes] = useState(false);
  const [enableSponsorBlock, setEnableSponsorBlock] = useState(false);
  const [enableCast, setEnableCast] = useState(false);

  // Snapshots
  const [enableSnapshots, setEnableSnapshots] = useState(false);
  const [isSnapshotQueued, setIsSnapshotQueued] = useState(false);
  const [snapshotResult, setSnapshotResult] = useState('');
  const [restoringSnapshot, setRestoringSnapshot] = useState(false);

  const fetchData = async () => {
    const snapshotResponse = await loadSnapshots();
    const appSettingsConfig = await loadAppsettingsConfig();
    const apiTokenResponse = await loadApiToken();
    const cookieStateResponse = await loadCookie();

    const { data: snapshotResponseData } = snapshotResponse ?? {};
    const { data: appSettingsConfigData } = appSettingsConfig ?? {};
    const { data: apiTokenResponseData } = apiTokenResponse ?? {};
    const { data: cookieStateResponseData } = cookieStateResponse ?? {};

    // Subscriptions
    setVideoPageSize(appSettingsConfigData?.subscriptions.channel_size ?? null);
    setLivePageSize(appSettingsConfigData?.subscriptions.live_channel_size ?? null);
    setShortPageSize(appSettingsConfigData?.subscriptions.shorts_channel_size ?? null);
    setPlaylistPageSize(appSettingsConfigData?.subscriptions.playlist_size || null);
    setPlaylistHours(appSettingsConfigData?.subscriptions.playlist_refresh_hours ?? null);
    setChannelHours(appSettingsConfigData?.subscriptions.channel_playlist_refresh_hours ?? null);
    setIsAutostart(appSettingsConfigData?.subscriptions.auto_start || false);
    setIsExtractFlat(appSettingsConfigData?.subscriptions.extract_flat ?? true);

    // Downloads
    setCurrentScrapingSleep(appSettingsConfigData?.downloads.sleep_interval || null);

    // Download Format
    setDownloadsExtractorLang(appSettingsConfigData?.downloads.extractor_lang || null);
    setEmbedMetadata(appSettingsConfigData?.downloads.add_metadata || false);

    // Subtitles
    setSubtitleLang(appSettingsConfigData?.downloads.subtitle || null);
    setSubtitleSource(appSettingsConfigData?.downloads.subtitle_source || null);
    setIndexSubtitles(appSettingsConfigData?.downloads.subtitle_index || false);

    // Comments
    setCommentsMax(appSettingsConfigData?.downloads.comment_max || null);
    setCommentsSort(appSettingsConfigData?.downloads.comment_sort || '');

    // Cookie
    setPotProviderUrl(appSettingsConfigData?.downloads.pot_provider_url || null);

    // Integrations
    setDownloadDislikes(appSettingsConfigData?.downloads.integrate_ryd || false);
    setEnableSponsorBlock(appSettingsConfigData?.downloads.integrate_sponsorblock || false);
    setEnableCast(appSettingsConfigData?.application.enable_cast || false);

    // Snapshots
    setEnableSnapshots(appSettingsConfigData?.application.enable_snapshot || false);

    setResponse({
      snapshots: snapshotResponseData,
      appSettingsConfig: appSettingsConfigData,
      apiToken: apiTokenResponseData?.token,
      cookieState: cookieStateResponseData,
    });
  };

  const handleUpdateConfig = async (
    configKey: string,
    configValue: string | boolean | number | null,
  ) => {
    const [group, key] = configKey.split('.');
    const updatedConfig = { [group]: { [key]: configValue } } as Partial<AppSettingsConfigType>;
    const result = await updateAppsettingsConfig(updatedConfig);
    if (result.status !== 200 || result.error) throw new Error('Settings update failed');
    if (configKey === 'downloads.pot_provider_url') {
      const check = await loadAppsettingsConfig();
      if (check.data?.downloads?.pot_provider_url !== configValue) throw new Error();
    }
    setRefresh(true);
  };

  const handleToggle = (name: string, checked: boolean) => {
    void handleUpdateConfig(name, checked).catch(saveFailed);
  };

  const handleCookieAction = async (action: 'save' | 'validate' | 'revoke') => {
    setCookieBusy(true);
    setCookieError('');
    try {
      const result = await (action === 'save'
        ? updateCookie(cookieFormData)
        : action === 'validate'
          ? validateCookie()
          : deleteCookie());
      if (result.status !== (action === 'revoke' ? 204 : 200) || result.error) {
        throw new Error();
      }
      setShowCookieForm(false);
      setCookieFormData('');
      setRefresh(true);
    } catch {
      setCookieError(
        action === 'save'
          ? 'Could not verify the new cookies. Check the file format and YouTube session.'
          : 'Could not complete the request. Check the connection and try again.',
      );
    } finally {
      setCookieBusy(false);
    }
  };

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    fetchData().catch(loadFailed);
  }, []);

  useEffect(() => {
    if (refresh) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      fetchData().catch(loadFailed);
      setRefresh(false);
    }
  }, [refresh]);

  const { hash } = useLocation();
  const ready = !!appSettingsConfig;
  useEffect(() => {
    if (!hash || !ready) return;
    const target = document.getElementById(hash.slice(1));
    if (target instanceof HTMLDetailsElement) target.open = true;
    target?.scrollIntoView({ block: 'start' });
  }, [hash, ready]);

  return (
    <>
      <title>ChannelVault | Application Settings</title>
      <div className="boxed-content">
        <SettingsNavigation />

        <div className="title-bar">
          <h1>Application settings</h1>
        </div>
        {appSettingsConfig && (
          <div className="cv-options">
            <UpdateSettings initial={appSettingsConfig.application?.update_channel || 'auto'} />
            <PerformanceSettings />
            <details className="info-box-item" id="subscriptions">
              <summary>
                <strong>Subscription Scan</strong>
                <span>Which videos to look for</span>
              </summary>
              <HelpLink topic="application" section="subscription-scan">
                Subscription Scan help
              </HelpLink>
              {userConfig.show_help_text && (
                <div className="help-text">
                  <p>Configure how a subscription Scan tracks videos.</p>
                  <ul>
                    <li>The pagesize configures how many videos are checked.</li>
                    <li>Max recommended page size is 50.</li>
                    <li>Disable shorts or streams by setting their page size to 0 (zero).</li>
                    <li>
                      Autostart automatically starts downloading videos from subscriptions with
                      priority.
                    </li>
                    <li>
                      Fast add extracts and adds videos in bulk. That is much faster but is not able
                      to extract as much metadata during adding to the queue.
                    </li>
                  </ul>
                </div>
              )}
              <div className="settings-box-wrapper">
                <div>
                  <p>Videos page size</p>
                </div>
                <InputConfig
                  type="number"
                  name="subscriptions.channel_size"
                  value={videoPageSize}
                  setValue={setVideoPageSize}
                  oldValue={appSettingsConfig?.subscriptions.channel_size}
                  updateCallback={handleUpdateConfig}
                />
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <p>Live Streams page size</p>
                </div>
                <InputConfig
                  type="number"
                  name="subscriptions.live_channel_size"
                  value={livePageSize}
                  setValue={setLivePageSize}
                  oldValue={appSettingsConfig?.subscriptions.live_channel_size}
                  updateCallback={handleUpdateConfig}
                />
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <p>Shorts page size</p>
                </div>
                <InputConfig
                  type="number"
                  name="subscriptions.shorts_channel_size"
                  value={shortPageSize}
                  setValue={setShortPageSize}
                  oldValue={appSettingsConfig?.subscriptions.shorts_channel_size}
                  updateCallback={handleUpdateConfig}
                />
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <p>Playlist page size</p>
                </div>
                <InputConfig
                  type="number"
                  name="subscriptions.playlist_size"
                  value={playlistPageSize}
                  setValue={setPlaylistPageSize}
                  oldValue={appSettingsConfig?.subscriptions.playlist_size}
                  updateCallback={handleUpdateConfig}
                />
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <label htmlFor="playlist-hours">Subscribed playlists (hours)</label>
                  <p id="playlist-interval-help">
                    Minimum time between YouTube checks during channel discovery and after
                    downloads. Use 0 or Reset to check every time. Enter whole hours up to 720.
                  </p>
                </div>
                <InputConfig
                  id="playlist-hours"
                  describedBy="playlist-interval-help"
                  type="number"
                  name="subscriptions.playlist_refresh_hours"
                  value={playlistHours}
                  setValue={setPlaylistHours}
                  oldValue={appSettingsConfig.subscriptions.playlist_refresh_hours ?? null}
                  updateCallback={handleUpdateConfig}
                />
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <label htmlFor="channel-playlist-hours">Other channel playlists (hours)</label>
                  <p id="channel-interval-help">
                    New playlists and saved videos are still matched. Subscription scans and
                    individual playlist reindexing always check YouTube.
                  </p>
                </div>
                <InputConfig
                  id="channel-playlist-hours"
                  describedBy="playlist-interval-help channel-interval-help"
                  type="number"
                  name="subscriptions.channel_playlist_refresh_hours"
                  value={channelHours}
                  setValue={setChannelHours}
                  oldValue={appSettingsConfig.subscriptions.channel_playlist_refresh_hours ?? null}
                  updateCallback={handleUpdateConfig}
                />
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <p>Autostart download subscriptions</p>
                </div>
                <ToggleConfig
                  name="subscriptions.auto_start"
                  value={isAutostart}
                  updateCallback={handleToggle}
                />
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <p>Fast add</p>
                </div>
                <ToggleConfig
                  name="subscriptions.extract_flat"
                  value={isExtractFlat}
                  updateCallback={handleToggle}
                />
              </div>
            </details>
            <ChannelPolicies mode="settings" />
            <details className="info-box-item" id="downloads">
              <summary>
                <strong>Downloads</strong>
                <span>Quality and speed</span>
              </summary>
              <HelpLink topic="application" section="downloads">
                Downloads help
              </HelpLink>
              <DownloadControls
                saved={appSettingsConfig.downloads}
                onSaved={values => {
                  setResponse(prev =>
                    prev?.appSettingsConfig
                      ? {
                          ...prev,
                          appSettingsConfig: {
                            ...prev.appSettingsConfig,
                            downloads: { ...prev.appSettingsConfig.downloads, ...values },
                          },
                        }
                      : prev,
                  );
                }}
              />
              {userConfig.show_help_text && (
                <div className="help-text">
                  <p>
                    This wait applies to video transfers and manual imports. Subscription scans pace
                    metadata requests separately and back off when the provider is busy.
                  </p>
                </div>
              )}
              <div className="settings-box-wrapper">
                <div>
                  <p>Wait between downloads (seconds)</p>
                </div>
                <InputConfig
                  type="number"
                  name="downloads.sleep_interval"
                  value={currentScrapingSleep}
                  setValue={setCurrentScrapingSleep}
                  oldValue={appSettingsConfig?.downloads.sleep_interval}
                  updateCallback={handleUpdateConfig}
                />
              </div>
              <WatchedCleanup
                saved={appSettingsConfig.downloads.autodelete_days}
                onSaved={autodelete_days =>
                  setResponse(prev =>
                    prev?.appSettingsConfig
                      ? {
                          ...prev,
                          appSettingsConfig: {
                            ...prev.appSettingsConfig,
                            downloads: { ...prev.appSettingsConfig.downloads, autodelete_days },
                          },
                        }
                      : prev,
                  )
                }
              />
            </details>
            <details className="info-box-item" id="metadata">
              <summary>
                <strong>Metadata</strong>
                <span>Video information</span>
              </summary>
              <HelpLink topic="application" section="metadata-subtitles-and-comments">
                Metadata help
              </HelpLink>
              {userConfig.show_help_text && (
                <div className="help-text">
                  <p>
                    Language affects translated titles and descriptions where available. Audio
                    tracks are selected separately. Embedding writes metadata and artwork to the
                    file.
                  </p>
                </div>
              )}
              <div className="settings-box-wrapper">
                <div>
                  <p>Metadata language</p>
                </div>
                <InputConfig
                  type="text"
                  name="downloads.extractor_lang"
                  value={downloadsExtractorLang}
                  setValue={setDownloadsExtractorLang}
                  oldValue={appSettingsConfig.downloads.extractor_lang}
                  updateCallback={handleUpdateConfig}
                />
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <p>Embed metadata</p>
                </div>
                <ToggleConfig
                  name="downloads.add_metadata"
                  value={embedMetadata}
                  updateCallback={handleToggle}
                />
              </div>
            </details>
            <details className="info-box-item" id="subtitles">
              <summary>
                <strong>Subtitles</strong>
                <span>Languages and embedding</span>
              </summary>
              <HelpLink topic="application" section="metadata-subtitles-and-comments">
                Subtitles help
              </HelpLink>
              {userConfig.show_help_text && (
                <div className="help-text">
                  <p>Additional subtitle options show once you choose a language.</p>
                  <ul>
                    <li>
                      Choose which subtitles to download, add comma separated language codes, e.g.{' '}
                      <span className="settings-current">en, de, zh-Hans</span>
                    </li>
                    <li>
                      Enabling auto generated subtitles adds fallback to less accurate auto
                      generated subtitles from YT.
                    </li>
                    <li>
                      Indexing subtitles add the fulltext to the ES index. Not recommended on low
                      end hardware.
                    </li>
                  </ul>
                </div>
              )}
              <div className="settings-box-wrapper">
                <div>
                  <p>Choose subtitle language</p>
                </div>
                <InputConfig
                  type="text"
                  name="downloads.subtitle"
                  value={subtitleLang}
                  setValue={setSubtitleLang}
                  oldValue={appSettingsConfig?.downloads.subtitle}
                  updateCallback={handleUpdateConfig}
                />
              </div>
              {appSettingsConfig?.downloads.subtitle && (
                <>
                  <div className="settings-box-wrapper">
                    <div>
                      <p>Enable auto generated subtitles</p>
                    </div>
                    <ToggleConfig
                      name="subtitle_source"
                      label="Enable auto generated subtitles"
                      value={subtitleSource === 'auto'}
                      updateCallback={(_, checked) => {
                        handleUpdateConfig(
                          'downloads.subtitle_source',
                          checked ? 'auto' : 'user',
                        ).catch(saveFailed);
                      }}
                    />
                  </div>
                  <div className="settings-box-wrapper">
                    <div>
                      <p>Enable subtitle index</p>
                    </div>
                    <ToggleConfig
                      name="downloads.subtitle_index"
                      value={indexSubtitles}
                      updateCallback={handleToggle}
                    />
                  </div>
                </>
              )}
            </details>
            <details className="info-box-item" id="comments">
              <summary>
                <strong>Comments</strong>
                <span>How many to save</span>
              </summary>
              <HelpLink topic="application" section="metadata-subtitles-and-comments">
                Comments help
              </HelpLink>
              {userConfig.show_help_text && (
                <div className="help-text">
                  <p>Additional options show once you set a comment index option.</p>
                  <ul>
                    <li>
                      Download and index comments. Browsable on the video detail page. Example:
                      <ul>
                        <li>
                          <span className="settings-current">all,100,all,30,all</span>: Get 100
                          max-parents and 30 max-replies-per-thread at any depth.
                        </li>
                        <li>
                          <span className="settings-current">1000,all,all,50,2</span>: Get a total
                          of 1000 comments over all, 50 replies per thread, only 2 levels of depth.
                        </li>
                        <li>
                          Values are in the format:{' '}
                          <span className="settings-current">
                            max-comments,max-parents,max-replies,max-replies-per-thread,max-depth
                          </span>
                          .
                        </li>
                        <li>Choose wisely, as extracting comments is slow.</li>
                      </ul>
                    </li>
                    <li>The sort order changes how comments are indexed.</li>
                  </ul>
                </div>
              )}
              <div className="settings-box-wrapper">
                <div>
                  <p>Index comments</p>
                </div>
                <InputConfig
                  type="text"
                  name="downloads.comment_max"
                  value={commentsMax}
                  setValue={setCommentsMax}
                  oldValue={appSettingsConfig?.downloads.comment_max}
                  updateCallback={handleUpdateConfig}
                />
              </div>
              {appSettingsConfig?.downloads.comment_max && (
                <div className="settings-box-wrapper">
                  <div>
                    <p>Comment sort method</p>
                  </div>
                  <div>
                    <select
                      name="downloads.comment_sort"
                      value={commentsSort}
                      onChange={event => {
                        handleUpdateConfig('downloads.comment_sort', event.target.value).catch(
                          saveFailed,
                        );
                      }}
                    >
                      <option value="top">sort comments by top</option>
                      <option value="new">sort comments by new</option>
                    </select>
                  </div>
                </div>
              )}
            </details>
            <details className="info-box-item" id="cookie">
              <summary>
                <strong>YouTube access</strong>
                <span>Cookies and optional PO tokens</span>
              </summary>
              <HelpLink topic="application" section="youtube-access">
                YouTube access help
              </HelpLink>
              {userConfig.show_help_text && (
                <div className="help-text">
                  <p>
                    ChannelVault uses your YouTube session for requests that need sign-in. Only
                    import cookies from an account you control. Treat them like a password.
                  </p>
                  <p>
                    Paste the contents of a Netscape-format cookie file, then save. Validate checks
                    the saved session with YouTube. Revoke removes it from ChannelVault.
                  </p>
                </div>
              )}
              <div className="settings-box-wrapper">
                <div>
                  <p>YouTube cookies</p>
                </div>
                <div>
                  {response?.cookieState?.cookie_enabled ? (
                    <>
                      <p>
                        Cookies enabled
                        {response.cookieState.status !== undefined && (
                          <span
                            className={
                              response.cookieState.status ? 'settings-current' : 'danger-zone'
                            }
                          >
                            {response.cookieState.status
                              ? ' · Validation passed'
                              : ' · Validation failed'}
                            {response.cookieState.validated_str &&
                              ' · ' + response.cookieState.validated_str}
                          </span>
                        )}
                      </p>
                      <div className="button-box">
                        <button
                          className="danger-button"
                          disabled={cookieBusy || response.cookieState.locked}
                          onClick={() => handleCookieAction('revoke')}
                        >
                          Revoke
                        </button>
                        <button
                          disabled={cookieBusy}
                          onClick={() => handleCookieAction('validate')}
                        >
                          Validate
                        </button>
                      </div>
                    </>
                  ) : (
                    <p>
                      {response?.cookieState ? 'Cookies disabled' : 'Cookie status unavailable'}
                    </p>
                  )}
                  {cookieBusy && <p role="status">Updating YouTube access…</p>}
                  {cookieError && <p role="alert">{cookieError}</p>}
                  {response?.cookieState?.locked ? (
                    <p>Managed by deployment</p>
                  ) : showCookieForm ? (
                    <>
                      <textarea
                        rows={4}
                        disabled={cookieBusy}
                        aria-label="YouTube cookies in Netscape format"
                        autoComplete="off"
                        spellCheck={false}
                        value={cookieFormData}
                        onChange={e => {
                          setCookieFormData(e.currentTarget.value);
                        }}
                      />
                      <div className="button-box">
                        <button
                          onClick={() => handleCookieAction('save')}
                          disabled={cookieBusy || !cookieFormData.trim()}
                          type="button"
                        >
                          Save cookies
                        </button>
                        <button
                          disabled={cookieBusy}
                          onClick={() => {
                            setCookieError('');
                            setCookieFormData('');
                            setShowCookieForm(false);
                          }}
                        >
                          Cancel
                        </button>
                      </div>
                    </>
                  ) : (
                    <div>
                      <button disabled={cookieBusy} onClick={() => setShowCookieForm(true)}>
                        {response?.cookieState?.cookie_enabled
                          ? 'Update cookies'
                          : 'Import cookies'}
                      </button>
                    </div>
                  )}
                </div>
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <label htmlFor="po-provider">PO token provider URL (optional)</label>
                  <p id="po-provider-help">
                    Leave blank unless you run a trusted BGUtil service. Enter its base URL here.
                  </p>
                  {userConfig.show_help_text && (
                    <p>
                      YouTube requires a Proof of Origin (PO) token for some requests. This service
                      supplies tokens to yt-dlp. It works separately from sign-in and has no effect
                      on playback of saved videos.
                    </p>
                  )}
                </div>
                <InputConfig
                  id="po-provider"
                  describedBy="po-provider-help"
                  type="text"
                  name="downloads.pot_provider_url"
                  value={potProviderUrl}
                  setValue={setPotProviderUrl}
                  oldValue={appSettingsConfig.downloads.pot_provider_url}
                  updateCallback={(name, value) =>
                    handleUpdateConfig(
                      name,
                      typeof value === 'string' ? value.trim() || null : value,
                    )
                  }
                />
              </div>
            </details>
            <details className="info-box-item" id="sntegrations">
              <summary>
                <strong>Integrations</strong>
                <span>External services</span>
              </summary>
              <HelpLink topic="application" section="integrations">
                Integrations help
              </HelpLink>
              {userConfig.show_help_text && (
                <div className="help-text">
                  <ul>
                    <li>The API token is used to make automater requests to TA through the API.</li>
                    <li>
                      Return Youtube Dislike is a crowdsourced database of dislikes.
                      <ul>
                        <li>Make sure to contribute to this excellent project.</li>
                        <li>
                          More details{' '}
                          <a
                            href="https://returnyoutubedislike.com/"
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            here
                          </a>
                          .
                        </li>
                      </ul>
                    </li>
                    <li>
                      Sponsorblock is a crowdsourced database of timestamps marking sponsored slots
                      for a video.
                      <ul>
                        <li>This can also be configured on a per channel basis.</li>
                        <li>Make sure to contribute to this excellent project.</li>
                        <li>
                          More details{' '}
                          <a
                            href="https://sponsor.ajay.app/"
                            target="_blank"
                            rel="noopener noreferrer"
                          >
                            here
                          </a>
                          .
                        </li>
                      </ul>
                    </li>
                  </ul>
                </div>
              )}
              <div className="settings-box-wrapper">
                <div>
                  <p>API token</p>
                </div>
                <div>
                  {showApiToken && <input readOnly value={apiToken} />}
                  <button onClick={() => setShowApiToken(!showApiToken)}>
                    {showApiToken ? 'Hide' : 'Show'}
                  </button>
                  {showApiToken && (
                    <Button
                      className="danger-button"
                      label="Revoke"
                      type="button"
                      onClick={async () => {
                        await deleteApiToken();
                        setShowApiToken(false);
                        setRefresh(true);
                      }}
                    />
                  )}
                </div>
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <p>
                    Enable{' '}
                    <a
                      href="https://returnyoutubedislike.com/"
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      returnyoutubedislike
                    </a>
                  </p>
                </div>
                <ToggleConfig
                  name="downloads.integrate_ryd"
                  value={downloadDislikes}
                  updateCallback={handleToggle}
                />
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <p>
                    Enable{' '}
                    <a href="https://sponsor.ajay.app/" target="_blank" rel="noopener noreferrer">
                      Sponsorblock
                    </a>
                  </p>
                </div>
                <ToggleConfig
                  name="downloads.integrate_sponsorblock"
                  value={enableSponsorBlock}
                  updateCallback={handleToggle}
                />
              </div>
              <div className="settings-box-wrapper">
                <div>
                  <p>Enable Cast</p>
                </div>
                <ToggleConfig
                  name="application.enable_cast"
                  value={enableCast}
                  updateCallback={handleToggle}
                />
              </div>
            </details>
            <details className="info-box-item" id="snapshots">
              <summary>
                <strong>Snapshots</strong>
                <span>Index snapshots</span>
              </summary>
              <HelpLink topic="application" section="snapshots-and-experimental-features">
                Snapshots help
              </HelpLink>
              {userConfig.show_help_text && (
                <div className="help-text">
                  <p>
                    Automatically create daily deduplicated snapshots of the index, stored in
                    Elasticsearch. Restoring a snapshot replaces the active catalog after
                    validation. Turning off the schedule keeps existing snapshots. Turn it back on
                    to browse or restore them.
                  </p>
                </div>
              )}
              <div className="settings-box-wrapper">
                <div>
                  <p>Schedule daily index snapshots</p>
                </div>
                <ToggleConfig
                  name="application.enable_snapshot"
                  value={enableSnapshots}
                  updateCallback={handleToggle}
                />
              </div>
              <div className="settings-box-wrapper">
                <div></div>
                <div>
                  <div>
                    {appSettingsConfig?.application.enable_snapshot && snapshots && (
                      <>
                        <p>
                          Create next snapshot:{' '}
                          <span className="settings-current">{snapshots.next_exec_str}</span>,
                          snapshots expire after{' '}
                          <span className="settings-current">{snapshots.expire_after}</span>
                          . <br />
                          {isSnapshotQueued && <span>Snapshot in progress</span>}
                          {!isSnapshotQueued && (
                            <Button
                              label="Create snapshot now"
                              id="createButton"
                              onClick={async () => {
                                setIsSnapshotQueued(true);
                                await queueSnapshot();
                              }}
                            />
                          )}
                        </p>
                        <br />
                        <p role="status">
                          {restoringSnapshot
                            ? 'Restoring and validating snapshot…'
                            : snapshotResult}
                        </p>
                        {!restoringSnapshot && snapshots.snapshots && (
                          <>
                            {snapshots.snapshots?.slice(0, visibleSnapshotCount).map(snapshot => (
                              <p key={snapshot.id}>
                                <Button
                                  label="Restore"
                                  disabled={snapshot.state !== 'SUCCESS'}
                                  onClick={async () => {
                                    if (
                                      !window.confirm(
                                        `Replace all catalog indexes with snapshot ${snapshot.id}? Later changes will no longer be visible. Stop other jobs first.`,
                                      )
                                    )
                                      return;
                                    setRestoringSnapshot(true);
                                    try {
                                      const result = await restoreSnapshot(snapshot.id);
                                      if (!result.data?.accepted) throw new Error();
                                      setSnapshotResult(
                                        'Snapshot restored. Reload to see the restored catalog.',
                                      );
                                    } catch {
                                      setSnapshotResult(
                                        'Restore could not be confirmed. Check the catalog and server logs before retrying.',
                                      );
                                    } finally {
                                      setRestoringSnapshot(false);
                                    }
                                  }}
                                />{' '}
                                Snapshot created on:{' '}
                                <span className="settings-current">{snapshot.start_date}</span>,
                                took{' '}
                                <span className="settings-current">{snapshot.duration_s}s</span> to
                                create. State: <i>{snapshot.state}</i>
                              </p>
                            ))}
                            {visibleSnapshotCount < snapshots.snapshots.length && (
                              <Button
                                label="Load More"
                                onClick={() => {
                                  setVisibleSnapshotCount(visibleSnapshotCount + 10);
                                }}
                              />
                            )}
                          </>
                        )}
                      </>
                    )}
                  </div>
                </div>
              </div>
            </details>
          </div>
        )}
        <ExperimentalSettings />
      </div>

      <PaginationDummy />
    </>
  );
};

export default SettingsApplication;
