import { useEffect } from 'react';
import getCookie from './getCookie';
import getApiUrl from '../configuration/getApiUrl';
import getFetchCredentials from '../configuration/getFetchCredentials';
import { navigationSamples, observe, sampleUrl, type Sample, type Switches } from './performance';

export const changed = 'channelvault:monitoring-changed';

function submit(sample: Sample) {
  // A telemetry failure must never log a viewer out or interfere with playback.
  void fetch(getApiUrl() + sampleUrl, {
    method: 'POST',
    credentials: getFetchCredentials(),
    referrerPolicy: 'no-referrer',
    headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCookie('csrftoken') || '' },
    body: JSON.stringify(sample),
  }).catch(() => undefined);
}

export function usePerformance() {
  useEffect(() => {
    let pending: AbortController | undefined;
    let listeners: AbortController | undefined;
    let active: Switches | undefined;
    let measured = false;
    function navigation() {
      if (measured || !active?.browser) return;
      const entry = performance.getEntriesByType('navigation')[0] as
        | PerformanceNavigationTiming
        | undefined;
      if (!entry?.loadEventEnd) return;
      measured = true;
      navigationSamples(entry).forEach(submit);
    }
    async function refresh() {
      pending?.abort();
      const request = new AbortController();
      pending = request;
      let next: Switches = { browser: false, player: false };
      try {
        const response = await fetch(getApiUrl() + sampleUrl, {
          credentials: getFetchCredentials(),
          cache: 'no-store',
          referrerPolicy: 'no-referrer',
          signal: request.signal,
        });
        if (response.ok) {
          const state = await response.json();
          next = { browser: state.browser === true, player: state.player === true };
        }
      } catch {
        // Fail closed when offline or signed out.
      }
      if (
        request.signal.aborted ||
        (active?.browser === next.browser && active.player === next.player)
      )
        return;
      listeners?.abort();
      listeners = new AbortController();
      active = next;
      observe(next, submit, listeners.signal);
      navigation();
    }
    const afterLoad = () => window.setTimeout(navigation, 0);
    window.addEventListener('load', afterLoad);
    window.addEventListener(changed, refresh);
    const timer = window.setInterval(refresh, 60000);
    void refresh();
    return () => {
      active = undefined;
      window.clearInterval(timer);
      window.removeEventListener(changed, refresh);
      window.removeEventListener('load', afterLoad);
      pending?.abort();
      listeners?.abort();
    };
  }, []);
}
