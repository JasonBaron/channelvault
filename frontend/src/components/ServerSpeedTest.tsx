import { useState } from 'react';
import APIClient from '../functions/APIClient';
import { toMbps } from '../functions/downloadOptions';

type Sample = { mbps: number; seconds: number; bytes_measured: number };

export default function ServerSpeedTest({ cap }: { cap: number | null }) {
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<Sample>();
  const [error, setError] = useState('');

  async function run() {
    if (running) return;
    setRunning(true);
    setResult(undefined);
    setError('');
    try {
      const { data, status } = await APIClient<Sample>('/api/appsettings/speed-test/', {
        method: 'POST',
        signal: AbortSignal.timeout(20000),
      });
      if (status === 429) setError('Wait one minute between server tests.');
      else if (status === 200 && data && Number.isFinite(data.mbps) && data.mbps > 0)
        setResult(data);
      else throw new Error();
    } catch {
      setError('Couldn’t measure server speed. You can still set a limit manually.');
    } finally {
      setRunning(false);
    }
  }

  return (
    <div>
      <button type="button" className="cv-secondary" disabled={running} onClick={run}>
        {running ? 'Testing…' : 'Test server speed'}
      </button>
      <p>
        Downloads up to 25 MB from Cloudflare without applying your limit. YouTube speeds may
        differ.
      </p>
      <div role="status">
        {result && (
          <p>
            <strong>{result.mbps.toLocaleString()} Mbps</strong> ·{' '}
            {(result.bytes_measured / 1e6).toLocaleString(undefined, { maximumFractionDigits: 2 })}{' '}
            MB in {result.seconds.toLocaleString(undefined, { maximumFractionDigits: 4 })} s.
            {cap !== null &&
              (toMbps(cap) > result.mbps
                ? ' Your limit exceeds this sample.'
                : ' Your limit is ' +
                  ((100 * toMbps(cap)) / result.mbps).toLocaleString(undefined, {
                    maximumFractionDigits: 1,
                  }) +
                  '% of this sample.')}
          </p>
        )}
        {error && <p>{error}</p>}
      </div>
    </div>
  );
}
