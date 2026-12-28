export const sidebarGroups = {
  Browse: ['Overview', 'Channels', 'Playlists', 'Library', 'Search'],
  Manage: ['Downloads', 'Jobs', 'Processing', 'SettingsUser'],
} as const;
export type Section = keyof typeof sidebarGroups;
export type SidebarId = (typeof sidebarGroups)[Section][number];
export type SidebarOrder = Record<Section, SidebarId[]>;

export function sidebarOrder(saved?: unknown): SidebarOrder {
  function section(group: Section) {
    const defaults: readonly SidebarId[] = sidebarGroups[group];
    const items = (saved as Partial<SidebarOrder> | null)?.[group];
    const known = Array.isArray(items) ? items.filter(id => defaults.includes(id)) : [];
    return [...new Set([...known, ...defaults])];
  }
  return { Browse: section('Browse'), Manage: section('Manage') };
}

export function moveLink(order: SidebarOrder, group: Section, index: number, delta: -1 | 1) {
  const ids = [...order[group]];
  const to = index + delta;
  if (!ids[index] || !ids[to]) return order;
  [ids[index], ids[to]] = [ids[to], ids[index]];
  return { ...order, [group]: ids };
}

export const sidebarItems = {
  Overview: { label: 'Overview', icon: 'grid' },
  Channels: { label: 'Channels', icon: 'channels' },
  Playlists: { label: 'Playlists', icon: 'playlists' },
  Library: { label: 'Library', icon: 'library' },
  Search: { label: 'Search', icon: 'search' },
  Downloads: { label: 'Downloads', icon: 'downloads' },
  Jobs: { label: 'Jobs', icon: 'list' },
  Processing: { label: 'Media processing', icon: 'processing' },
  SettingsUser: { label: 'Settings', icon: 'settings' },
} as const;
