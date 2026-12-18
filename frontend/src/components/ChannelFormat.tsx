import { useState } from 'react';
import updateChannelOverwrites from '../api/actions/updateChannelOverwrite';
import loadChannelById from '../api/loader/loadChannelById';
import { channelPresets, channelChoice } from '../functions/downloadOptions';
import './MediaTools.css';

type Props = { channelId: string; saved: string | null; onSaved: () => void };

export default function ChannelFormat({ channelId, saved, onSaved }: Props) {
  const [choice, setChoice] = useState<string>(channelChoice(saved));
  const [custom, setCustom] = useState(saved ?? '');
  const [state, setState] = useState<'idle' | 'busy' | 'saved' | 'error'>('idle');
  const preset = channelPresets.find(p => p.name === choice);
  const value = preset ? preset.format : custom.trim();
  const busy = state === 'busy';
  const changed = value !== saved && state !== 'saved';
  async function save() {
    if (busy || !changed || value === '') return;
    setState('busy');
    try {
      const response = await updateChannelOverwrites(channelId, 'download_format', value);
      if (response.status !== 200 || response.error) throw new Error();
      const read = await loadChannelById(channelId);
      if (
        read.status !== 200 ||
        read.data?.channel_id !== channelId ||
        (read.data.channel_overwrites?.download_format ?? null) !== value
      )
        throw new Error();
      setState('saved');
      onSaved();
    } catch {
      setState('error');
    }
  }
  return (
    <fieldset className="cv-channel-format" disabled={busy}>
      <legend>Channel downloads</legend>
      <label htmlFor="channel-format">Quality and audio</label>
      <select
        id="channel-format"
        value={choice}
        onChange={e => {
          setChoice(e.target.value);
          setState('idle');
        }}
      >
        {channelPresets.map(p => (
          <option key={p.name}>{p.name}</option>
        ))}
        <option>Custom</option>
      </select>
      {preset ? (
        <p>{preset.hint}</p>
      ) : (
        <label>
          Custom yt-dlp format
          <input
            value={custom}
            onChange={e => {
              setCustom(e.target.value);
              setState('idle');
            }}
          />
        </label>
      )}
      <small>
        Applies to future downloads, including re-downloads. Saving leaves existing files alone.
      </small>
      {changed && (
        <div className="button-box">
          <button type="button" disabled={value === ''} onClick={save}>
            {busy ? 'Saving…' : 'Save channel format'}
          </button>
          <button
            type="button"
            onClick={() => {
              setChoice(channelChoice(saved));
              setCustom(saved ?? '');
              setState('idle');
            }}
          >
            Cancel
          </button>
        </div>
      )}
      {state === 'saved' && <p role="status">Channel format verified.</p>}
      {state === 'error' && (
        <p role="alert">Couldn’t verify this change. Reload before trying again.</p>
      )}
    </fieldset>
  );
}
