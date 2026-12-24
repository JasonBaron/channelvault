import page from './index.html?url&no-inline';

export const supportUrl = page + (page.includes('?') ? '&' : '?') + 'project=channelvault#support';
