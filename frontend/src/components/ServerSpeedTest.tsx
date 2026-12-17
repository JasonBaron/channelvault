import { useState } from 'react';
import APIClient from '../functions/APIClient';

export type Sample = {
  mbps: number;
  samples_mbps: number[];
  seconds: number;
  bytes_measured: number;
};
type Props = {
  result?: Sample;
  onResult: (sample: Sample) => void;
  running: boolean;
  setRunning: (running: boolean) => void;
};

const display = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 3 });

export default function ServerSpeedTest({ result, onResult, running, setRunning }: Props) {
  const [error, setError] = useState('');

  async function run() {
    if (running) return;
    setRunning(true);

    setError('');
    try {
      const { data, status } = await APIClient<Sample>('/api/appsettings/speed-test/', {
        method: 'POST',
        signal: AbortSignal.timeout(30000),
      });
      if (status === 429) setError('Wait one minute between server tests.');
      else if (
        status === 200 &&
        data &&
        Number.isFinite(data.mbps) &&
        data.mbps > 0 &&
        data.samples_mbps?.length === 3 &&
        data.samples_mbps.every(n => Number.isFinite(n) && n > 0)
      )
        onResult(data);
      else throw new Error();
    } catch {
      setError('Couldn’t finish all three samples. You can still set a limit manually.');
    } finally {
      setRunning(false);
    }
  }

  return (
    <div>
      <button type="button" className="cv-secondary" disabled={running} onClick={run}>
        {running ? 'Testing 3 samples…' : 'Test server speed'}
      </button>
      <p>
        Three downloads from Cloudflare use up to 300 MB and bypass your download limit. YouTube
        speeds may differ.
      </p>
      <div role="status">
        {result && (
          <p>
            <strong>{display(result.mbps)} Mbps median</strong>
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
