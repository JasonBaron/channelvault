import { depths, type ChannelOptions } from '../api/actions/updateChannelOverwrite';
import { useAppSettingsStore } from '../stores/AppSettingsStore';

export type OptionsEditor = {
  value: ChannelOptions;
  update: (patch: ChannelOptions) => void;
  formatSource: string;
};

export function ChannelScan({ value, update }: OptionsEditor) {
  const defaults = useAppSettingsStore(s => s.appSettingsConfig.subscriptions);
  return (
    <>
      <h3>Scan depth</h3>
      <p>
        How many recent uploads to check on each tab. Leave blank to use the application setting.
        Zero skips that tab. Download rules then filter the results.
      </p>
      <div className="cvp-row">
        {depths.map(([key, field, name]) => (
          <label key={key}>
            {name}
            <input
              type="number"
              min={0}
              max={100000}
              value={value[key] ?? ''}
              placeholder={'Inherit · ' + (defaults?.[field] ?? 'All')}
              onChange={e =>
                update({ [key]: e.target.value === '' ? null : e.target.valueAsNumber })
              }
            />
          </label>
        ))}
      </div>
      <label className="cvp-check">
        <input
          type="checkbox"
          checked={!!value.index_playlists}
          onChange={e => update({ index_playlists: e.target.checked })}
        />
        Index channel playlists
      </label>
      <p>
        Enabling this starts a playlist scan when you save. It leaves subscriptions and the download
        queue unchanged.
      </p>
    </>
  );
}

export function SponsorBlock({ value, update }: OptionsEditor) {
  const enabled = useAppSettingsStore(s => s.appSettingsConfig.downloads?.integrate_sponsorblock);
  return (
    <label>
      SponsorBlock
      <select
        value={String(value.integrate_sponsorblock ?? '')}
        onChange={e =>
          update({
            integrate_sponsorblock: e.target.value === '' ? null : e.target.value === 'true',
          })
        }
      >
        <option value="">Use application settings · {enabled ? 'On' : 'Off'}</option>
        <option value="true">On for this channel</option>
        <option value="false">Off for this channel</option>
      </select>
    </label>
  );
}

export function WatchedCleanup({ value, update }: OptionsEditor) {
  const days = useAppSettingsStore(s => s.appSettingsConfig.downloads?.autodelete_days);
  return (
    <div className="cvp-cleanup">
      <h3>Automatic watched cleanup</h3>
      <p>
        This can permanently delete watched videos unless archive protection is on. Leave blank to
        inherit the application setting ({days ? days + ' days' : 'off'}).
      </p>
      <label>
        Days after watching
        <input
          type="number"
          min={1}
          value={value.autodelete_days ?? ''}
          placeholder="Use application settings"
          onChange={e =>
            update({ autodelete_days: e.target.value === '' ? null : e.target.valueAsNumber })
          }
        />
      </label>
      {value.autodelete_days === 0 && (
        <p role="alert">
          The saved value of zero can delete watched videos immediately. Clear it to inherit or set
          a positive number of days.
        </p>
      )}
    </div>
  );
}
