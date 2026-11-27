export function formatRouteMetric(val, unit = '') {
  if (val == null || typeof val !== 'number' || !Number.isFinite(val)) {
    return '--';
  }
  return unit ? `${val} ${unit}` : `${val}`;
}

export function formatDistanceSourceLabel(source) {
  switch (source) {
    case 'road_network':
    case 'routing_provider':
      return 'Road network distance';
    case 'straight_line_estimate':
      return 'Straight-line estimate (not road distance)';
    case 'user_input_only':
      return 'User input only (no road route)';
    default:
      return 'Unavailable';
  }
}

export function normalizeRouteComparisonResponse(data) {
  if (!data || typeof data !== 'object') {
    return null;
  }
  const routes = Array.isArray(data.routes) ? data.routes : [];
  const comparisonSupported = Boolean(data.comparison_supported);
  return {
    ...data,
    comparison_supported: comparisonSupported,
    routes: routes.map((r) => ({
      ...r,
      // Never show a recommended winner unless comparison is actually supported
      show_recommended: Boolean(comparisonSupported && r.comparison_supported && r.is_recommended),
    })),
  };
}

/**
 * Builds map markers and polylines strictly from real provider geometry.
 * Never constructs fake coordinate offsets, triangle corridors, or synthetic routes.
 */
export function buildRouteMapProps(response, fallbackCenter) {
  const routes = response?.routes || [];
  const polylines = [];
  const markers = [];

  routes.forEach((route, idx) => {
    if (route.geometry_available && Array.isArray(route.geometry_coordinates) && route.geometry_coordinates.length >= 2) {
      const palette = ['#10b981', '#38bdf8', '#f59e0b', '#a855f7'];
      polylines.push({
        positions: route.geometry_coordinates,
        color: palette[idx % palette.length],
        weight: route.show_recommended ? 6 : 4,
        popup: `${route.route_name} (${route.geometry_source})`,
      });
    }
  });

  if (polylines.length > 0) {
    const first = polylines[0].positions[0];
    const last = polylines[0].positions[polylines[0].positions.length - 1];
    markers.push({ lat: first[0], lng: first[1], title: 'Route Origin', color: '#38bdf8', radius: 9 });
    markers.push({ lat: last[0], lng: last[1], title: 'Route Destination', color: '#10b981', radius: 9 });
    return { center: first, markers, polylines, hasRealGeometry: true };
  }

  const center = Array.isArray(fallbackCenter) && fallbackCenter.length === 2 ? fallbackCenter : [19.076, 72.8777];
  markers.push({
    lat: center[0],
    lng: center[1],
    title: 'Reference Area Center (No Road Geometry Available)',
    color: '#64748b',
    radius: 8,
  });
  return { center, markers, polylines: [], hasRealGeometry: false };
}
