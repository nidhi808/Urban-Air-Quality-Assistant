import React, { useState } from 'react';
import { CheckCircle2, Leaf, Sparkles } from 'lucide-react';

const GOAL_BADGE = {
  exposure: { label: 'Reduces Your Exposure', cls: 'bg-sky-500/20 text-sky-300 border-sky-500/30' },
  emission: { label: 'Reduces Emissions', cls: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/30' },
  both: { label: 'Exposure + Emissions', cls: 'bg-teal-500/20 text-teal-300 border-teal-500/30' },
};

export default function SustainableScreen({ plan, onLogAction }) {
  const [filterTier, setFilterTier] = useState('all');
  const [loggedId, setLoggedId] = useState(null);

  if (!plan) return null;

  const items = plan.sustainable_catalog.filter(
    (item) => filterTier === 'all' || item.budget_tier === filterTier
  );

  const handleCommit = async (item) => {
    await onLogAction({
      action_id: item.action_id,
      trips_or_occurrences: 1,
      distance_km: 10,
      replaced_mode: 'petrol_car',
      chosen_mode: 'metro',
    });
    setLoggedId(item.action_id);
    setTimeout(() => setLoggedId(null), 2500);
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
            Separates personal exposure reduction from community CO2e emission reduction—without assuming expensive equipment.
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

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {items.map((item) => {
          const g = GOAL_BADGE[item.goal_type] || GOAL_BADGE.both;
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
                    <span className="font-semibold">Est. CO2e Savings:</span> {item.estimated_co2e_kg_per_week} kg/week
                  </div>
                  <div className="text-slate-400">
                    <span className="font-semibold">Calculation Basis:</span> {item.how_calculated}
                  </div>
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
