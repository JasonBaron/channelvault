import { create } from 'zustand';

// Keep server response bodies, tokens and URLs out of shared feedback.
export const useNotice = create<string>(() => '');
function failure(message: string) {
  return (error: unknown) => {
    if (error instanceof DOMException && error.name === 'AbortError') return;
    useNotice.setState(message);
  };
}
export const loadFailed = failure('Some information could not load. Refresh this page to retry.');
export const saveFailed = failure(
  'Could not confirm the settings change. Check the value before retrying.',
);
export const castFailed = failure('Could not save casting progress.');
