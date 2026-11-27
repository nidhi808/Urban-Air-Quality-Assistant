import assert from 'node:assert/strict';
import test from 'node:test';

import {
  buildRouteMapProps,
  formatDistanceSourceLabel,
  formatRouteMetric,
  normalizeRouteComparisonResponse,
} from './routeComparisonView.js';

test('unavailable route values render as -- and do not invent a winner', () => {
  const raw = {
    comparison_supported: false,
    status: 'unavailable',
    mode: 'balanced',
    geometry_available: false,
    geometry_source: 'none',
    distance_source: 'straight_line_estimate',
    travel_time_source: 'unavailable',
    pollution_source: 'cams_model',
    exposure_method: 'none',
    exposure_status: 'unavailable',
    recommended_route_name: null,
    limitations: ['No road-network routing geometry is available.'],
    disclosure: 'Concentration-duration indicator only.',
    routes: [
      {
        route_name: 'Direct-Line Estimate (Home to Work)',
        duration_minutes: null,
        distance_km: 8.4,
        avg_segment_pm25: null,
        relative_exposure_score: null,
        weighted_route_score: null,
        estimated_co2e_kg: null,
        geometry_available: false,
        geometry_coordinates: null,
        distance_source: 'straight_line_estimate',
        comparison_supported: false,
        // Even if malformed flag were true upstream, frontend refuses to promote a winner
        is_recommended: true,
        explanation: 'Straight-line distance only.',
      },
    ],
  };

  const norm = normalizeRouteComparisonResponse(raw);
  assert.equal(norm.comparison_supported, false);
  assert.equal(norm.routes[0].show_recommended, false);
  assert.equal(formatRouteMetric(norm.routes[0].duration_minutes, 'min'), '--');
  assert.equal(formatRouteMetric(norm.routes[0].relative_exposure_score), '--');
  assert.equal(formatRouteMetric(norm.routes[0].estimated_co2e_kg, 'kg'), '--');
  assert.match(formatDistanceSourceLabel(norm.distance_source), /Straight-line estimate/i);

  const mapProps = buildRouteMapProps(norm, [19.076, 72.8777]);
  assert.equal(mapProps.hasRealGeometry, false);
  assert.equal(mapProps.polylines.length, 0);
});

test('real provider geometry is preserved cleanly on map and supported winner is marked', () => {
  const realGeom = [
    [19.07, 72.87],
    [19.09, 72.885],
    [19.12, 72.90],
  ];
  const raw = {
    comparison_supported: true,
    status: 'supported',
    mode: 'lower_exposure',
    geometry_available: true,
    geometry_source: 'openrouteservice',
    distance_source: 'road_network',
    routes: [
      {
        route_name: 'Route 1',
        duration_minutes: 32,
        distance_km: 10.4,
        avg_segment_pm25: 65.0,
        relative_exposure_score: 34.7,
        weighted_route_score: 0.42,
        estimated_co2e_kg: 0.29,
        geometry_available: true,
        geometry_source: 'openrouteservice',
        geometry_coordinates: realGeom,
        comparison_supported: true,
        is_recommended: true,
      },
    ],
  };

  const norm = normalizeRouteComparisonResponse(raw);
  assert.equal(norm.routes[0].show_recommended, true);
  const mapProps = buildRouteMapProps(norm, [19.076, 72.8777]);
  assert.equal(mapProps.hasRealGeometry, true);
  assert.equal(mapProps.polylines.length, 1);
  assert.deepEqual(mapProps.polylines[0].positions, realGeom);
});
