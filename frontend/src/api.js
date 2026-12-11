import {
  buildAuthRequestOptions,
  setInMemoryCsrfToken,
} from './utils/authSession';

const BASE_URL = import.meta.env.VITE_API_BASE_URL || '';

let unauthorizedHandler = null;

export function setCsrfToken(token) {
  setInMemoryCsrfToken(token);
}

export function setUnauthorizedHandler(fn) {
  unauthorizedHandler = typeof fn === 'function' ? fn : null;
}

async function request(path, options = {}) {
  const res = await fetch(`${BASE_URL}${path}`, buildAuthRequestOptions(options));
  if (!res.ok) {
    const text = await res.text();
    let message = text || `Request failed (${res.status})`;
    try {
      const parsed = JSON.parse(text);
      if (parsed && typeof parsed.detail === 'string') {
        message = parsed.detail;
      }
    } catch {
      // Keep plain text error message
    }
    if (
      res.status === 401 &&
      unauthorizedHandler &&
      path !== '/api/auth/login' &&
      path !== '/api/auth/register' &&
      path !== '/api/auth/google' &&
      path !== '/api/auth/me'
    ) {
      unauthorizedHandler();
    }
    const err = new Error(message);
    err.status = res.status;
    throw err;
  }
  return res.json();
}

export const api = {
  authMe: () => request('/api/auth/me'),
  authGoogleConfig: () => request('/api/auth/google/config'),
  authRegister: (payload) =>
    request('/api/auth/register', { method: 'POST', body: JSON.stringify(payload) }),
  authLogin: (payload) =>
    request('/api/auth/login', { method: 'POST', body: JSON.stringify(payload) }),
  authGoogle: (credential) =>
    request('/api/auth/google', { method: 'POST', body: JSON.stringify({ credential }) }),
  authLogout: () => request('/api/auth/logout', { method: 'POST' }),
  getHealth: () => request('/api/health'),
  getMlMetrics: () => request('/api/ml/metrics'),
  getCities: () => request('/api/cities'),
  getLocationHierarchy: () => request('/api/locations/hierarchy'),
  lookupPincode: (pincode) => request(`/api/locations/pincode/${encodeURIComponent(pincode)}`),
  resolveLocation: ({ country = 'India', state = '', district = '', taluka = '', area = '', pincode = '', lat = null, lon = null }) => {
    const params = new URLSearchParams({ country, state, district, taluka, area, pincode });
    if (lat != null && lon != null) {
      params.set('lat', String(lat));
      params.set('lon', String(lon));
    }
    return request(`/api/locations/resolve?${params.toString()}`);
  },
  geocodeArea: (q) => request(`/api/geocode?q=${encodeURIComponent(q)}`),
  getAirQuality: (cityId, refresh = false) =>
    request(`/api/air-quality/${cityId}${refresh ? '?refresh=true' : ''}`),
  getAirQualityByCoords: (lat, lon, name = 'Custom Location', refresh = false, hierarchy = null) => {
    const params = new URLSearchParams({ lat: String(lat), lon: String(lon), name });
    if (refresh) params.set('refresh', 'true');
    if (hierarchy?.country) params.set('country', hierarchy.country);
    if (hierarchy?.state) params.set('state', hierarchy.state);
    if (hierarchy?.district) params.set('district', hierarchy.district);
    if (hierarchy?.taluka) params.set('taluka', hierarchy.taluka);
    if (hierarchy?.area) params.set('area', hierarchy.area);
    if (hierarchy?.pincode) params.set('pincode', hierarchy.pincode);
    return request(`/api/air-quality/coords?${params.toString()}`);
  },
  getHistory: ({ cityId, lat, lon, days = 1, compareCityId = '', locationName = '' }) => {
    const params = new URLSearchParams({ city_id: cityId, days: String(days) });
    if (lat != null && lon != null) {
      params.set('lat', String(lat));
      params.set('lon', String(lon));
    }
    if (locationName) params.set('location_name', locationName);
    if (compareCityId) params.set('compare_city_id', compareCityId);
    return request(`/api/air-quality/history?${params.toString()}`);
  },
  getMonthlyTrends: ({ cityId, lat, lon, locationName = '' }) => {
    const params = new URLSearchParams({ city_id: cityId });
    if (lat != null && lon != null) {
      params.set('lat', String(lat));
      params.set('lon', String(lon));
    }
    if (locationName) params.set('location_name', locationName);
    return request(`/api/air-quality/monthly-trends?${params.toString()}`);
  },
  getProfile: (profileId) => request(`/api/profile/${encodeURIComponent(profileId)}`),
  updateProfile: (profileId, profile) =>
    request(`/api/profile/${encodeURIComponent(profileId)}`, { method: 'PUT', body: JSON.stringify(profile) }),
  getActionPlan: (cityId, profile, coords = null) =>
    request('/api/action-plan', {
      method: 'POST',
      body: JSON.stringify({
        city_id: cityId,
        lat: coords?.lat ?? null,
        lon: coords?.lon ?? null,
        location_name: coords?.name ?? null,
        profile,
      }),
    }),
  compareRoutes: (payload) =>
    request('/api/routes/compare', { method: 'POST', body: JSON.stringify(payload) }),
  getImpact: (profileId, cityId, coords = null) => {
    const params = new URLSearchParams({ city_id: cityId });
    if (coords?.lat != null && coords?.lon != null) {
      params.set('lat', String(coords.lat));
      params.set('lon', String(coords.lon));
      if (coords.area || coords.name) params.set('location_name', coords.area || coords.name);
    }
    return request(`/api/impact/${encodeURIComponent(profileId)}?${params.toString()}`);
  },
  logImpact: (payload, cityId, coords = null) => {
    const params = new URLSearchParams({ city_id: cityId });
    if (coords?.lat != null && coords?.lon != null) {
      params.set('lat', String(coords.lat));
      params.set('lon', String(coords.lon));
      if (coords.area || coords.name) params.set('location_name', coords.area || coords.name);
    }
    return request(`/api/impact/log?${params.toString()}`, { method: 'POST', body: JSON.stringify(payload) });
  },
  resetImpact: (profileId) => request(`/api/impact/${profileId}`, { method: 'DELETE' }),
  chat: (payload) => request('/api/chat', { method: 'POST', body: JSON.stringify(payload) }),
  getCommunity: (cityId, coords = null) => {
    const params = new URLSearchParams();
    if (coords?.lat != null && coords?.lon != null) {
      params.set('lat', String(coords.lat));
      params.set('lon', String(coords.lon));
      if (coords.area || coords.name) params.set('location_name', coords.area || coords.name);
    }
    const qs = params.toString();
    return request(`/api/community/${encodeURIComponent(cityId)}${qs ? `?${qs}` : ''}`);
  },
  postCommunity: (payload) => request('/api/community', { method: 'POST', body: JSON.stringify(payload) }),
};
