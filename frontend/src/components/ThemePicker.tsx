import { useState } from 'react';
import { ColourConstant, type ColourVariants } from '../api/actions/updateUserConfig';
import { maxPaletteBytes, parsePalette, presets, type Palette } from '../functions/themes';
import usePalette from '../configuration/colours/usePalette';
import './ThemePicker.css';

function PalettePreview({ theme }: { theme: Palette }) {
  return (
    <section
      className="cv-palette-preview"
      aria-label="Theme preview"
      style={{ background: theme.background, color: theme.text, colorScheme: theme.scheme }}
    >
      <span style={{ background: theme.panel }}>
        <strong style={{ color: theme.accent }}>{theme.name}</strong>
        <span>Continue watching</span>
        <span className="cv-palette-track" style={{ background: theme.background }}>
          <i style={{ background: theme.secondary }} />
        </span>
      </span>
      <b style={{ background: theme.button }}>▶ Resume</b>
    </section>
  );
}

export default function ThemePicker({
  selected,
  save,
}: {
  selected: ColourVariants;
  save: (value: ColourVariants) => Promise<void>;
}) {
  const { palette, store } = usePalette();
  const [preview, setPreview] = useState<Palette>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const sample = preview ?? palette ?? presets.get(selected);
  const json = JSON.stringify(sample ?? presets.get('fjord.css'), null, 2);
  async function change(value: ColourVariants) {
    setBusy(true);
    setError('');
    try {
      if (!palette || value !== selected) await save(value);
      if (palette) store(null);
      setPreview(undefined);
    } catch {
      setError('Could not save the theme. Try again.');
    } finally {
      setBusy(false);
    }
  }
  async function read(file: File) {
    setError('');
    setPreview(undefined);
    setBusy(true);
    try {
      if (file.size > maxPaletteBytes) throw Error('Choose a JSON file up to 4 KiB.');
      setPreview(parsePalette(await file.text()));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not read this file.');
    } finally {
      setBusy(false);
    }
  }
  function apply() {
    if (!preview) return;
    try {
      store(preview);
      setPreview(undefined);
      setError('');
    } catch {
      setError('Could not save this theme in browser storage.');
    }
  }
  return (
    <div className="settings-box-wrapper cv-theme">
      <label htmlFor="id_stylesheet">Theme</label>
      <div>
        <section className="cv-theme-tools">
          <select
            name="stylesheet"
            id="id_stylesheet"
            disabled={busy}
            value={palette ? 'imported' : selected}
            onChange={event => void change(event.target.value as ColourVariants)}
          >
            {palette && (
              <option disabled value="imported">
                {palette.name} (this browser)
              </option>
            )}
            {['Midnight', 'Fjord', 'Ember', 'Linen', 'Dark', 'Light', 'Matrix', 'Custom'].map(
              name => (
                <option key={name} value={ColourConstant[name as keyof typeof ColourConstant]}>
                  {name}
                </option>
              ),
            )}
          </select>
          <label className="cv-theme-upload">
            Import theme
            <input
              type="file"
              name="theme-file"
              accept=".json,application/json"
              disabled={busy}
              onChange={event => {
                const file = event.target.files?.[0];
                event.target.value = '';
                if (file) void read(file);
              }}
            />
          </label>
          <a
            download="channelvault-theme.json"
            href={'data:application/json;charset=utf-8,' + encodeURIComponent(json)}
          >
            Download template
          </a>
        </section>
        {sample && <PalettePreview theme={sample} />}
        {preview && (
          <section className="cv-theme-tools">
            <button type="button" disabled={busy} onClick={apply}>
              Apply theme
            </button>
            <button type="button" onClick={() => setPreview(undefined)}>
              Cancel preview
            </button>
          </section>
        )}
        {error && <p role="alert">{error}</p>}
        <small>
          Import a JSON palette up to 4 KiB. Applying replaces the imported theme for this account
          on this browser. Select a built-in theme to remove it.
        </small>
      </div>
    </div>
  );
}
