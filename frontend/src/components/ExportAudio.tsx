import { useState } from 'react';
import { loadAudio } from '../api/actions/loadAudio';
import './MediaTools.css';
import VaultIcon from './VaultIcon';

export default function ExportAudio({ id, title }: { id: string; title: string }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  async function extract() {
    if (busy) return;
    setBusy(true);
    setMessage('');
    try {
      const { data, extension } = await loadAudio(id);
      const link = document.createElement('a');
      link.href = URL.createObjectURL(data);
      link.download =
        (title.replace(/[\\/:*?"<>|]/g, '_').slice(0, 90) || 'Audio') +
        ' [' +
        id +
        '].' +
        extension;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(link.href), 60000);
      setMessage('Download requested. The original file is unchanged.');
    } catch (error) {
      setMessage(error instanceof Error ? error.message : 'Audio export interrupted. Try again.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="cv-export">
      <button
        className="cv-video-action"
        type="button"
        onClick={extract}
        disabled={busy}
        aria-label={busy ? 'Preparing audio' : 'Download audio'}
        title="Download audio · Copy the first track to M4A or Opus, up to 256 MiB"
      >
        <VaultIcon name="audio" />
        <span>{busy ? 'Preparing audio…' : 'Download audio'}</span>
      </button>
      {message && <small role="status">{message}</small>}
    </div>
  );
}
