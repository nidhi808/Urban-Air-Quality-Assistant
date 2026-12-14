/**
 * Pure forecast-identity and horizon-formatting helpers for DashboardScreen.jsx.
 * Distinguishes active XGBoost ML forecasts from CAMS-based fallback or unavailable sources.
 */

export function classifyForecastModel(ml, aq = null) {
  const modelName = (ml?.model_name || '').trim();
  const lower = modelName.toLowerCase();

  const isFallback =
    modelName === 'anchored_cams_meteorology_baseline' ||
    lower.includes('baseline') ||
    lower.includes('fallback');
  const isXgboost = Boolean(modelName) && !isFallback && lower.includes('xgboost');

  let kind = 'unknown';
  let heading = 'Outdoor PM2.5 Forecast (+1h / +6h / +24h)';
  let badge = 'Forecast Source Unavailable';
  let modelLabel = modelName || 'Forecast source not available';

  if (isXgboost) {
    kind = 'xgboost';
    heading = 'XGBoost ML Forecast (+1h / +6h / +24h)';
    badge = 'Active: XGBoost ML';
  } else if (isFallback) {
    kind = 'fallback';
    heading = 'CAMS Baseline Fallback Forecast (+1h / +6h / +24h)';
    badge = 'CAMS Fallback (Not Trained ML)';
  }

  const isGroundMeasured = Boolean(aq?.is_ground_measured || aq?.source_tier === 'ground_station');
  let regimeNote = null;
  if (kind === 'fallback') {
    regimeNote = isGroundMeasured
      ? 'Current station reading is a physical ground measurement; this fallback trajectory uses modelled Open-Meteo CAMS data kept separate from station PM2.5.'
      : 'Both current and fallback forecast values come from modelled Open-Meteo CAMS atmospheric grids (no active physical ground station nearby).';
  } else if (kind === 'xgboost') {
    regimeNote = isGroundMeasured
      ? 'Current station reading is a physical ground measurement; XGBoost predicts the modelled Open-Meteo CAMS background trajectory.'
      : 'Both current and XGBoost forecast values reflect modelled Open-Meteo CAMS atmospheric grids.';
  } else {
    regimeNote = 'Forecast source metadata is unavailable.';
  }

  const fallbackMeta = ml?.validation_summary || {};
  const unavailableHorizons = Array.isArray(fallbackMeta.unavailable_horizons)
    ? fallbackMeta.unavailable_horizons
    : [];

  const camsBaselinePm25 =
    ml?.cams_current_pm25 != null && Number.isFinite(Number(ml.cams_current_pm25))
      ? Number(ml.cams_current_pm25)
      : null;
  const stationPm25 =
    aq?.pollutants?.pm25 != null && Number.isFinite(Number(aq.pollutants.pm25))
      ? Number(aq.pollutants.pm25)
      : null;
  let stationGapNote = null;
  if (isGroundMeasured && camsBaselinePm25 != null && stationPm25 != null) {
    const diff = stationPm25 - camsBaselinePm25;
    if (Math.abs(diff) >= 15) {
      stationGapNote = `Local station (${stationPm25} µg/m³) is ${Math.abs(diff).toFixed(1)} µg/m³ ${
        diff > 0 ? 'above' : 'below'
      } the 40 km CAMS grid baseline (${camsBaselinePm25} µg/m³); forecast horizons track the CAMS trajectory.`;
    }
  }

  return {
    kind,
    heading,
    badge,
    modelLabel,
    regimeNote,
    unavailableHorizons,
    isGroundMeasured,
    camsBaselinePm25,
    stationGapNote,
  };
}

export function formatHorizonDisplay(val, category) {
  if (val === null || val === undefined || typeof val === 'boolean') {
    return { valueText: 'Unavailable', categoryText: 'Unavailable', isAvailable: false };
  }
  const num = Number(val);
  if (!Number.isFinite(num) || num < 0) {
    return { valueText: 'Unavailable', categoryText: 'Unavailable', isAvailable: false };
  }
  return {
    valueText: String(num),
    categoryText: category || 'Unavailable',
    isAvailable: true,
  };
}
