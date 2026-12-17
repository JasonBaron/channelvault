import { useState } from 'react';
import APIClient from '../functions/APIClient';
import { percentageLimit, toMbps } from '../functions/downloadOptions';

type Sample = { mbps: number; samples_mbps: number[]; seconds: number; bytes_measured: number };
type Props = { cap: number | null; onApply: (kib: number) => void };

const display = (n: number) => n.toLocaleString(undefined, { maximumFractionDigits: 3 });

export default function ServerSpeedTest({ cap, onApply }: Props) {
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<Sample>();
  const [error, setError] = useState('');
  const [percent, setPercent] = useState('10');
  const suggested = result ? percentageLimit(result.mbps, percent) : null;

  async function run() {
    if (running) return;
    setRunning(true);
    setResult(undefined);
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
        setResult(data);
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
          <>
            <p>
              <strong>{display(result.mbps)} Mbps median</strong>
              <br />
              {result.samples_mbps.map(display).join(' · ')} Mbps
            </p>
            {cap !== null && (
              <p>
                Current entry uses about{' '}
                {((100 * toMbps(cap)) / result.mbps).toLocaleString(undefined, {
                  maximumFractionDigits: 1,
                })}
                % of the median.
              </p>
            )}
          </>
        )}
        {error && <p>{error}</p>}
      </div>
      {result && (
        <>
          <label htmlFor="cv-percent">Share of measured speed (%)</label>
          <div className="cv-line">
            <input
              id="cv-percent"
              type="text"
              inputMode="decimal"
              value={percent}
              aria-invalid={suggested === null}
              onChange={e => setPercent(e.target.value)}
            />
            <button
              type="button"
              disabled={suggested === null || suggested === cap}
              onClick={() => {
                if (suggested !== null) onApply(suggested);
              }}
            >
              Use limit
            </button>
          </div>
          <p aria-live="polite">
            {suggested === null
              ? 'Enter a percentage above 0 and up to 100 that gives at least 1 KiB/s.'
              : display(toMbps(suggested)) + ' Mbps · ' + display(suggested) + ' KiB/s'}
          </p>
          <p>
            Use limit fills in a fixed cap. Save quality and speed to keep it. Later tests won’t
            change it automatically.
          </p>
        </>
      )}
    </div>
  );
}
