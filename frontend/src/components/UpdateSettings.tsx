import { HelpLink } from './HelpLink';
import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import updateAppsettingsConfig from '../api/actions/updateAppsettingsConfig';
import Routes from '../configuration/routes/RouteList';
import APIClient from '../functions/APIClient';

type Choice = 'auto' | 'main' | 'develop' | 'off';
const updated = 'channelvault:update-checked';
const endpoint = '/api/appsettings/updates/';
const messages = {
  unknown: 'No recent check.',
  unavailable: 'Could not verify the build with GitHub. Try again later.',
  unverified: 'The publish or recovery checks could not be verified.',
  failed: 'A required GitHub check failed.',
  pending: 'Waiting for GitHub checks and recovery tests.',
  off: 'Update checks are off.',
  current: 'You are running the latest verified build.',
  ready: 'Build and recovery checks passed.',
};
type Status = {
  channel: string;
  default: string;
  installed: string;
  state: keyof typeof messages;
  version?: string;
  checked?: string;
  run?: number;
};

async function readStatus(refresh = false) {
  const result = await APIClient<Status>(endpoint, { method: refresh ? 'POST' : 'GET' });
  if (!result.data?.state || result.status !== 200) throw new Error();
  return result.data;
}

export function UpdateNotice() {
  const [build, setBuild] = useState<Status>();
  useEffect(() => {
    let active = true;
    const read = () => {
      readStatus()
        .then(data => {
          if (active) setBuild(data);
        })
        .catch(() => {
          if (active) setBuild(undefined);
        });
    };
    read();
    window.addEventListener(updated, read);
    return () => {
      active = false;
      window.removeEventListener(updated, read);
    };
  }, []);
  if (build?.state !== 'ready') return null;
  return (
    <Link to={Routes.SettingsApplication + '#updates'}>
      {build.channel} build available · {build.version}
    </Link>
  );
}

export default function UpdateSettings({ initial }: { initial: Choice }) {
  const [choice, setChoice] = useState(initial);
  const [status, setStatus] = useState<Status>();
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true;
    readStatus()
      .then(value => {
        if (active) setStatus(value);
      })
      .catch(() => {
        if (active) setError('Unable to load the last update check.');
      })
      .finally(() => {
        if (active) setBusy(false);
      });
    return () => {
      active = false;
    };
  }, []);

  async function check(next?: Choice) {
    setBusy(true);
    setError('');
    try {
      if (next) {
        const result = await updateAppsettingsConfig({ application: { update_channel: next } });
        if (result.status !== 200 || result.error) throw new Error();
      }
      const data = await readStatus(!next);
      if (next && data.channel !== (next === 'auto' ? data.default : next)) throw new Error();
      if (next) setChoice(next);
      setStatus(data);
      window.dispatchEvent(new Event(updated));
    } catch {
      setStatus(undefined);
      setError(
        next
          ? 'Could not confirm the update channel. Reload to check.'
          : 'Could not check for updates.',
      );
    } finally {
      setBusy(false);
    }
  }

  return (
    <details id="updates" className="info-box-item">
      <summary>
        <strong>ChannelVault updates</strong>
        <span>
          {status?.state === 'ready' ? status.version + ' available' : 'Check published builds'}
        </span>
      </summary>
      <HelpLink topic="application" section="updates-and-monitoring">
        Update channel help
      </HelpLink>
      <p>Installed build · {status?.installed || 'Unknown'}</p>
      <div className="dash-controls">
        <label htmlFor="update-channel">Update channel</label>
        <select
          id="update-channel"
          value={choice}
          disabled={busy}
          onChange={e => check(e.target.value as Choice)}
        >
          <option value="auto">Automatic{status ? ' (' + status.default + ')' : ''}</option>
          <option value="main">Main · latest</option>
          <option value="develop">Develop · nightly</option>
          <option value="off">Off</option>
        </select>
        <button type="button" disabled={busy || choice === 'off'} onClick={() => check()}>
          {busy ? 'Checking…' : 'Check now'}
        </button>
      </div>
      <p className="help-text">
        Checks public GitHub builds on the version check schedule or on demand. Switching channels
        only changes notifications. Deployment is manual.
      </p>
      {error && <p role="alert">{error}</p>}
      <div role="status">
        {status && (
          <p>
            {messages[status.state]}{' '}
            {status.run && (
              <a
                href={'https://github.com/JasonBaron/channelvault/actions/runs/' + status.run}
                target="_blank"
                rel="noreferrer"
              >
                {status.channel} · {status.version}
              </a>
            )}
          </p>
        )}
        {status?.checked && <small>Last checked {new Date(status.checked).toLocaleString()}</small>}
      </div>
    </details>
  );
}
