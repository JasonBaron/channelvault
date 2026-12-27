import updateUserConfig, {
  ColourConstant,
  ColourVariants,
  FileSizeUnits,
  UserConfigType,
} from '../api/actions/updateUserConfig';
import { useOutletContext } from 'react-router-dom';
import type { OutletContextType } from './Base';
import SettingsNavigation from '../components/SettingsNavigation';

import useIsAdmin from '../functions/useIsAdmin';
import { useUserConfigStore } from '../stores/UserConfigStore';
import { useEffect, useState } from 'react';
import { validClientId } from '../functions/youtubeRating';
import ToggleConfig from '../components/ToggleConfig';

const SettingsUser = () => {
  const { userConfig, setUserConfig } = useUserConfigStore();
  const isAdmin = useIsAdmin();
  const { startInLibrary, setStartInLibrary } = useOutletContext<OutletContextType>();

  const [actions, setActions] = useState(
    () => localStorage.getItem('channelvault.actions') || 'both',
  );
  const [client, setClient] = useState(
    () => localStorage.getItem('channelvault.youtubeClient') || '',
  );
  const [missing, setMissing] = useState(
    () => localStorage.getItem('channelvault.missing') || 'disabled',
  );
  const [player, setPlayer] = useState(() =>
    localStorage.getItem('channelvault.player') === 'native' ? 'native' : 'enhanced',
  );
  const [styleSheet, setStyleSheet] = useState<ColourVariants>(userConfig.stylesheet);
  const [pageSize, setPageSize] = useState<number>(userConfig.page_size);
  const [showHelpText, setShowHelpText] = useState(userConfig.show_help_text);
  const [selectedFileSizeUnit, setSelectedFileSizeUnit] = useState(FileSizeUnits.Binary);

  useEffect(() => {
    (async () => {
      setStyleSheet(userConfig.stylesheet);
      setPageSize(userConfig.page_size);
      setShowHelpText(userConfig.show_help_text);
      setSelectedFileSizeUnit(userConfig.file_size_unit);
    })();
  }, [
    userConfig.page_size,
    userConfig.stylesheet,
    userConfig.show_help_text,
    userConfig.file_size_unit,
  ]);

  const handleStyleSheetChange = async (selectedStyleSheet: ColourVariants) => {
    handleUserConfigUpdate({ stylesheet: selectedStyleSheet });
    setStyleSheet(selectedStyleSheet);

    // Store in local storage for pages like login, without a userConfig
    localStorage.setItem('stylesheet', selectedStyleSheet);
  };

  const handlePageSizeChange = async () => {
    handleUserConfigUpdate({ page_size: pageSize });
  };

  const handleShowHelpTextChange = async (configKey: string, configValue: boolean) => {
    handleUserConfigUpdate({ [configKey]: configValue });
  };

  const handleFileSizeUnitChange = async (configKey: string, configValue: string) => {
    handleUserConfigUpdate({ [configKey]: configValue });
  };

  const handleUserConfigUpdate = async (config: Partial<UserConfigType>) => {
    const updatedUserConfig = await updateUserConfig(config);
    const { data: updatedUserConfigData } = updatedUserConfig;

    if (updatedUserConfigData) {
      setUserConfig(updatedUserConfigData);
    }
  };

  return (
    <>
      <title>ChannelVault | User Settings</title>
      <div className="boxed-content">
        <SettingsNavigation />

        <div className="title-bar">
          <h1>User settings</h1>
        </div>
        <div className="info-box">
          <div className="info-box-item">
            <h2>Appearance</h2>
            <div className="settings-box-wrapper">
              <label htmlFor="start-page">Start page on this browser</label>
              <select
                id="start-page"
                value={startInLibrary ? 'library' : 'overview'}
                onChange={e => setStartInLibrary(e.target.value === 'library')}
              >
                <option value="overview">Overview</option>
                <option value="library">Library</option>
              </select>
            </div>
            <div className="settings-box-wrapper">
              <div>
                <label htmlFor="id_stylesheet">Theme</label>
              </div>
              <div>
                <select
                  name="stylesheet"
                  id="id_stylesheet"
                  value={styleSheet}
                  onChange={event => {
                    handleStyleSheetChange(event.target.value as ColourVariants);
                  }}
                >
                  <option value={ColourConstant.Midnight}>Midnight</option>
                  <option value={ColourConstant.Dark}>Dark</option>
                  <optgroup label="More themes">
                    {Object.entries(ColourConstant)
                      .filter(([k]) => !['Midnight', 'Dark'].includes(k))
                      .map(([name, value]) => (
                        <option key={value} value={value}>
                          {name}
                        </option>
                      ))}
                  </optgroup>
                </select>
              </div>
            </div>

            <div className="settings-box-wrapper">
              <div>
                <label htmlFor="playback-controls">Video controls on this browser</label>
              </div>
              <div>
                <select
                  id="playback-controls"
                  value={player}
                  onChange={event => {
                    localStorage.setItem('channelvault.player', event.target.value);
                    setPlayer(event.target.value);
                  }}
                >
                  <option value="enhanced">Enhanced with chapter markers</option>
                  <option value="native">Browser controls</option>
                </select>
              </div>
            </div>

            <div className="settings-box-wrapper">
              <div>
                <label htmlFor="video-actions">Video actions on this browser</label>
              </div>
              <div>
                <select
                  id="video-actions"
                  value={actions}
                  onChange={e => {
                    localStorage.setItem('channelvault.actions', e.target.value);
                    setActions(e.target.value);
                  }}
                >
                  <option value="buttons">Buttons</option>
                  <option value="icons">Icons</option>
                  <option value="both">Icons and text</option>
                </select>
              </div>
            </div>
            <div className="settings-box-wrapper">
              <div>
                <label htmlFor="youtube-client">YouTube ratings (optional)</label>
              </div>
              <div>
                <input
                  type="text"
                  id="youtube-client"
                  autoComplete="off"
                  placeholder="Google web client ID"
                  value={client}
                  onChange={e => {
                    const value = e.target.value.trim();
                    setClient(value);
                    if (validClientId(value))
                      localStorage.setItem('channelvault.youtubeClient', value);
                    else localStorage.removeItem('channelvault.youtubeClient');
                  }}
                />
                {client && !validClientId(client) && (
                  <p role="alert">Invalid client ID. YouTube sharing is off.</p>
                )}
                <p>
                  Thumbs save to your ChannelVault account. Enter a public Google OAuth web client
                  ID to enable sending ratings separately on this browser. Never enter a client
                  secret. Clear to disable.
                </p>
              </div>
            </div>

            <div className="settings-box-wrapper">
              <div>
                <label htmlFor="missing-behavior">Missing playlist videos on this browser</label>
              </div>
              <div>
                <select
                  id="missing-behavior"
                  value={missing}
                  onChange={event => {
                    localStorage.setItem('channelvault.missing', event.target.value);
                    setMissing(event.target.value);
                  }}
                >
                  <option value="disabled">Gray out the title</option>
                  {isAdmin && <option value="now">Download now and play when ready</option>}
                  {isAdmin && <option value="queue">Add to scheduled queue</option>}
                  <option value="youtube">Open on YouTube</option>
                </select>
                <p>Applies when you click a missing title. Play all skips missing videos.</p>
              </div>
            </div>

            <div className="settings-box-wrapper">
              <div>
                <p>Archive view page size</p>
              </div>
              <div>
                <input
                  type="number"
                  name="page_size"
                  id="id_page_size"
                  value={pageSize || 12}
                  onChange={event => {
                    setPageSize(Number(event.target.value));
                  }}
                />

                <div className="button-box">
                  {userConfig.page_size !== pageSize && (
                    <>
                      <button onClick={handlePageSizeChange}>Update</button>
                      <button onClick={() => setPageSize(userConfig.page_size)}>Cancel</button>
                    </>
                  )}
                </div>
              </div>
            </div>

            <div className="settings-box-wrapper">
              <div>
                <p>Show help text</p>
              </div>

              <ToggleConfig
                name="show_help_text"
                value={showHelpText}
                updateCallback={handleShowHelpTextChange}
              />
            </div>

            <div
              className="settings-box-wrapper"
              title="Metric (SI) units, aka powers of 1000. Binary (IEC), aka powers of 1024."
            >
              <div>
                <label htmlFor="file-size-unit">File size units</label>
              </div>

              <select
                id="file-size-unit"
                value={selectedFileSizeUnit}
                onChange={event => {
                  handleFileSizeUnitChange('file_size_unit', event.currentTarget.value);
                }}
              >
                <option value={FileSizeUnits.Metric}>SI units</option>
                <option value={FileSizeUnits.Binary}>Binary units</option>
              </select>
            </div>
          </div>
        </div>

        {isAdmin && (
          <div className="settings-group">
            <h2>User Management</h2>
            <p>Manage accounts and passwords in Django admin.</p>
            <a href="/admin/">Open Django admin</a>
          </div>
        )}
      </div>
    </>
  );
};

export default SettingsUser;
