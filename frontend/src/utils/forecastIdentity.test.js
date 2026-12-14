import assert from 'node:assert/strict';
import test from 'node:test';
import { readFileSync } from 'node:fs';
import { classifyForecastModel, formatHorizonDisplay } from './forecastIdentity.js';

test('Dashboard classification identifies active XGBoost ML forecast', () => {
  const ml = {
    model_name: 'v2.0.0 XGBoost (delta, +1h MAE 1.58 ug/m3)',
    cams_current_pm25: 33.1,
    horizon_1h_pm25: 55.2,
    horizon_6h_pm25: 60.1,
    horizon_24h_pm25: 49.0,
  };
  const aq = { is_ground_measured: true, source_tier: 'ground_station', pollutants: { pm25: 73.8 } };
  const meta = classifyForecastModel(ml, aq);

  assert.equal(meta.kind, 'xgboost');
  assert.equal(meta.heading, 'XGBoost ML Forecast (+1h / +6h / +24h)');
  assert.equal(meta.badge, 'Active: XGBoost ML');
  assert.equal(meta.camsBaselinePm25, 33.1);
  assert.match(meta.stationGapNote, /above the 40 km CAMS grid baseline/i);
  assert.match(meta.regimeNote, /physical ground measurement/i);
  assert.match(meta.regimeNote, /XGBoost/i);
});

test('Dashboard classification identifies CAMS fallback and distinguishes ground station from CAMS', () => {
  const ml = {
    model_name: 'anchored_cams_meteorology_baseline',
    horizon_1h_pm25: 45.0,
    horizon_6h_pm25: 50.0,
    horizon_24h_pm25: null,
    validation_summary: { unavailable_horizons: [24] },
  };
  const aq = { is_ground_measured: true, source_tier: 'ground_station' };
  const meta = classifyForecastModel(ml, aq);

  assert.equal(meta.kind, 'fallback');
  assert.doesNotMatch(meta.heading, /Trained ML/i);
  assert.match(meta.heading, /CAMS Baseline Fallback Forecast/i);
  assert.match(meta.badge, /Not Trained ML/i);
  assert.match(meta.regimeNote, /physical ground measurement/i);
  assert.match(meta.regimeNote, /Open-Meteo CAMS/i);
  assert.deepEqual(meta.unavailableHorizons, [24]);
});

test('Missing, NaN, and negative horizons render as Unavailable and never 0', () => {
  assert.deepEqual(formatHorizonDisplay(null, null), {
    valueText: 'Unavailable',
    categoryText: 'Unavailable',
    isAvailable: false,
  });
  assert.deepEqual(formatHorizonDisplay(undefined, 'Satisfactory'), {
    valueText: 'Unavailable',
    categoryText: 'Unavailable',
    isAvailable: false,
  });
  assert.deepEqual(formatHorizonDisplay(Number.NaN, 'Good'), {
    valueText: 'Unavailable',
    categoryText: 'Unavailable',
    isAvailable: false,
  });
  assert.deepEqual(formatHorizonDisplay(-5, 'Good'), {
    valueText: 'Unavailable',
    categoryText: 'Unavailable',
    isAvailable: false,
  });
  // Legitimate 0 remains 0
  assert.deepEqual(formatHorizonDisplay(0, 'Good'), {
    valueText: '0',
    categoryText: 'Good',
    isAvailable: true,
  });
});

test('DashboardScreen.jsx has no static Trained ML Forecast string', () => {
  const jsx = readFileSync(new URL('../components/DashboardScreen.jsx', import.meta.url), 'utf8');
  assert.equal(jsx.includes('Trained ML Forecast (+1h / +6h / +24h)'), false);
  assert.equal(jsx.includes('classifyForecastModel'), true);
  assert.equal(jsx.includes('formatHorizonDisplay'), true);
});
