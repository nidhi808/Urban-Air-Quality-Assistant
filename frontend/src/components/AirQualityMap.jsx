import React, { useEffect, useState } from 'react';
import { Circle, CircleMarker, MapContainer, Marker, Polyline, Popup, TileLayer, useMap } from 'react-leaflet';
import L from 'leaflet';
import 'leaflet/dist/leaflet.css';
import { Compass, Maximize2, MapPin } from 'lucide-react';

function RecenterMap({ center, zoom }) {
  const map = useMap();
  useEffect(() => {
    if (center && center[0] != null && center[1] != null) {
      map.setView(center, zoom);
    }
  }, [center?.[0], center?.[1], zoom, map]);
  return null;
}

function getAqiBadgeColor(aqi) {
  if (aqi == null) return '#64748b';
  if (aqi <= 50) return '#10b981';
  if (aqi <= 100) return '#84cc16';
  if (aqi <= 200) return '#f59e0b';
  if (aqi <= 300) return '#ef4444';
  if (aqi <= 400) return '#b91c1c';
  return '#7e22ce';
}

function makeNumberedIcon(label, aqi, isClosest = false) {
  const bg = getAqiBadgeColor(aqi);
  const ring = isClosest ? '0 0 0 3px #38bdf8, 0 4px 14px rgba(56,189,248,0.65)' : '0 2px 10px rgba(0,0,0,0.55)';
  return L.divIcon({
    className: 'aqi-numbered-pin',
    html: `<div style="
      background:${bg};
      color:#ffffff;
      font-weight:700;
      font-size:11px;
      min-width:28px;
      height:28px;
      padding:0 6px;
      border-radius:9999px;
      border:2px solid #ffffff;
      box-shadow:${ring};
      display:flex;
      align-items:center;
      justify-content:center;
      font-family:Inter,system-ui,sans-serif;
    ">${label}</div>`,
    iconSize: [30, 30],
    iconAnchor: [15, 15],
    popupAnchor: [0, -15],
  });
}

const TILE_CONFIGS = {
  'dark-pollution': {
    label: 'Pollution Dark',
    url: 'https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}',
    attribution: '&copy; Google Maps (Dark Atmospheric Mode)',
    darkFilter: true,
  },
  'google-roadmap': {
    label: 'Google Maps',
    url: 'https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}',
    attribution: '&copy; Google Maps',
    darkFilter: false,
  },
  'google-satellite': {
    label: 'Satellite',
    url: 'https://mt1.google.com/vt/lyrs=y&x={x}&y={y}&z={z}',
    attribution: '&copy; Google Maps Satellite',
    darkFilter: false,
  },
  osm: {
    label: 'OpenStreetMap',
    url: 'https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png',
    attribution: '&copy; OpenStreetMap contributors',
    darkFilter: false,
  },
};

