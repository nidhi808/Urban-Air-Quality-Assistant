export const TAB_PATHS = {
  '/': 'dashboard',
  '/index.html': 'dashboard',
  '/dashboard': 'dashboard',
  '/routine': 'routine',
  '/indoor': 'indoor',
  '/sustainable': 'sustainable',
  '/impact': 'impact',
  '/chat': 'chat',
  '/community': 'community',
};

export function normalizeRoutePath(pathname) {
  if (!pathname || typeof pathname !== 'string') return '/';
  const withoutQuery = pathname.split('?')[0].split('#')[0];
  const trimmed = withoutQuery.trim().toLowerCase();
  if (!trimmed || trimmed === '/') return '/';
  return trimmed.endsWith('/') ? trimmed.slice(0, -1) : trimmed;
}

export function isKnownRoute(pathname) {
  const norm = normalizeRoutePath(pathname);
  return Object.prototype.hasOwnProperty.call(TAB_PATHS, norm);
}

export function resolveTabFromPath(pathname) {
  const norm = normalizeRoutePath(pathname);
  return TAB_PATHS[norm] || null;
}
