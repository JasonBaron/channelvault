import { useState } from 'react';
import { channelPresets } from '../functions/downloadOptions';
import { useAppSettingsStore } from '../stores/AppSettingsStore';

const formats = [
  ...channelPresets,
  {
    name: 'Up to 720p',
    format: 'bv[height<=720]+ba/b[height<=720]',
    hint: 'Limit video height to 720 pixels.',
  },
];

type Props = {
  value: string;
  change: (format: string) => void;
  fallback?: string | null;
  clearFallback?: () => void;
  source?: string;
};

export default function ChannelFormat({ value, change, fallback, clearFallback, source }: Props) {
  const global = useAppSettingsStore(s => s.appSettingsConfig.downloads?.format);
  const [manual, setManual] = useState(false);
  const preset = formats.find(f => (f.format ?? '') === value);
  const effective = value || fallback || global;
  const hint = effective && formats.find(f => f.format === effective)?.hint;
  return (
    <>
      <label>
        Quality and audio
        <select
          value={manual || !preset ? 'custom' : value}
          onChange={e => {
            const v = e.target.value;
            setManual(v === 'custom');
            if (v !== 'custom') change(v);
          }}
        >
          {formats.map(f => (
            <option key={f.name} value={f.format ?? ''}>
              {f.format === null
                ? source
                  ? fallback
                    ? 'Use saved channel format'
                    : 'Use application settings'
                  : 'Use channel or application settings'
                : f.name}
            </option>
          ))}
          <option value="custom">Custom</option>
        </select>
      </label>
      {(manual || !preset) && (
        <label>
          Custom yt-dlp format
          <input
            type="text"
            value={value}
            maxLength={1024}
            onChange={e => change(e.target.value)}
          />
        </label>
      )}
      {source && (
        <p>
          Format for new downloads ·{' '}
          {value ? source : fallback ? 'Saved channel format' : 'Application settings'} ·{' '}
          <code>{effective || 'yt-dlp default'}</code>
        </p>
      )}
      {hint && <p>{hint}</p>}
      {value && <p>Applies to re-downloads too. Audio only can replace a video on re-download.</p>}
      {fallback && (
        <div>
          <p>
            Saved channel format · <code>{fallback}</code>. Used when the quality rule is blank.
          </p>
          <button type="button" onClick={clearFallback}>
            Clear saved channel format
          </button>
        </div>
      )}
    </>
  );
}
