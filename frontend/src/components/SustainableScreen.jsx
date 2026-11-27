import React, { useState } from 'react';
import { CheckCircle2, Leaf, Sparkles } from 'lucide-react';
import {
  TRANSPORT_ACTIONS,
  buildActionLogPayload,
  defaultFormForAction,
} from '../utils/sustainableActionPayload';

const GOAL_BADGE = {
  exposure: { label: 'Reduces Your Exposure', cls: 'bg-sky-500/20 text-sky-300 border-sky-500/30' },
  emission: { label: 'Reduces Emissions', cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30' },
  both: { label: 'Exposure + Emissions', cls: 'bg-teal-500/20 text-teal-300 border-teal-500/30' },
};

const REPLACED_TRANSPORT_OPTIONS = [
  { value: 'petrol_car', label: 'Petrol Car (0.171 kg/pkm)' },
  { value: 'diesel_car', label: 'Diesel Car (0.165 kg/pkm)' },
  { value: 'auto_rickshaw', label: 'Auto Rickshaw (0.082 kg/pkm)' },
  { value: 'two_wheeler', label: 'Two-Wheeler (0.062 kg/pkm)' },
  { value: 'bus', label: 'Bus (0.045 kg/pkm)' },
];

const CHOSEN_TRANSPORT_OPTIONS = [
  { value: 'metro', label: 'Metro (0.028 kg/pkm)' },
  { value: 'train', label: 'Suburban Train (0.025 kg/pkm)' },
  { value: 'bus', label: 'Bus (0.045 kg/pkm)' },
  { value: 'walk', label: 'Walk (0.000 kg/pkm)' },
  { value: 'cycle', label: 'Cycle (0.000 kg/pkm)' },
];

const IDLING_VEHICLE_OPTIONS = [
  { value: 'petrol_car', label: 'Petrol Car (0.027 kg/min)' },
  { value: 'diesel_car', label: 'Diesel Car (0.024 kg/min)' },
  { value: 'auto_rickshaw', label: 'Auto Rickshaw (0.012 kg/min)' },
  { value: 'two_wheeler', label: 'Two-Wheeler (0.008 kg/min)' },
  { value: 'bus', label: 'Bus (0.075 kg/min)' },
];

export default function SustainableScreen({ plan, onLogAction, user, onOpenAuth }) {
  const [filterTier, setFilterTier] = useState('all');
  const [loggedId, setLoggedId] = useState(null);
  const [authBlockedMsg, setAuthBlockedMsg] = useState('');
  const [formErrors, setFormErrors] = useState({});
  const [inputsByAction, setInputsByAction] = useState({});

  if (!plan) return null;

  const items = plan.sustainable_catalog.filter(
    (item) => filterTier === 'all' || item.budget_tier === filterTier
  );

  const getForm = (actionId) => inputsByAction[actionId] || defaultFormForAction(actionId);

  const updateField = (actionId, field, value) => {
    setFormErrors((prev) => ({ ...prev, [actionId]: '' }));
    setInputsByAction((prev) => ({
      ...prev,
      [actionId]: { ...getForm(actionId), [field]: value },
    }));
  };

  const handleCommit = async (item) => {
    setAuthBlockedMsg('');
    setFormErrors((prev) => ({ ...prev, [item.action_id]: '' }));
    if (!user) {
      setAuthBlockedMsg('Please sign in or register to log completed actions to your personal account.');
      onOpenAuth?.('login');
      return;
    }
    const { payload, error: validationError } = buildActionLogPayload(
      item.action_id,
      getForm(item.action_id)
    );
    if (validationError || !payload) {
      setFormErrors((prev) => ({ ...prev, [item.action_id]: validationError || 'Invalid inputs.' }));
      return;
    }

    try {
      const ok = await onLogAction(payload);
      if (ok === true) {
        setLoggedId(item.action_id);
        setTimeout(() => setLoggedId(null), 2500);
      } else {
        setAuthBlockedMsg('Session authentication required to log actions.');
      }
    } catch (err) {
      setAuthBlockedMsg(err?.message || 'Unable to log action.');
    }
  };

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <Leaf className="w-5 h-5 text-emerald-400" />
            Budget-Aware Sustainable Alternatives
          </h2>
          <p className="text-xs text-slate-400 mt-1">
            Separates personal exposure reduction from CO2e emission reduction and computes impact strictly from your entered inputs.
          </p>
        </div>

        <div className="flex flex-wrap gap-1.5">
          {['all', 'free', 'low', 'medium', 'high'].map((tier) => (
            <button
              key={tier}
              onClick={() => setFilterTier(tier)}
              className={`px-3 py-1.5 rounded-lg text-xs font-medium capitalize transition cursor-pointer ${
                filterTier === tier
                  ? 'bg-emerald-500 text-slate-950 font-semibold'
                  : 'bg-slate-950 text-slate-300 border border-slate-800 hover:bg-slate-800'
              }`}
            >
              {tier === 'all' ? 'All Tiers' : tier === 'high' ? 'Higher Investment' : `${tier} Cost`}
            </button>
          ))}
        </div>
      </div>

      {authBlockedMsg && (
        <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          {authBlockedMsg}
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {items.map((item) => {
          const g = GOAL_BADGE[item.goal_type] || GOAL_BADGE.both;
          const form = getForm(item.action_id);
          const isTransport = TRANSPORT_ACTIONS.has(item.action_id);
          const isIdling = item.action_id === 'no_vehicle_idling';
          const co2Label =
            item.estimated_co2e_kg_per_week != null
              ? `${item.estimated_co2e_kg_per_week} kg/week (illustrative baseline)`
              : item.action_id === 'induction_cooking_upgrade'
                ? 'Not fixed (depends on electricity grid mix)'
                : 'Not applicable (exposure-focused action)';

          return (
            <div key={item.action_id} className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 flex flex-col justify-between space-y-4">
              <div className="space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-[11px] font-semibold uppercase px-2.5 py-0.5 rounded-full bg-slate-800 text-slate-200 border border-slate-700">
                    {item.budget_tier === 'high' ? 'Higher Investment' : `${item.budget_tier} tier`}
                  </span>
                  <span className={`text-[11px] font-medium px-2.5 py-0.5 rounded-full border ${g.cls}`}>
                    {g.label}
                  </span>
                </div>

                <h3 className="text-base font-semibold text-white">{item.title}</h3>
                <p className="text-sm text-slate-300">{item.description}</p>

                <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 space-y-1 text-xs">
                  <div className="text-sky-300">
                    <span className="font-semibold">Exposure Impact:</span> {item.estimated_exposure_reduction_note}
                  </div>
                  <div className="text-emerald-300">
                    <span className="font-semibold">Ref. CO2e Savings:</span> {co2Label}
                  </div>
                  <div className="text-slate-400">
                    <span className="font-semibold">Calculation Basis:</span> {item.how_calculated}
                  </div>
                </div>

                <div className="rounded-xl bg-slate-950/60 border border-slate-800 p-3 space-y-2.5 text-xs">
                  <div className="grid grid-cols-2 gap-2">
                    <label className="space-y-1">
                      <span className="text-slate-400 block">
                        {isTransport ? 'Trips (count)' : 'Occurrences (count)'}
                      </span>
                      <input
                        type="number"
                        min="1"
                        max="1000"
                        step="1"
                        value={form.trips_or_occurrences}
                        onChange={(e) => updateField(item.action_id, 'trips_or_occurrences', e.target.value)}
                        className="w-full rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-white"
                      />
                    </label>

                    {isTransport ? (
                      <label className="space-y-1">
                        <span className="text-slate-400 block">Trip distance (km)</span>
                        <input
                          type="number"
                          min="0"
                          max="500"
                          step="0.1"
                          placeholder="e.g. 12"
                          value={form.distance_km}
                          onChange={(e) => updateField(item.action_id, 'distance_km', e.target.value)}
                          className="w-full rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-white"
                        />
                      </label>
                    ) : (
                      <label className="space-y-1">
                        <span className="text-slate-400 block">
                          {isIdling ? 'Idling avoided (min)' : 'Duration mitigated (min)'}
                        </span>
                        <input
                          type="number"
                          min="0"
                          max="1440"
                          step="1"
                          placeholder={isIdling ? 'e.g. 10' : 'e.g. 45'}
                          value={form.duration_minutes}
                          onChange={(e) => updateField(item.action_id, 'duration_minutes', e.target.value)}
                          className="w-full rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1.5 text-white"
                        />
                      </label>
                    )}
                  </div>

                  {isTransport && (
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
                      <label className="space-y-1">
                        <span className="text-slate-400 block">Replaced mode</span>
                        <select
                          value={form.replaced_mode}
                          onChange={(e) => updateField(item.action_id, 'replaced_mode', e.target.value)}
                          className="w-full rounded-lg bg-slate-900 border border-slate-700 px-2 py-1.5 text-white"
                        >
                          {REPLACED_TRANSPORT_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>{opt.label}</option>
                          ))}
                        </select>
                      </label>
                      <label className="space-y-1">
                        <span className="text-slate-400 block">Chosen mode</span>
                        <select
                          value={form.chosen_mode}
                          onChange={(e) => updateField(item.action_id, 'chosen_mode', e.target.value)}
                          className="w-full rounded-lg bg-slate-900 border border-slate-700 px-2 py-1.5 text-white"
                        >
                          {CHOSEN_TRANSPORT_OPTIONS.map((opt) => (
                            <option key={opt.value} value={opt.value}>{opt.label}</option>
                          ))}
                        </select>
                      </label>
                      <label className="space-y-1">
                        <span className="text-slate-400 block">Trip duration (min, opt)</span>
                        <input
                          type="number"
                          min="0"
                          max="1440"
                          step="1"
                          placeholder="optional"
                          value={form.duration_minutes}
                          onChange={(e) => updateField(item.action_id, 'duration_minutes', e.target.value)}
                          className="w-full rounded-lg bg-slate-900 border border-slate-700 px-2 py-1.5 text-white"
                        />
                      </label>
                    </div>
                  )}

                  {isIdling && (
                    <label className="space-y-1 block">
                      <span className="text-slate-400 block">Vehicle type</span>
                      <select
                        value={form.replaced_mode}
                        onChange={(e) => updateField(item.action_id, 'replaced_mode', e.target.value)}
                        className="w-full rounded-lg bg-slate-900 border border-slate-700 px-2 py-1.5 text-white"
                      >
                        {IDLING_VEHICLE_OPTIONS.map((opt) => (
                          <option key={opt.value} value={opt.value}>{opt.label}</option>
                        ))}
                      </select>
                    </label>
                  )}

                  {!isTransport && !isIdling && (
                    <p className="text-[11px] text-slate-400">
                      Exposure-focused action: logs mitigated exposure minutes only (no transport CO2e claimed).
                    </p>
                  )}

                  {formErrors[item.action_id] && (
                    <p className="text-[11px] text-amber-300">{formErrors[item.action_id]}</p>
                  )}
                </div>
              </div>

              <button
                onClick={() => handleCommit(item)}
                className="w-full py-2 rounded-xl bg-emerald-500/15 hover:bg-emerald-500/25 border border-emerald-500/40 text-emerald-300 text-sm font-semibold flex items-center justify-center gap-2 transition cursor-pointer"
              >
                {loggedId === item.action_id ? (
                  <>
                    <CheckCircle2 className="w-4 h-4" /> Logged to Personal Impact!
                  </>
                ) : (
                  <>
                    <Sparkles className="w-4 h-4" /> Log Completed Action
                  </>
                )}
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
