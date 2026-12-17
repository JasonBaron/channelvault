// Keep the fork build separate from Tube Archivist's API and migration version.
export const channelVaultBuild = import.meta.env.VITE_CHANNELVAULT_BUILD || 'local';
