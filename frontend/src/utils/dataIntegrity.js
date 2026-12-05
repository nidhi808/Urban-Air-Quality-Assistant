/**
 * Pure dashboard data-integrity, coordinate-resolution, and pollutant-formatting helpers.
 */

export function resolveTrendLocation(aq, liveCoords, cityCenters = {}) {
  if (liveCoords?.lat != null && liveCoords?.lon != null) {
    return {
      lat: Number(liveCoords.lat),
      lon: Number(liveCoords.lon),
      name: liveCoords.area || liveCoords.name || aq?.city_name || 'Selected Location',
      sourceKind: 'selected_or_gps_coords',
    };
  }
  if (aq?.latitude != null && aq?.longitude != null) {
    return {
      lat: Number(aq.latitude),
      lon: Number(aq.longitude),
      name: aq.city_name || aq.city_id || 'Selected City',
      sourceKind: 'city_coords',
    };
  }
  const fallback = cityCenters[aq?.city_id];
  if (Array.isArray(fallback) && fallback.length === 2) {
    return {
      lat: fallback[0],
      lon: fallback[1],
      name: aq?.city_name || aq?.city_id || 'Selected City',
      sourceKind: 'city_center_fallback',
    };
  }
  return { lat: null, lon: null, name: aq?.city_name || 'Selected Location', sourceKind: 'unavailable' };
}

export function formatPollutantValue(key, value) {
  if (value === null || value === undefined || typeof value === 'boolean') {
    return 'N/A';
  }
  const num = Number(value);
  if (!Number.isFinite(num) || num < 0) {
    return 'N/A';
  }
  if (key === 'co') {
    if (num > 0 && num < 0.01) return num.toFixed(4);
    if (num > 0 && num < 1) return num.toFixed(3);
    return num.toFixed(2);
  }
  return String(num);
}

const WINDOW_LABELS = {
  '24h_avg': '24h Rolling Avg (CPCB compliant)',
  '8h_avg': '8h Rolling Avg (CPCB compliant)',
  spot: 'Spot reading (excluded from CPCB AQI)',
  insufficient_window: 'Insufficient hourly coverage (excluded from AQI)',
  unverified_unit: 'Unverified unit (marked unavailable)',
  epa_aqi_inversion: 'US-EPA inversion (non-CPCB)',
  '1h_model': 'Hourly modeled estimate',
  missing: 'Measurement missing',
};

export function describePollutantStatus(key, pollutants) {
  const avgMap = pollutants?.averaging_windows || {};
  const provMap = pollutants?.pollutant_provenance || {};
  const prov = provMap[key] || null;
  const win = avgMap[key] || prov?.averaging_window || null;
  const val = pollutants?.[key];

  if (val === null || val === undefined || !Number.isFinite(Number(val))) {
    if (win === 'unverified_unit') {
      return {
        windowBadge: WINDOW_LABELS.unverified_unit,
        isAqiEligible: false,
        rawTrace: prov?.raw_value != null ? `Raw: ${prov.raw_value} ${prov.raw_unit || 'unknown'}` : null,
      };
    }
    return { windowBadge: 'Unavailable (N/A)', isAqiEligible: false, rawTrace: null };
  }

  const isCompliant =
    win === '24h_avg' ||
    win === '8h_avg' ||
    win == null;

  let windowBadge = WINDOW_LABELS[win] || (win ? String(win) : 'Station reading');
  if (win === 'insufficient_window' && prov?.sample_hours != null && prov?.required_hours != null) {
    windowBadge = `Spot only (${prov.sample_hours}/${prov.window_hours}h < ${prov.required_hours}h req; excluded from AQI)`;
  }

  let rawTrace = null;
  if (prov && prov.raw_value != null && prov.raw_unit && prov.target_unit && prov.raw_unit !== prov.target_unit) {
    rawTrace = `Raw feed: ${prov.raw_value} ${prov.raw_unit}`;
  }

  return {
    windowBadge,
    isAqiEligible: isCompliant,
    rawTrace,
  };
}
