const MUTATING_METHODS = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);

let inMemoryCsrfToken = '';

export function setInMemoryCsrfToken(token) {
  inMemoryCsrfToken = typeof token === 'string' ? token : '';
}

export function getInMemoryCsrfToken() {
  return inMemoryCsrfToken;
}

export function buildAuthRequestOptions(options = {}, csrfTokenOverride = null) {
  const method = (options.method || 'GET').toUpperCase();
  const headers = {
    'Content-Type': 'application/json',
    ...(options.headers || {}),
  };
  const effectiveCsrf = csrfTokenOverride != null ? csrfTokenOverride : inMemoryCsrfToken;
  if (MUTATING_METHODS.has(method) && effectiveCsrf) {
    headers['X-CSRF-Token'] = effectiveCsrf;
  }
  return {
    ...options,
    method,
    credentials: 'include',
    headers,
  };
}

export function validateCredentialsInput({ mode, email, password }) {
  const cleanedEmail = (email || '').trim().toLowerCase();
  if (!cleanedEmail || !cleanedEmail.includes('@') || cleanedEmail.includes(' ')) {
    return 'Enter a valid email address.';
  }
  if (mode === 'register') {
    if (!password || password.length < 12) {
      return 'Password must be at least 12 characters long.';
    }
  } else if (!password) {
    return 'Enter your password.';
  }
  return null;
}
