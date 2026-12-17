import { useEffect, useRef, type ReactNode } from 'react';
import '../pages/LibraryTools.css';

export default function ConfirmAction({
  title,
  children,
  label,
  busy,
  onCancel,
  onConfirm,
}: {
  title: string;
  children: ReactNode;
  label: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const dialog = ref.current!;
    dialog.showModal();
    return () => dialog.close();
  }, []);
  return (
    <dialog
      aria-label={title}
      className="cv-confirm"
      ref={ref}
      onCancel={e => {
        e.preventDefault();
        if (!busy) onCancel();
      }}
    >
      <h2>{title}</h2>
      {children}
      <div className="cv-actions">
        <button type="button" disabled={busy} onClick={onCancel}>
          Cancel
        </button>
        <button type="button" className="cv-danger" disabled={busy} onClick={onConfirm}>
          {busy ? 'Working…' : label}
        </button>
      </div>
    </dialog>
  );
}