export default function AirQualityMap({
  center = [19.4063, 73.261],
  zoom = 10,
  height = '400px',
  title = 'Regional Live Air Quality Map',
  subtitle = 'Numbered circles show live monitoring stations with regional pollution plumes.',
  markers = [],
  polylines = [],
  showHeatmapPlumes = false,
  windSpeedKmh = null,
  windDirectionDeg = null,
  onSelectMarker = null,
  compact = false,
  onExpandClick = null,
}) {
  const [mapStyle, setMapStyle] = useState('dark-pollution');
  const tile = TILE_CONFIGS[mapStyle] || TILE_CONFIGS['dark-pollution'];

  const windVectors = [];
  if (showHeatmapPlumes && windDirectionDeg != null && center?.[0] != null && center?.[1] != null) {
    const rad = ((windDirectionDeg + 180) % 360) * (Math.PI / 180);
    const dLat = Math.cos(rad) * 0.045;
    const dLon = Math.sin(rad) * 0.045;
    for (const [oLat, oLon] of [
      [0, 0],
      [0.09, -0.09],
      [-0.09, 0.09],
      [0.09, 0.09],
      [-0.09, -0.09],
    ]) {
      const sLat = center[0] + oLat;
      const sLon = center[1] + oLon;
      windVectors.push([
        [sLat, sLon],
        [sLat + dLat, sLon + dLon],
      ]);
    }
  }

  return (
    <div className={compact ? 'h-full flex flex-col' : 'rounded-2xl border border-slate-800/90 bg-slate-900/75 p-5 space-y-3 shadow-xl'}>
      {!compact && (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <MapPin className="w-4 h-4 text-sky-400" />
              {title}
            </h3>
            <p className="text-xs text-slate-400">{subtitle}</p>
          </div>

          <div className="flex flex-wrap items-center gap-1.5">
            {windSpeedKmh != null && (
              <span className="inline-flex items-center gap-1 text-[11px] px-2.5 py-1 rounded-lg bg-slate-950 border border-slate-800 text-sky-300 mr-1">
                <Compass className="w-3 h-3" />
                Wind {windSpeedKmh} km/h ({windDirectionDeg ?? '--'}°)
              </span>
            )}
            {Object.entries(TILE_CONFIGS).map(([key, cfg]) => (
              <button
                key={key}
                type="button"
                onClick={() => setMapStyle(key)}
                className={`px-2.5 py-1 text-xs font-medium rounded-lg transition cursor-pointer ${
                  mapStyle === key
                    ? 'bg-sky-500 text-slate-950 font-semibold shadow-sm'
                    : 'bg-slate-950 text-slate-300 border border-slate-800 hover:bg-slate-800'
                }`}
              >
                {cfg.label}
              </button>
            ))}
          </div>
        </div>
      )}

      <div className={`relative overflow-hidden border border-slate-800 ${compact ? 'rounded-2xl flex-1' : 'rounded-xl'} ${tile.darkFilter ? 'dark-pollution-tiles' : ''}`}>
        {compact && (
          <div className="absolute top-3 left-3 right-3 z-[400] flex items-center justify-between pointer-events-none">
            <span className="pointer-events-auto inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-slate-950/85 backdrop-blur border border-slate-700/80 text-xs font-semibold text-white shadow-lg">
              <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
              AQI Map
            </span>
            {onExpandClick && (
              <button
                type="button"
                onClick={onExpandClick}
                className="pointer-events-auto p-1.5 rounded-lg bg-slate-950/85 hover:bg-slate-900 backdrop-blur border border-slate-700/80 text-slate-200 cursor-pointer shadow-lg"
                title="Jump to full regional map"
              >
                <Maximize2 className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        )}

        <MapContainer
          center={center}
          zoom={zoom}
          scrollWheelZoom={!compact}
          zoomControl={!compact}
          style={{ height, width: '100%' }}
          className="z-0"
        >
          <RecenterMap center={center} zoom={zoom} />
          <TileLayer key={mapStyle} url={tile.url} attribution={tile.attribution} maxZoom={20} />

          {showHeatmapPlumes &&
            markers
              .filter((m) => m.aqiLabel != null)
              .map((m, idx) => {
                const haloColor = getAqiBadgeColor(m.aqiValue);
                return (
                  <React.Fragment key={`halo-${idx}`}>
                    <Circle
                      center={[m.lat, m.lng]}
                      radius={7500}
                      pathOptions={{ color: 'transparent', fillColor: haloColor, fillOpacity: 0.14 }}
                    />
                    <Circle
                      center={[m.lat, m.lng]}
                      radius={3200}
                      pathOptions={{ color: 'transparent', fillColor: haloColor, fillOpacity: 0.24 }}
                    />
                  </React.Fragment>
                );
              })}

          {windVectors.map((vec, i) => (
            <Polyline
              key={`wind-${i}`}
              positions={vec}
              pathOptions={{ color: '#94a3b8', weight: 1.8, opacity: 0.48, dashArray: '4 6' }}
            />
          ))}

          {polylines.map((line, idx) => (
            <Polyline
              key={idx}
              positions={line.positions}
              pathOptions={{
                color: line.color || '#38bdf8',
                weight: line.weight || 5,
                opacity: line.opacity || 0.85,
                dashArray: line.dashArray || undefined,
              }}
            >
              {line.popup && (
                <Popup>
                  <div className="text-xs text-slate-900 font-medium">{line.popup}</div>
                </Popup>
              )}
            </Polyline>
          ))}

          {markers.map((m, idx) =>
            m.aqiLabel != null ? (
              <Marker
                key={idx}
                position={[m.lat, m.lng]}
                icon={makeNumberedIcon(m.aqiLabel, m.aqiValue, m.isClosest)}
              >
                <Popup>
                  <div className="text-xs text-slate-900 space-y-1.5 min-w-[190px]">
                    <div className="font-bold text-slate-950">{m.title}</div>
                    {m.badge && (
                      <div className="inline-block px-1.5 py-0.5 rounded bg-slate-200 text-slate-800 text-[10px] font-semibold">
                        {m.badge}
                      </div>
                    )}
                    {m.detail && <div className="text-slate-700">{m.detail}</div>}
                    {onSelectMarker && m.stationData && (
                      <button
                        type="button"
                        onClick={() => onSelectMarker(m.stationData)}
                        className="w-full mt-1 py-1 px-2 rounded bg-sky-600 text-white font-semibold text-[11px] cursor-pointer"
                      >
                        Load This Location
                      </button>
                    )}
                  </div>
                </Popup>
              </Marker>
            ) : (
              <CircleMarker
                key={idx}
                center={[m.lat, m.lng]}
                radius={m.radius || 10}
                pathOptions={{
                  color: '#ffffff',
                  weight: 2,
                  fillColor: m.color || '#10b981',
                  fillOpacity: 0.9,
                }}
              >
                <Popup>
                  <div className="text-xs text-slate-900 space-y-1 min-w-[170px]">
                    <div className="font-bold text-slate-950">{m.title}</div>
                    {m.badge && (
                      <div className="inline-block px-1.5 py-0.5 rounded bg-slate-200 text-slate-800 text-[10px] font-semibold">
                        {m.badge}
                      </div>
                    )}
                    {m.detail && <div className="text-slate-700">{m.detail}</div>}
                  </div>
                </Popup>
              </CircleMarker>
            )
          )}
        </MapContainer>

        {showHeatmapPlumes && !compact && (
          <div className="absolute bottom-3 left-3 z-[400] flex flex-wrap items-center gap-2 rounded-xl bg-slate-950/85 backdrop-blur border border-slate-800 px-3 py-1.5 text-[10px] text-slate-200">
            <span className="font-semibold text-slate-400 mr-1">NAQI:</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-emerald-500" />0–50 Good</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-lime-500" />51–100 Satis.</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-amber-500" />101–200 Mod.</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-red-500" />201–300 Poor</span>
            <span className="flex items-center gap-1"><span className="h-2 w-2 rounded-full bg-purple-700" />301+ Severe</span>
          </div>
        )}
      </div>

      <style>{`
        .dark-pollution-tiles .leaflet-tile-pane {
          filter: invert(92%) hue-rotate(180deg) brightness(92%) contrast(88%);
        }
      `}</style>
    </div>
  );
}
