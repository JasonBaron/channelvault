import { useState } from 'react';
import getApiUrl from '../configuration/getApiUrl';
import getFetchCredentials from '../configuration/getFetchCredentials';
import getCookie from '../functions/getCookie';
import './MediaTools.css';

export default function ExportAudio({ id, title }: { id: string; title: string }) {
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState('');
  async function extract() {
    if (busy) return;
    setBusy(true);
    setMessage('');
    try {
      const token = getCookie('csrftoken');
      const response = await fetch(
        getApiUrl() + '/api/video/' + encodeURIComponent(id) + '/audio/',
        {
          method: 'POST',
          credentials: getFetchCredentials(),
          headers: token ? { 'X-CSRFToken': token } : {},
        },
      );
      const type = response.headers.get('Content-Type')?.split(';')[0];
      const extension = type === 'audio/ogg' ? 'opus' : type === 'audio/mp4' ? 'm4a' : null;
      if (!response.ok || !extension) {
        const details = type === 'application/json' ? await response.json() : null;
        setMessage(
          typeof details?.error === 'string'
            ? details.error
            : 'Couldn’t export audio. Check your session and retry.',
        );
        return;
      }
      const data = await response.blob();
      if (!data.size) throw new Error();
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
    } catch {
      setMessage('Audio export interrupted. Try again.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <div className="cv-export">
      <button type="button" onClick={extract} disabled={busy}>
        {busy ? 'Preparing audio…' : 'Download audio'}
      </button>
      <small role="status">
        {message || 'Copy the first audio track to M4A or Opus. Up to 256 MiB.'}
      </small>
    </div>
  );
}
