import { useState } from 'react';
import loadAppsettingsConfig from '../api/loader/loadAppsettingsConfig';
import updateAppsettingsConfig from '../api/actions/updateAppsettingsConfig';
import {
  initialOptions,
  limitText,
  parseOptions,
  presets,
  toMbps,
  type Options,
} from '../functions/downloadOptions';
import ServerSpeedTest from './ServerSpeedTest';
import './DownloadControls.css';

type Props = { saved: Options; onSaved: (values: Options) => void };

export default function DownloadControls({ saved, onSaved }: Props) {
  const [draft, setDraft] = useState<ReturnType<typeof initialOptions> | null>(null);
  const [status, setStatus] = useState<'idle' | 'saving' | 'saved' | 'error'>('idle');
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
    if (saving || !changed || error) return;
    setStatus('saving');
    try {
      const updates = Object.fromEntries(
        Object.entries(values).filter(([k, v]) => saved[k as keyof Options] !== v),
      );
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

  return (
    <fieldset className="cv-download" disabled={saving}>
      <div className="cv-fields">
        <div id="format">
          <label htmlFor="cv-quality">Video quality</label>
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
              placeholder="Unlimited"
              value={input.limit}
              onChange={e => edit({ limit: e.target.value })}
            />
            <select
              aria-label="Speed unit"
              value={input.unit}
              onChange={e =>
                edit({
                  unit: e.target.value,
                  limit:
                    cap === null
                      ? ''
                      : Number.isSafeInteger(cap) && cap > 0
                        ? limitText(cap, e.target.value)
                        : input.limit,
                })
              }
            >
              <option>Mbps</option>
              <option>KiB/s</option>
            </select>
          </div>
          <p>
            {cap !== null && Number.isSafeInteger(cap) && cap > 0
              ? cap.toLocaleString() +
                ' KiB/s · ' +
                toMbps(cap).toLocaleString(undefined, { maximumFractionDigits: 3 }) +
                ' Mbps'
              : 'Leave blank for unlimited speed.'}
          </p>
          <label htmlFor="cv-threshold">Retry threshold (KiB/s)</label>
          <input
            id="cv-threshold"
            inputMode="numeric"
            placeholder="Off"
            value={input.threshold}
            onChange={e => edit({ threshold: e.target.value })}
          />
          <p>yt-dlp retries when speed stays below this rate. Leave blank to turn it off.</p>
          {error && <p role="alert">{error}</p>}
          <ServerSpeedTest
            cap={error ? null : cap}
            onApply={kib => edit({ limit: limitText(kib, input.unit) })}
          />
        </div>
      </div>
      <div className="cv-line">
        <button type="button" disabled={!changed || !!error} onClick={save}>
          {saving ? 'Saving…' : 'Save quality and speed'}
        </button>
        {draft && (
          <button
            type="button"
            className="cv-secondary"
            onClick={() => {
              setDraft(null);
              setStatus('idle');
            }}
          >
            Cancel
          </button>
        )}
        <span role="status">{status === 'saved' && 'Saved and verified.'}</span>
      </div>
      {status === 'error' && (
        <p role="alert">
          Couldn’t verify the save. Your edits are still here. Check the server and try again.
        </p>
      )}
    </fieldset>
  );
}
