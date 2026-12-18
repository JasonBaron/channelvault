import { useEffect, useState } from 'react';
import loadAppsettingsConfig from '../api/loader/loadAppsettingsConfig';
import updateAppsettingsConfig from '../api/actions/updateAppsettingsConfig';
import {
  initialOptions,
  changeUnit,
  parseOptions,
  recentLimitLabel,
  presets,
  toMbps,
  type Options,
} from '../functions/downloadOptions';
import ServerSpeedTest, { type Sample } from './ServerSpeedTest';
import './DownloadControls.css';

type Props = { saved: Options; onSaved: (values: Options) => void };

export default function DownloadControls({ saved, onSaved }: Props) {
  const [draft, setDraft] = useState<ReturnType<typeof initialOptions> | null>(null);
  const [status, setStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
  const [sample, setSample] = useState<Sample>();
  const [deadline, setDeadline] = useState(0);
  const [remaining, setRemaining] = useState(0);
  useEffect(() => {
    if (!deadline) return;
    const timer = window.setInterval(() => {
      const seconds = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
      setRemaining(seconds);
      if (!seconds) window.clearInterval(timer);
    }, 1000);
    return () => window.clearInterval(timer);
  }, [deadline]);

  const [testing, setTesting] = useState(false);
  const input = draft ?? initialOptions(saved);
  const { values, error, preset } = parseOptions(input);
  const cap = values.limit_speed;
  const saving = status === 'saving';
  const changed = Object.keys(values).some(
    k => values[k as keyof Options] !== saved[k as keyof Options],
  );

  function edit(fields: Partial<typeof input>) {
    setDraft({ ...input, ...fields });
    setStatus('idle');
  }

  async function save() {
    if (testing || saving || !changed || error) return;
    setStatus('saving');
    try {
      const updates = Object.fromEntries(
        Object.entries(values).filter(([k, v]) => saved[k as keyof Options] !== v),
      );
      if (
        'limit_speed' in updates ||
        'limit_percent' in updates ||
        'limit_reference_mbps' in updates
      ) {
        Object.assign(updates, {
          limit_speed: cap,
          limit_percent: values.limit_percent,
          limit_reference_mbps: values.limit_reference_mbps,
        });
      }
      const result = await updateAppsettingsConfig({ downloads: updates });
      if (result.status !== 200 || result.error) throw new Error();
      const check = await loadAppsettingsConfig();
      const actual = check.data?.downloads;
      if (
        check.status !== 200 ||
        !actual ||
        Object.entries(values).some(([k, v]) => actual[k as keyof Options] !== v)
      )
        throw new Error();
      onSaved(values);
      setDraft(null);
      setStatus('saved');
    } catch {
      setStatus('error');
    }
  }

  const recentLabel =
    remaining > 0 && !error ? recentLimitLabel(saved, values, sample?.mbps) : null;
  const actions = (
    <div className="cv-line">
      <button type="button" disabled={!changed || !!error} onClick={save}>
        {saving ? 'Saving…' : (recentLabel ?? 'Save quality and speed')}
      </button>
      {draft && (
        <button
          type="button"
          className="cv-secondary"
          onClick={() => {
            setDraft(null);
            if (!remaining) setSample(undefined);
            setStatus('idle');
          }}
        >
          Cancel
        </button>
      )}
      <span role="status">{status === 'saved' && 'Saved and verified.'}</span>
    </div>
  );

  return (
    <fieldset className="cv-download" disabled={saving || testing}>
      <div className="cv-fields">
        <div id="format">
          <label htmlFor="cv-quality">Download format</label>
          <select
            id="cv-quality"
            value={input.preset}
            onChange={e => edit({ preset: e.target.value })}
          >
            {presets.map(p => (
              <option key={p.name}>{p.name}</option>
            ))}
            <option>Custom</option>
          </select>
          {preset ? (
            <>
              <p>{preset.hint}</p>
              {saved.format_sort && <p>Saving a preset clears the custom sort order.</p>}
              {preset.format && (
                <details>
                  <summary>View yt-dlp format</summary>
                  <code>{preset.format}</code>
                </details>
              )}
            </>
          ) : (
            <>
              <label htmlFor="cv-expression">Format (yt-dlp -f)</label>
              <input
                id="cv-expression"
                placeholder="Default"
                value={input.format}
                onChange={e => edit({ format: e.target.value })}
              />
              <label htmlFor="cv-sort">Sort order (yt-dlp -S)</label>
              <input
                id="cv-sort"
                placeholder="Default"
                value={input.sort}
                onChange={e => edit({ sort: e.target.value })}
              />
              <p>
                Leave either field blank to use its default. See the{' '}
                <a
                  href="https://github.com/yt-dlp/yt-dlp#format-selection"
                  target="_blank"
                  rel="noreferrer"
                >
                  yt-dlp format guide
                </a>
                .
              </p>
            </>
          )}
          <p>Channel overrides take priority.</p>
        </div>
        <div>
          <label htmlFor="cv-limit">Download limit</label>
          <div className="cv-line">
            <input
              id="cv-limit"
              inputMode="decimal"
              placeholder={input.unit === '%' ? '10' : 'Unlimited'}
              value={input.limit}
              onChange={e =>
                edit({
                  limit: e.target.value,
                  typed: true,
                  reference:
                    remaining && input.unit === '%' && sample ? sample.mbps : input.reference,
                })
              }
            />
            <select
              aria-label="Speed unit"
              value={input.unit}
              onChange={e =>
                edit(
                  changeUnit(
                    { ...input, reference: sample?.mbps ?? input.reference },
                    e.target.value,
                  ),
                )
              }
            >
              <option>Mbps</option>
              <option>KiB/s</option>
              <option>%</option>
            </select>
          </div>
          <div role="status">
            {input.unit === '%' && input.reference !== null && (
              <p>
                Based on {input.reference.toLocaleString()} Mbps
                {sample?.mbps === input.reference ? ' measured' : ' saved'}.
                {!remaining && ' Retest to update the estimate.'}
              </p>
            )}
            {cap !== null && Number.isSafeInteger(cap) && cap > 0 ? (
              <p>
                {cap.toLocaleString()} KiB/s ·{' '}
                {toMbps(cap).toLocaleString(undefined, { maximumFractionDigits: 3 })} Mbps
              </p>
            ) : (
              input.unit !== '%' && <p>Leave blank for unlimited speed.</p>
            )}
          </div>
          {error && <p role="alert">{error}</p>}
          <label htmlFor="cv-threshold">Retry threshold (KiB/s)</label>
          <input
            id="cv-threshold"
            inputMode="numeric"
            placeholder="Off"
            value={input.threshold}
            onChange={e => edit({ threshold: e.target.value })}
          />
          <p>yt-dlp retries when speed stays below this rate. Leave blank to turn it off.</p>
          <ServerSpeedTest
            result={sample}
            remaining={remaining}
            saveAction={recentLabel ? actions : null}
            running={testing}
            setRunning={setTesting}
            onResult={result => {
              setSample(result);
              setDeadline(Date.now() + 60_000);
              setRemaining(60);
              if (input.unit === '%') edit({ reference: result.mbps });
            }}
          />
        </div>
      </div>
      {!recentLabel && actions}
      {status === 'error' && (
        <p role="alert">
          Couldn’t verify the save. Your edits are still here. Check the server and try again.
        </p>
      )}
    </fieldset>
  );
}
