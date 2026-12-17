import { type ReactNode, useState } from 'react';
import APIClient from '../functions/APIClient';

export type Sample = {
  mbps: number;
  samples_mbps: number[];
  seconds: number;
  bytes_measured: number;
};
type Props = {
  result?: Sample;
  remaining: number;
  saveAction: ReactNode;
  onResult: (sample: Sample) => void;
  running: boolean;
  setRunning: (running: boolean) => void;
};

const display = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 3 });

export default function ServerSpeedTest({
  result,
  onResult,
  running,
  setRunning,
  remaining,
  saveAction,
}: Props) {
  const [error, setError] = useState('');

  async function run() {
    if (running || remaining) return;
    setRunning(true);

    setError('');
    try {
      const {
        data,
        status,
        error: failure,
      } = await APIClient<Sample>('/api/appsettings/speed-test/', {
        method: 'POST',
        signal: AbortSignal.timeout(30000),
      });
      if (status === 429) setError('Wait one minute between server tests.');
      else if (
        status === 200 &&
        data &&
        Number.isFinite(data.mbps) &&
        data.mbps > 0 &&
        data.samples_mbps?.length === 2 &&
        data.samples_mbps.every(n => Number.isFinite(n) && n > 0)
      )
        onResult(data);
      else if (
        status === 502 &&
        typeof failure?.error === 'string' &&
        failure.error.startsWith('Sample ')
      ) {
        setError(failure.error + ' Wait one minute before retrying.');
      } else if (status === 200) {
        setError('The server returned an invalid speed test result.');
      } else {
        setError('Speed test request failed (HTTP ' + status + '). Check the server logs.');
      }
    } catch (cause) {
      setError(
        cause instanceof Error && cause.name === 'TimeoutError'
          ? 'The browser waited 30 seconds for the speed test. Check the server logs.'
          : 'Couldn’t get a speed test response. Check your connection to ChannelVault.',
      );
    } finally {
      setRunning(false);
    }
  }

  return (
    <div>
      {remaining > 0 ? (
        <>
          {saveAction}
          <p>Next speed test available in {remaining}s.</p>
        </>
      ) : (
        <>
          <button type="button" className="cv-secondary" disabled={running} onClick={run}>
            {running ? 'Testing 2 samples…' : 'Test server speed'}
          </button>
          <p>
            Two 25 MB downloads from Cloudflare bypass your limit (50 MB total). YouTube speeds may
            differ.
          </p>
        </>
      )}
      <div role="status">
        {result && (
          <p>
            <strong>{display(result.mbps)} Mbps average</strong>
            <br />
            {result.samples_mbps.map(display).join(' · ')} Mbps
          </p>
        )}
        {error && (
          <p role="alert">
            {error} {result && 'Previous result retained.'}
          </p>
        )}
      </div>
    </div>
  );
}
