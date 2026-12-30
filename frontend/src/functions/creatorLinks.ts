type CreatorLink = { label: string; href: string; host: string };

function storeLabel(prefix: string) {
  const text = prefix.trimEnd();
  let end = text.length;
  while (end && ':-–→'.includes(text[end - 1])) end--;
  const label = text.slice(0, end);
  return /\b(?:store|shop|merch(?:andise)?)(?:\s*(?:here|link))?$/i.test(label.trimEnd());
}

function destination(url: URL, prefix: string) {
  const host = url.hostname.replace(/^www\./, '');
  if (host === 'youtube.com') {
    if (/^\/(?:channel\/[^/]+|@[^/]+)\/join\/?$/.test(url.pathname)) return 'Membership';
    if (/^\/(?:channel\/[^/]+|@[^/]+)\/store\/?$/.test(url.pathname)) return 'Store';
    return;
  }
  if (host === 'patreon.com' && url.pathname !== '/') return 'Patreon';
  if (host === 'ko-fi.com' && url.pathname !== '/') return 'Ko-fi';
  if (host === 'buymeacoffee.com' && url.pathname !== '/') return 'Buy Me a Coffee';
  if (
    host.endsWith('.myshopify.com') ||
    host.endsWith('.fourthwall.com') ||
    /^(?:store|shop|merch)\./.test(host) ||
    /^\/(?:store|shop|merch)(?:\/|$)/i.test(url.pathname) ||
    storeLabel(prefix)
  )
    return 'Store';
}

// Only highlight direct HTTPS destinations published in the channel header or description.
// Keep the original query and fragment, including creator referral parameters.
export default function creatorLinks(description?: string | null, published: string[] = []) {
  const links = new Map<string, CreatorLink>();
  for (const line of [...published, ...(description ?? '').split(/\r?\n/)]) {
    for (const match of line.matchAll(/(?:^|[\s(<])(https:\/\/[^\s<>"']+)/gi)) {
      let end = match[1].length;
      while (end && '.,!'.includes(match[1][end - 1])) end--;
      if (match[0].startsWith('(') && match[1][end - 1] === ')') end--;
      const href = match[1].slice(0, end);
      if (href.includes('\\')) continue;
      let url: URL;
      try {
        url = new URL(href);
      } catch {
        continue;
      }
      if (
        url.username ||
        url.password ||
        url.port ||
        !url.hostname.includes('.') ||
        /^[\d.]+$/.test(url.hostname)
      )
        continue;
      const label = destination(url, line.slice(0, match.index));
      if (label) links.set(url.href, { label, href, host: url.hostname.replace(/^www\./, '') });
    }
  }
  return [...links.values()];
}
