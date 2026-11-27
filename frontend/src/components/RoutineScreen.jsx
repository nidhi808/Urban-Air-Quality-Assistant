import React, { useState } from 'react';
import { CalendarClock, Navigation, ShieldCheck, Users } from 'lucide-react';
import { api } from '../api';
import AirQualityMap from './AirQualityMap';

const CITY_CENTERS = {
  mumbai: [19.076, 72.8777],
  delhi: [28.6139, 77.209],
  pune: [18.5204, 73.8567],
  bengaluru: [12.9716, 77.5946],
  nashik: [19.9975, 73.7898],
};

export default function RoutineScreen({ plan, cityId, liveCoords }) {
  const [distanceKm, setDistanceKm] = useState(10);
  const [routeMode, setRouteMode] = useState('balanced');
  const [routes, setRoutes] = useState(null);
  const [loadingRoutes, setLoadingRoutes] = useState(false);

  if (!plan) return null;

  const handleCompareRoutes = async (e) => {
    e.preventDefault();
    setLoadingRoutes(true);
    try {
      const res = await api.compareRoutes({
        city_id: cityId,
        lat: liveCoords?.lat ?? null,
        lon: liveCoords?.lon ?? null,
        location_name: liveCoords?.name ?? null,
        distance_km: Number(distanceKm) || 10,
        mode: routeMode,
      });
      setRoutes(res);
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

              <div className="rounded-xl bg-slate-950/80 border border-slate-800 p-3 text-xs text-slate-300">
                {m.headline}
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
                <div key={sIdx} className="flex items-center justify-between text-xs bg-slate-950/50 rounded-lg px-2.5 py-1.5">
                  <div>
                    <span className="text-sky-300 font-medium">{slot.time_label}</span>
                    <span className="text-slate-300 ml-2">{slot.activity}</span>
                  </div>
                  <span className="text-slate-400">{slot.pm25_used} µg/m³</span>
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
              Pollution-Aware Journey Planner (R = α·Time + β·Exposure)
            </h3>
            <p className="text-xs text-slate-400">
              Compares shortest highway corridor vs. secondary residential corridor vs. Metro/Rail using estimated cumulative PM2.5 inhalation.
            </p>
          </div>

          <form onSubmit={handleCompareRoutes} className="flex flex-wrap items-center gap-2">
            <input
              type="number"
              min="1"
              max="60"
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
              {loadingRoutes ? 'Scoring...' : 'Compare Routes'}
            </button>
          </form>
        </div>

        {routes && (
          <div className="space-y-4">
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {routes.map((r, i) => (
                <div
                  key={i}
                  className={`rounded-xl border p-4 space-y-2 ${
                    i === 0 ? 'border-emerald-500/50 bg-emerald-500/10' : 'border-slate-800 bg-slate-950/60'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-white">{r.route_name}</span>
                    {i === 0 && (
                      <span className="text-[10px] font-bold uppercase px-2 py-0.5 rounded bg-emerald-500 text-slate-950">
                        Recommended
                      </span>
                    )}
                  </div>
                  <div className="grid grid-cols-3 gap-2 text-xs pt-1">
                    <div>
                      <div className="text-slate-400">Time</div>
                      <div className="font-semibold text-white">{r.duration_minutes} min</div>
                    </div>
                    <div>
                      <div className="text-slate-400">Est. Exposure</div>
                      <div className="font-semibold text-sky-300">{r.relative_exposure_score}</div>
                    </div>
                    <div>
                      <div className="text-slate-400">Trip CO2e</div>
                      <div className="font-semibold text-emerald-300">{r.estimated_co2e_kg} kg</div>
                    </div>
                  </div>
                  <p className="text-xs text-slate-300">{r.explanation}</p>
                </div>
              ))}
            </div>

            {(() => {
              const base = liveCoords ? [liveCoords.lat, liveCoords.lon] : (CITY_CENTERS[cityId] || [19.076, 72.8777]);
              const origin = [base[0] - 0.025, base[1] - 0.025];
              const dest = [base[0] + 0.025, base[1] + 0.025];
              return (
                <AirQualityMap
                  center={base}
                  zoom={12}
                  height="280px"
                  title="Corridor Exposure Comparison Map"
                  subtitle="Green: Metro / Low-Exposure Corridor · Amber: Secondary Residential · Red: Congested Arterial"
                  markers={[
                    { lat: origin[0], lng: origin[1], title: 'Origin (Home)', color: '#38bdf8', radius: 9 },
                    { lat: dest[0], lng: dest[1], title: 'Destination (College / Work)', color: '#10b981', radius: 9 },
                  ]}
                  polylines={[
                    {
                      positions: [origin, base, dest],
                      color: '#ef4444',
                      weight: 5,
                      popup: 'Main Arterial Highway (Higher roadside PM2.5/NO2)',
                    },
                    {
                      positions: [origin, [base[0] + 0.015, base[1] - 0.012], dest],
                      color: '#f59e0b',
                      weight: 4,
                      dashArray: '6 6',
                      popup: 'Secondary Residential Corridor',
                    },
                    {
                      positions: [origin, [base[0] - 0.015, base[1] + 0.014], dest],
                      color: '#10b981',
                      weight: 6,
                      popup: 'Metro / Low-Exposure Corridor',
                    },
                  ]}
                />
              );
            })()}
          </div>
        )}
      </div>
    </div>
  );
}
