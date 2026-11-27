import React from 'react';
import { Fan, Flame, Home, Lock, LogIn, Wind } from 'lucide-react';

export default function IndoorScreen({ profile, onSaveProfile, plan, user, onOpenAuth }) {
  if (!profile || !plan) return null;
  const indoor = plan.indoor_assessment;

  const updateField = (key, value) => {
    onSaveProfile({ ...profile, [key]: value });
  };

  return (
    <div className="space-y-6">
      {!user && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-3 flex flex-wrap items-center justify-between gap-3 text-xs text-amber-100">
          <span>
            You are viewing a local session preview. Sign in or register to save household settings to your private account.
          </span>
          <button
            type="button"
            onClick={() => onOpenAuth?.('login')}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold cursor-pointer"
          >
            <LogIn className="w-3.5 h-3.5" />
            Sign In / Register
          </button>
        </div>
      )}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Household Controls */}
        <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-4">
          <h3 className="text-base font-semibold text-white flex items-center gap-2">
            <Home className="w-4 h-4 text-sky-400" />
            Your Household Indoor Profile
          </h3>

          <div className="space-y-3 text-sm">
            <div>
              <label className="text-xs text-slate-400 block mb-1">Cooking Fuel</label>
              <select
                value={profile.cooking_fuel}
                onChange={(e) => updateField('cooking_fuel', e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
              >
                <option value="lpg">LPG / Piped Gas</option>
                <option value="electric_induction">Electric / Induction</option>
                <option value="mixed">Mixed Gas + Other</option>
                <option value="biomass">Biomass / Solid Fuel</option>
              </select>
            </div>

            <div>
              <label className="text-xs text-slate-400 block mb-1">Road Proximity</label>
              <select
                value={profile.road_proximity}
                onChange={(e) => updateField('road_proximity', e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
              >
                <option value="main_road">Main Road / Heavy Traffic</option>
                <option value="moderate_street">Moderate Street</option>
                <option value="quiet_residential">Quiet Residential Lane</option>
              </select>
            </div>

            <div>
              <label className="text-xs text-slate-400 block mb-1">Mitigation Budget Tier</label>
              <select
                value={profile.budget_tier}
                onChange={(e) => updateField('budget_tier', e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
              >
                <option value="free">Free (Behavioral & Timing Only)</option>
                <option value="low">Low-Cost (Masks, DIY Box-Fan Filter)</option>
                <option value="medium">Medium (Exhaust / Induction)</option>
                <option value="high">Higher Investment (Certified HEPA)</option>
              </select>
            </div>

            <div className="space-y-2 pt-1">
              {[
                ['has_kitchen_exhaust', 'Externally vented kitchen exhaust'],
                ['burns_incense_or_coils', 'Burns incense / agarbatti / mosquito coils'],
                ['has_air_purifier', 'Owns a HEPA air purifier'],
              ].map(([key, label]) => (
                <label key={key} className="flex items-center gap-2.5 text-xs text-slate-200 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={Boolean(profile[key])}
                    onChange={(e) => updateField(key, e.target.checked)}
                    className="rounded border-slate-600 bg-slate-950 text-sky-500"
                  />
                  {label}
                </label>
              ))}
            </div>
          </div>

          {/* Hardware IoT Device Ingestion Notice (Browser submission disabled for security) */}
          <div className="border-t border-slate-800 pt-3 space-y-2">
            <div className="text-xs font-medium text-slate-300 flex items-center gap-1.5">
              <Lock className="w-3.5 h-3.5 text-amber-400" />
              Hardware Indoor PM2.5 Sensor (ESP32 / Monitor)
            </div>
            <div className="flex gap-2">
              <input
                type="number"
                disabled
                readOnly
                value=""
                placeholder="Direct browser sensor entry disabled"
                className="flex-1 rounded-lg bg-slate-950/60 border border-slate-800 px-3 py-1.5 text-xs text-slate-500 cursor-not-allowed"
              />
              <button
                type="button"
                disabled
                className="px-3 py-1.5 rounded-lg bg-slate-900 text-xs text-slate-500 border border-slate-800 cursor-not-allowed"
              >
                Device Auth Only
              </button>
            </div>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              IoT ingestion requires an authenticated physical device submitting directly to{' '}
              <code className="text-slate-300">/api/iot/indoor</code> with a server-side device token.
              Browser secrets are never bundled into the web app.
            </p>
          </div>
        </div>

        {/* Indoor Intelligence Output */}
        <div className="lg:col-span-2 rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-5">
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div className="space-y-2">
              {indoor.is_sensor_measured && indoor.measured_indoor_pm25_ug_m3 != null ? (
                <div className="flex flex-wrap items-center gap-6">
                  <div>
                    <div className="text-xs text-emerald-300 uppercase tracking-wide font-semibold">
                      Measured Current Indoor Sensor
                    </div>
                    <div className="mt-1 flex items-baseline gap-2.5">
                      <span className="text-4xl font-bold text-white">{indoor.measured_indoor_pm25_ug_m3}</span>
                      <span className="text-sm text-slate-400">µg/m³ PM2.5</span>
                      <span className={`px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                        indoor.indoor_risk_category === 'High'
                          ? 'bg-red-500/20 text-red-300'
                          : indoor.indoor_risk_category === 'Elevated'
                          ? 'bg-orange-500/20 text-orange-300'
                          : 'bg-emerald-500/20 text-emerald-300'
                      }`}>
                        {indoor.indoor_risk_category} Risk
                      </span>
                    </div>
                  </div>
                  <div className="rounded-xl bg-slate-950/70 border border-slate-800 px-3.5 py-2">
                    <div className="text-[11px] text-sky-300 uppercase tracking-wide font-medium">
                      Modeled {indoor.physics_breakdown?.duration_hours ?? 1}h Scenario Forecast
                    </div>
                    <div className="text-xl font-bold text-white mt-0.5">
                      {indoor.predicted_indoor_pm25_ug_m3 ?? indoor.physics_breakdown?.predicted_indoor_pm25_ug_m3} µg/m³
                    </div>
                  </div>
                </div>
              ) : (
                <div>
                  <div className="text-xs text-slate-400 uppercase tracking-wide">
                    Predicted Indoor Scenario Concentration ({indoor.physics_breakdown?.duration_hours ?? 1}h ODE)
                  </div>
                  <div className="mt-1 flex items-baseline gap-3">
                    <span className="text-4xl font-bold text-white">
                      {indoor.predicted_indoor_pm25_ug_m3 ?? indoor.estimated_indoor_pm25}
                    </span>
                    <span className="text-sm text-slate-400">µg/m³ PM2.5</span>
                    <span className={`px-2.5 py-0.5 rounded-full text-xs font-semibold ${
                      indoor.indoor_risk_category === 'High'
                        ? 'bg-red-500/20 text-red-300'
                        : indoor.indoor_risk_category === 'Elevated'
                        ? 'bg-orange-500/20 text-orange-300'
                        : 'bg-emerald-500/20 text-emerald-300'
                    }`}>
                      {indoor.indoor_risk_category} Risk
                    </span>
                  </div>
                </div>
              )}
              <p className="text-xs text-slate-400">{indoor.sensor_note}</p>
            </div>
          </div>

          {/* Window Guidance */}
          <div className="rounded-xl border border-sky-500/30 bg-sky-500/10 p-4 space-y-1.5">
            <div className="flex items-center gap-2 text-sm font-semibold text-sky-300">
              <Wind className="w-4 h-4" />
              Window & Ventilation Guidance
            </div>
            <p className="text-sm text-slate-200">{indoor.window_guidance}</p>
            <div className="text-xs text-sky-200 pt-1">
              <span className="font-semibold">Best Ventilation Window(s):</span> {indoor.best_ventilation_windows.join(' · ')}
            </div>
          </div>

          {/* Physics Mass-Balance Scenario Breakdown */}
          {indoor.physics_breakdown && (
            <div className="rounded-xl border border-slate-800 bg-slate-950/70 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <span className="text-xs font-semibold text-white">
                  Indoor Air Quality — Physics-Based Scenario Estimator
                </span>
                <span className="text-[11px] px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-amber-300">
                  {indoor.physics_breakdown.confidence_indicator}
                </span>
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
                <div className="rounded-lg bg-slate-900 border border-slate-800 p-2.5">
                  <div className="text-slate-400">Initial Carryover</div>
                  <div className="text-slate-200 font-bold mt-0.5">
                    +{indoor.physics_breakdown.initial_indoor_contribution_ug_m3} µg/m³
                  </div>
                </div>
                <div className="rounded-lg bg-slate-900 border border-slate-800 p-2.5">
                  <div className="text-slate-400">Outdoor Infiltration</div>
                  <div className="text-white font-bold mt-0.5">
                    +{indoor.physics_breakdown.outdoor_infiltration_contribution_ug_m3} µg/m³
                  </div>
                </div>
                <div className="rounded-lg bg-slate-900 border border-slate-800 p-2.5">
                  <div className="text-slate-400">Indoor Sources (S/V)</div>
                  <div className="text-amber-300 font-bold mt-0.5">
                    +{indoor.physics_breakdown.indoor_source_contribution_ug_m3} µg/m³
                  </div>
                </div>
                <div className="rounded-lg bg-slate-900 border border-slate-800 p-2.5">
                  <div className="text-slate-400">Illustrative Range</div>
                  <div className="text-sky-300 font-bold mt-0.5">
                    {indoor.physics_breakdown.uncertainty_range_ug_m3?.[0]}–{indoor.physics_breakdown.uncertainty_range_ug_m3?.[1]} µg/m³
                  </div>
                </div>
              </div>

              <div className="rounded-lg bg-emerald-500/5 border border-emerald-500/20 p-3 flex flex-wrap items-center justify-between gap-2 text-xs">
                <div>
                  <div className="text-emerald-300 font-semibold">
                    Estimated purifier benefit vs. no-purifier scenario
                  </div>
                  <div className="text-[11px] text-slate-400 mt-0.5">
                    This is a separate scenario comparison, not an additional term in the concentration breakdown.
                  </div>
                </div>
                <div className="text-base font-bold text-emerald-300">
                  -{indoor.physics_breakdown.filtration_benefit_ug_m3} µg/m³
                </div>
              </div>

              <div className="text-[11px] font-mono text-slate-400 bg-slate-900/80 border border-slate-800 rounded px-2.5 py-1.5">
                {indoor.physics_breakdown.equation}
              </div>

              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[10px]">
                {Object.entries(indoor.physics_breakdown.parameters || {}).map(([k, meta]) => (
                  <div key={k} className="rounded bg-slate-900/60 border border-slate-800/80 p-2">
                    <div className="text-slate-400 truncate">{k.replace(/_/g, ' ')}</div>
                    <div className="text-white font-semibold">{String(meta.value)}</div>
                    <div className="text-sky-400/90 capitalize">{String(meta.status).replace(/_/g, ' ')}</div>
                  </div>
                ))}
              </div>

              <p className="text-[11px] text-slate-400">{indoor.physics_breakdown.assumptions}</p>
              <p className="text-[11px] text-slate-500">{indoor.physics_breakdown.limitations}</p>
            </div>
          )}

          {/* Identified Indoor Sources */}
          <div>
            <div className="text-xs font-semibold text-slate-400 uppercase tracking-wide mb-2 flex items-center gap-1.5">
              <Flame className="w-3.5 h-3.5 text-amber-400" />
              Likely Indoor Pollution Drivers
            </div>
            <div className="flex flex-wrap gap-2">
              {indoor.dominant_sources.map((src, i) => (
                <span key={i} className="text-xs px-3 py-1 rounded-full bg-slate-950 border border-slate-800 text-slate-200">
                  {src}
                </span>
              ))}
            </div>
          </div>

          {/* Actionable Hacks */}
          <div className="space-y-2.5">
            <div className="text-xs font-semibold text-slate-400 uppercase tracking-wide flex items-center gap-1.5">
              <Fan className="w-3.5 h-3.5 text-emerald-400" />
              Household-Specific Indoor Hacks
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {indoor.recommendations.map((rec, i) => (
                <div key={i} className="rounded-xl bg-slate-950/70 border border-slate-800 p-3.5 space-y-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-semibold text-white">{rec.title}</span>
                    <span className="text-[10px] font-semibold px-2 py-0.5 rounded bg-emerald-500/20 text-emerald-300">
                      {rec.tier}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400">{rec.detail}</p>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
