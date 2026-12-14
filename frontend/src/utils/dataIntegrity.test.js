import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import {
  describePollutantStatus,
  formatPollutantValue,
  resolveTrendLocation,
} from './dataIntegrity.js';

const CITY_CENTERS = {
  vasind: [19.4063, 73.261],
  mumbai: [19.076, 72.8777],
};

test('resolveTrendLocation never uses distant station coords when city is Vasind', () => {
  const aq = {
    city_id: 'vasind',
    city_name: 'Vasind',
    latitude: 19.4063,
    longitude: 73.261,
    station: {
      station_name: 'Sidhi Vinayak Nagar, Ulhasnagar - MPCB',
      latitude: 19.235581,
      longitude: 73.159121,
      distance_km: 21.79,
    },
  };

  const resolved = resolveTrendLocation(aq, null, CITY_CENTERS);
  assert.equal(resolved.lat, 19.4063);
  assert.equal(resolved.lon, 73.261);
  assert.equal(resolved.name, 'Vasind');

  // Even without aq.latitude, city_id resolves to CITY_CENTERS[vasind], not Ulhasnagar station
  const legacyAq = { city_id: 'vasind', city_name: 'Vasind', station: aq.station };
  const legacyResolved = resolveTrendLocation(legacyAq, null, CITY_CENTERS);
  assert.equal(legacyResolved.lat, 19.4063);
  assert.equal(legacyResolved.lon, 73.261);

  // Explicit liveCoords takes highest precedence
  const gpsResolved = resolveTrendLocation(aq, { lat: 19.41, lon: 73.27, area: 'Vasind East' }, CITY_CENTERS);
  assert.equal(gpsResolved.lat, 19.41);
  assert.equal(gpsResolved.lon, 73.27);
  assert.equal(gpsResolved.name, 'Vasind East');
});

test('formatPollutantValue preserves small CO precision and renders missing as N/A', () => {
  assert.equal(formatPollutantValue('co', 0.0012), '0.0012');
  assert.equal(formatPollutantValue('co', 0.25), '0.250');
  assert.equal(formatPollutantValue('co', 0), '0.00');
  assert.equal(formatPollutantValue('co', null), 'N/A');
  assert.equal(formatPollutantValue('pm25', undefined), 'N/A');
  assert.equal(formatPollutantValue('so2', Number.NaN), 'N/A');
  assert.equal(formatPollutantValue('no2', -1), 'N/A');
});

test('describePollutantStatus flags insufficient window, unverified unit, and raw CO trace', () => {
  const pollutants = {
    pm25: 49.77,
    so2: 111.82,
    co: 0.0012,
    nh3: null,
    averaging_windows: {
      pm25: '24h_avg',
      so2: 'insufficient_window',
      co: '8h_avg',
      nh3: 'unverified_unit',
    },
    pollutant_provenance: {
      so2: { sample_hours: 5, window_hours: 24, required_hours: 16 },
      co: { raw_value: 1.05, raw_unit: 'ppb', target_unit: 'mg/m3' },
      nh3: { raw_value: 12.0, raw_unit: 'mystery' },
    },
  };

  assert.equal(describePollutantStatus('pm25', pollutants).isAqiEligible, true);
  assert.equal(describePollutantStatus('co', pollutants).rawTrace, 'Raw feed: 1.05 ppb');

  const coWithSampleAndSpot = {
    co: 0.926,
    averaging_windows: { co: '8h_avg' },
    pollutant_provenance: {
      co: { raw_value: 1250, raw_unit: 'µg/m³', target_unit: 'mg/m3', sample_hours: 9, window_hours: 8, spot_converted_value: 1.25 },
    },
  };
  const coStatus = describePollutantStatus('co', coWithSampleAndSpot);
  assert.match(coStatus.windowBadge, /9\/8h/);
  assert.match(coStatus.rawTrace, /Spot: 1\.25/);

  const so2Status = describePollutantStatus('so2', pollutants);
  assert.equal(so2Status.isAqiEligible, false);
  assert.match(so2Status.windowBadge, /excluded from AQI/i);

  const nh3Status = describePollutantStatus('nh3', pollutants);
  assert.equal(nh3Status.isAqiEligible, false);
  assert.match(nh3Status.windowBadge, /Unverified unit/i);
});

test('DashboardScreen.jsx wires resolveTrendLocation and explicit date/partial labels', () => {
  const jsx = readFileSync(new URL('../components/DashboardScreen.jsx', import.meta.url), 'utf8');
  assert.equal(jsx.includes('resolveTrendLocation'), true);
  assert.equal(jsx.includes('formatPollutantValue'), true);
  assert.equal(jsx.includes('date_range_label'), true);
  assert.equal(jsx.includes('latest_partial_month'), true);
  assert.equal(jsx.includes('liveCoords?.lat ?? aq.station?.latitude'), false);
});

test('Impact, Community, and App custom-location wiring passes coords cleanly', () => {
  const apiJs = readFileSync(new URL('../api.js', import.meta.url), 'utf8');
  const appJsx = readFileSync(new URL('../App.jsx', import.meta.url), 'utf8');
  const commJsx = readFileSync(new URL('../components/CommunityScreen.jsx', import.meta.url), 'utf8');

  assert.match(apiJs, /getImpact:.*coords\s*=\s*null/);
  assert.match(apiJs, /logImpact:.*coords\s*=\s*null/);
  assert.match(apiJs, /getCommunity:.*coords\s*=\s*null/);
  assert.equal(appJsx.includes('__custom__'), true);
  assert.equal(commJsx.includes('r.latitude ??'), true);
  assert.equal(commJsx.includes('r.longitude ??'), true);
});
