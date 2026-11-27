import React, { useState } from 'react';
import { AlertTriangle, CalendarClock, Navigation, ShieldCheck, Users } from 'lucide-react';
import { api } from '../api';
import AirQualityMap from './AirQualityMap';
import {
  buildRouteMapProps,
  formatDistanceSourceLabel,
  formatRouteMetric,
  normalizeRouteComparisonResponse,
} from '../utils/routeComparisonView';

const CITY_CENTERS = {
  mumbai: [19.076, 72.8777],
  delhi: [28.6139, 77.209],
  pune: [18.5204, 73.8567],
  bengaluru: [12.9716, 77.5946],
  nashik: [19.9975, 73.7898],
};

export default function RoutineScreen({ plan, cityId, liveCoords }) {
  const [distanceKm, setDistanceKm] = useState('10');
  const [routeMode, setRouteMode] = useState('balanced');
  const [routeComparison, setRouteComparison] = useState(null);
  const [routeError, setRouteError] = useState('');
  const [loadingRoutes, setLoadingRoutes] = useState(false);

  if (!plan) return null;

  const handleCompareRoutes = async (e) => {
    e.preventDefault();
    setRouteError('');
    const parsedDist = distanceKm === '' ? null : Number(distanceKm);
    if (parsedDist !== null && (!Number.isFinite(parsedDist) || parsedDist < 0 || parsedDist > 500)) {
      setRouteError('Distance must be a finite number between 0 and 500 km.');
      return;
    }

    setLoadingRoutes(true);
    try {
      const res = await api.compareRoutes({
        city_id: cityId,
        lat: liveCoords?.lat ?? null,
        lon: liveCoords?.lon ?? null,
        location_name: liveCoords?.name ?? null,
        distance_km: parsedDist,
        mode: routeMode,
      });
      setRouteComparison(normalizeRouteComparisonResponse(res));
    } catch (err) {
      setRouteError(err?.message || 'Unable to evaluate route comparison.');
    } finally {
      setLoadingRoutes(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header Summary */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <CalendarClock className="w-5 h-5 text-emerald-400" />
            Personalized Daily Clean Air Action Plan — {plan.city_name}
          </h2>
          <p className="text-xs text-slate-400 mt-1">{plan.scientific_note}</p>
          {plan.routine_methodology_note && (
            <p className="text-[11px] text-slate-400 mt-1">{plan.routine_methodology_note}</p>
          )}
        </div>
        <div className="text-right">
          <div className="text-xs text-slate-400">Current Condition</div>
          <div className="text-base font-semibold text-white">
            NAQI {plan.naqi ?? '--'} · {plan.naqi_category}
          </div>
        </div>
      </div>

      {/* Multi-Member Family Plans */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {plan.member_plans.map((m, idx) => (
          <div key={idx} className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 flex flex-col justify-between space-y-4">
            <div className="space-y-3">
              <div className="flex items-start justify-between gap-2">
                <div>
                  <div className="flex items-center gap-1.5 text-white font-semibold">
                    <Users className="w-4 h-4 text-sky-400" />
                    {m.member_name}
                  </div>
                  <div className="text-xs text-slate-400 capitalize">{m.role.replace('_', ' ')}</div>
                </div>
                {m.estimated_reduction_pct != null && (
                  <span className="px-2.5 py-1 rounded-full text-xs font-semibold bg-emerald-500/20 text-emerald-300 border border-emerald-500/30">
                    -{m.estimated_reduction_pct}% exposure
                  </span>
                )}
              </div>

              <div className="rounded-xl bg-slate-950/80 border border-slate-800 p-3 text-xs text-slate-300 space-y-1">
                <div>{m.headline}</div>
                {m.data_availability_note && (
                  <div className="text-[11px] text-amber-300">{m.data_availability_note}</div>
                )}
              </div>

              <ul className="space-y-2 text-sm text-slate-200">
                {m.recommendations.map((rec, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <ShieldCheck className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                    <span>{rec}</span>
                  </li>
                ))}
              </ul>
            </div>

            <div className="border-t border-slate-800 pt-3 space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                Adjusted Schedule Breakdown
              </div>
              {m.schedule_slots.map((slot, sIdx) => (
                <div key={sIdx} className="flex items-center justify-between gap-2 text-xs bg-slate-950/50 rounded-lg px-2.5 py-1.5">
                  <div>
                    <span className="text-sky-300 font-medium">{slot.time_label}</span>
                    <span className="text-slate-300 ml-2">{slot.activity}</span>
                    {slot.pm25_source && (
                      <span className="ml-2 text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                        {slot.pm25_source.replace(/_/g, ' ')}
                      </span>
                    )}
                  </div>
                  <span className="text-slate-400 shrink-0">
                    {slot.pm25_used != null ? `${slot.pm25_used} µg/m³` : '--'}
                  </span>
                </div>
              ))}
            </div>
          </div>
        ))}
      </div>

      {/* Pollution-Aware Journey Planner */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <h3 className="text-base font-semibold text-white flex items-center gap-2">
              <Navigation className="w-4 h-4 text-sky-400" />
              Pollution-Aware Route Assessment
            </h3>
            <p className="text-xs text-slate-400">
              Evaluates road-network route geometry and corridor PM2.5 samples when configured; otherwise reports unavailability transparently without synthetic corridors.
            </p>
          </div>

          <form onSubmit={handleCompareRoutes} className="flex flex-wrap items-center gap-2">
            <input
              type="number"
              min="0"
              max="500"
              step="0.1"
              value={distanceKm}
              onChange={(e) => setDistanceKm(e.target.value)}
              className="w-24 rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-white"
              placeholder="km"
            />
            <span className="text-xs text-slate-400">km</span>
            <select
              value={routeMode}
              onChange={(e) => setRouteMode(e.target.value)}
              className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-sm text-white"
            >
              <option value="lower_exposure">Lower Exposure Priority</option>
              <option value="balanced">Balanced (Time + Exposure)</option>
              <option value="fastest">Fastest Priority</option>
            </select>
            <button
              type="submit"
              disabled={loadingRoutes}
              className="px-4 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-sm transition cursor-pointer"
            >
              {loadingRoutes ? 'Checking...' : 'Assess Routes'}
            </button>
          </form>
        </div>

        {routeError && (
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
            {routeError}
          </div>
        )}

        {routeComparison && (
          <div className="space-y-4">
            <div
              className={`rounded-xl border p-4 space-y-2 text-xs ${
                routeComparison.comparison_supported
                  ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-100'
                  : 'border-amber-500/40 bg-amber-500/10 text-amber-100'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="font-semibold flex items-center gap-1.5">
                  {!routeComparison.comparison_supported && <AlertTriangle className="w-4 h-4 text-amber-300" />}
                  {routeComparison.comparison_supported
                    ? 'Route Exposure Comparison Supported'
                    : 'Road-Route Exposure Comparison Unavailable'}
                </span>
                <span className="px-2 py-0.5 rounded bg-slate-950/60 border border-slate-700 text-[11px] uppercase">
                  Status: {routeComparison.status}
                </span>
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-2 pt-1 text-[11px] text-slate-200">
                <div><span className="text-slate-400">Geometry:</span> {routeComparison.geometry_source}</div>
                <div><span className="text-slate-400">Distance Basis:</span> {formatDistanceSourceLabel(routeComparison.distance_source)}</div>
                <div><span className="text-slate-400">Travel Time:</span> {routeComparison.travel_time_source}</div>
                <div>
                  <span className="text-slate-400">Pollution Data:</span> {routeComparison.pollution_source}
                  {routeComparison.pollution_timestamp_ist ? ` (${routeComparison.pollution_timestamp_ist})` : ''}
                </div>
                <div><span className="text-slate-400">Exposure Status:</span> {routeComparison.exposure_status}</div>
                <div><span className="text-slate-400">Method:</span> {routeComparison.exposure_method}</div>
              </div>

              {routeComparison.reference_background_pm25 != null && (
                <div className="text-[11px] text-slate-300">
                  Reference background PM2.5 at queried area: {routeComparison.reference_background_pm25} µg/m³ (not corridor-specific).
                </div>
              )}

              {routeComparison.limitations?.length > 0 && (
                <ul className="list-disc pl-4 space-y-0.5 text-[11px] text-slate-300">
                  {routeComparison.limitations.map((lim, i) => (
                    <li key={i}>{lim}</li>
                  ))}
                </ul>
              )}

              {routeComparison.required_configuration && (
                <div className="text-[11px] text-amber-200 pt-1">
                  <span className="font-semibold">Configuration Note:</span> {routeComparison.required_configuration}
                </div>
              )}

              <div className="text-[11px] text-slate-400 pt-1">{routeComparison.disclosure}</div>
            </div>

            <div className={`grid grid-cols-1 ${routeComparison.routes.length > 1 ? 'md:grid-cols-3' : ''} gap-3`}>
              {routeComparison.routes.map((r, i) => (
                <div
                  key={i}
                  className={`rounded-xl border p-4 space-y-2 ${
                    r.show_recommended ? 'border-emerald-500/50 bg-emerald-500/10' : 'border-slate-800 bg-slate-950/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-white">{r.route_name}</span>
                    {r.show_recommended && (
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-emerald-500 text-slate-950">
                        Lowest Score
                      </span>
                    )}
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-xs pt-1">
                    <div>
                      <div className="text-slate-400">Distance</div>
                      <div className="font-semibold text-white">{formatRouteMetric(r.distance_km, 'km')}</div>
                    </div>
                    <div>
                      <div className="text-slate-400">Time</div>
                      <div className="font-semibold text-white">{formatRouteMetric(r.duration_minutes, 'min')}</div>
                    </div>
                    <div>
                      <div className="text-slate-400">Concentration-Duration Indicator</div>
                      <div className="font-semibold text-sky-300">{formatRouteMetric(r.relative_exposure_score)}</div>
                    </div>
                    <div>
                      <div className="text-slate-400">Trip CO2e</div>
                      <div className="font-semibold text-emerald-300">{formatRouteMetric(r.estimated_co2e_kg, 'kg')}</div>
                    </div>
                  </div>
                  <p className="text-xs text-slate-300">{r.explanation}</p>
                </div>
              ))}
            </div>

            {(() => {
              const fallback = liveCoords ? [liveCoords.lat, liveCoords.lon] : (CITY_CENTERS[cityId] || [19.076, 72.8777]);
              const mapProps = buildRouteMapProps(routeComparison, fallback);
              return (
                <AirQualityMap
                  center={mapProps.center}
                  zoom={12}
                  height="260px"
                  title={mapProps.hasRealGeometry ? 'Road Route Geometry Map' : 'Reference Location Map (No Road Route Geometry)'}
                  subtitle={
                    mapProps.hasRealGeometry
                      ? `Plotted strictly from routing provider geometry (${routeComparison.geometry_source}).`
                      : 'No synthetic polylines plotted because road-network route geometry is unavailable.'
                  }
                  markers={mapProps.markers}
                  polylines={mapProps.polylines}
                />
              );
            })()}
          </div>
        )}
      </div>
    </div>
  );
}
