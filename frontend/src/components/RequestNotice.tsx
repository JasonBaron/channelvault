import { useNotice } from '../stores/RequestNotice';

export default function RequestNotice() {
  const message = useNotice();
  return message ? (
    <div role="alert" className="boxed-content cv-request-notice">
      <span>{message}</span>
      <button type="button" onClick={() => useNotice.setState('')}>
        Dismiss
      </button>
    </div>
  ) : null;
}
