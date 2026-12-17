import { useState } from 'react';
import loadAppsettingsConfig from '../api/loader/loadAppsettingsConfig';
import updateAppsettingsConfig from '../api/actions/updateAppsettingsConfig';
import { retentionDays } from '../functions/libraryActions';
import ConfirmAction from './ConfirmAction';

export default function WatchedCleanup({
  saved,
  onSaved,
}: {
  saved: number | null;
  onSaved: (n: number | null) => void;
}) {
  const [enabled, setEnabled] = useState(!!saved);
  const [days, setDays] = useState(saved ? String(saved) : '');
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const [success, setSuccess] = useState(false);
  const value = enabled ? retentionDays(days) : null;
  const dirty = enabled !== !!saved || (enabled && value !== saved);
  const reset = () => {
    setEnabled(!!saved);
    setDays(saved ? String(saved) : '');
    setError(false);
    setSuccess(false);
  };
  const save = async () => {
    if (busy || !dirty || (enabled && (!value || !review))) return;
    setBusy(true);
    setError(false);
    try {
      const result = await updateAppsettingsConfig({ downloads: { autodelete_days: value } });
      if (result.status !== 200 || result.error) throw Error();
      const verified = await loadAppsettingsConfig();
      if (verified.status !== 200 || verified.data?.downloads.autodelete_days !== value)
        throw Error();
      onSaved(value);
      setSuccess(true);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
      setReview(false);
    }
  };
  return (
    <section className="cv-cleanup">
      <div className="cv-actions">
        <strong>Automatically delete watched videos</strong>
        <button
          type="button"
          className="cv-switch"
          role="switch"
          aria-label="Automatically delete watched videos"
          aria-checked={enabled}
          disabled={busy}
          onClick={() => {
            setEnabled(!enabled);
            setError(false);
            setSuccess(false);
          }}
        >
          {enabled ? 'On' : 'Off'}
          <span />
        </button>
      </div>
      {enabled ? (
        <>
          <label>
            Delete{' '}
            <input
              aria-label="Days after watching"
              type="number"
              min={1}
              step={1}
              required
              disabled={busy}
              value={days}
              onChange={e => {
                setDays(e.target.value);
                setError(false);
                setSuccess(false);
              }}
            />{' '}
            days after watching
          </label>
          {value === null && <p>Enter a positive whole number of days.</p>}
          <p className="cv-warning">
            This permanently removes files for everyone, including older videos that already
            qualify.
          </p>
        </>
      ) : (
        <p>Keep watched videos by default.</p>
      )}
      <p>Individual channel rules still apply.</p>
      {dirty && (
        <div className="cv-actions">
          <button
            type="button"
            disabled={busy || (enabled && !value)}
            onClick={() => (enabled ? setReview(true) : void save())}
          >
            {busy ? 'Saving…' : enabled ? 'Review changes' : 'Save changes'}
          </button>
          <button type="button" disabled={busy} onClick={reset}>
            Cancel
          </button>
        </div>
      )}
      {review && (
        <ConfirmAction
          title="Enable automatic deletion?"
          label="Confirm and save"
          busy={busy}
          onCancel={() => setReview(false)}
          onConfirm={save}
        >
          <p>
            Videos watched at least {value} days ago can be permanently deleted on the next cleanup.
            This affects everyone using this library.
          </p>
        </ConfirmAction>
      )}
      {error && <p role="alert">Could not verify this change. Reload settings before retrying.</p>}
      {success && !dirty && <p role="status">Cleanup settings saved.</p>}
    </section>
  );
}
