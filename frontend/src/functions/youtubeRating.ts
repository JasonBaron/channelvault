import type { Rating } from '../api/loader/loadVideoById';

export const validClientId = (value: string) =>
  /^\d+-[a-zA-Z0-9_-]+\.apps\.googleusercontent\.com$/.test(value);
type TokenClient = {
  initTokenClient(options: {
    client_id: string;
    scope: string;
    include_granted_scopes: boolean;
    callback: (response: { access_token?: string }) => void;
    error_callback: () => void;
  }): { requestAccessToken: () => void };
};

function identity() {
  return (window as Window & { google?: { accounts?: { oauth2?: TokenClient } } }).google?.accounts
    ?.oauth2;
}

// Load only after the user opens the optional YouTube dialog.
let script: Promise<void> | undefined;
export function loadIdentity() {
  if (identity()) return Promise.resolve();
  if (!script)
    script = new Promise<void>((resolve, reject) => {
      const tag = document.createElement('script');
      tag.src = 'https://accounts.google.com/gsi/client';
      tag.onload = () =>
        identity() ? resolve() : reject(new Error('Google Identity unavailable'));
      tag.onerror = () => reject(new Error('Google Identity failed to load'));
      document.head.appendChild(tag);
    }).catch(error => {
      script = undefined;
      throw error;
    });
  return script;
}

// Request authorization for one explicit action. Never persist or log tokens.
export function sendRating(client: string, id: string, rating: Rating) {
  return new Promise<void>((resolve, reject) => {
    const google = identity();
    if (
      !google ||
      !validClientId(client) ||
      localStorage.getItem('channelvault.youtubeClient') !== client
    )
      return reject(new Error('YouTube ratings are disabled'));
    google
      .initTokenClient({
        client_id: client,
        scope: 'https://www.googleapis.com/auth/youtube.force-ssl',
        include_granted_scopes: false,
        error_callback: () => reject(new Error('Authorization cancelled')),
        callback: ({ access_token }) => {
          if (!access_token) return reject(new Error('Authorization unavailable'));
          void fetch(
            'https://youtube.googleapis.com/youtube/v3/videos/rate?' +
              new URLSearchParams({ id, rating }),
            {
              method: 'POST',
              credentials: 'omit',
              redirect: 'error',
              headers: { Authorization: 'Bearer ' + access_token },
            },
          )
            .then(response =>
              response.status === 204 ? resolve() : reject(new Error('Rating was not accepted')),
            )
            .catch(reject);
        },
      })
      .requestAccessToken();
  });
}
