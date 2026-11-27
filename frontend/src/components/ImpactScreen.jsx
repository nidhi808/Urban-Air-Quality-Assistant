import React from 'react';
import { BarChart3, Lock, LogIn, RotateCcw } from 'lucide-react';

export default function ImpactScreen({ impact, onResetImpact, user, onOpenAuth }) {
  if (!user) {
    return (
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-8 text-center space-y-4">
        <div className="inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-sky-500/15 border border-sky-500/30 text-sky-400 mx-auto">
          <Lock className="w-6 h-6" />
        </div>
        <h2 className="text-lg font-bold text-white">Sign In Required for Personal Impact History</h2>
        <p className="text-sm text-slate-400 max-w-md mx-auto">
          Action logs and personal impact summaries are private to each authenticated user account.
        </p>
        <div className="flex justify-center gap-3">
          <button
            type="button"
            onClick={() => onOpenAuth?.('login')}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-sm cursor-pointer"
          >
            <LogIn className="w-4 h-4" />
            Sign In
          </button>
          <button
            type="button"
            onClick={() => onOpenAuth?.('register')}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-xl bg-slate-800 hover:bg-slate-700 text-white font-semibold text-sm border border-slate-700 cursor-pointer"
          >
            Create Account
          </button>
        </div>
      </div>
    );
  }

  if (!impact) return null;

  const cards = [
    {
      label: 'Actions Completed',
      value: impact.has_sufficient_data ? impact.actions_completed : '--',
      sub: 'Verified user-logged actions',
    },
    {
      label: 'Est. Exposure Change',
      value:
        impact.has_sufficient_data && impact.exposure_change_pct != null
          ? `-${impact.exposure_change_pct}%`
          : '--',
      sub: 'Baseline vs. adjusted daily schedule',
    },
    {
      label: 'High-Pollution Time Mitigated',
      value:
        impact.has_sufficient_data && impact.high_pollution_hours_avoided != null
          ? `${impact.high_pollution_hours_avoided} h`
          : '--',
      sub:
        impact.has_sufficient_data && impact.high_pollution_hours_avoided == null
          ? 'Unavailable (enter duration minutes when logging)'
          : 'User-logged outdoor/indoor protection duration',
    },
    {
      label: 'Est. CO2e Avoided',
      value:
        impact.has_sufficient_data && impact.co2e_avoided_kg != null
          ? `${impact.co2e_avoided_kg} kg`
          : '--',
      sub:
        impact.has_sufficient_data && impact.co2e_avoided_kg == null
          ? 'Not applicable or awaiting transport/idling inputs'
          : 'ARAI / CEA / IPCC emission factors',
    },
  ];

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 flex flex-wrap items-center justify-between gap-4">
        <div>
          <h2 className="text-lg font-bold text-white flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-sky-400" />
            Personal Impact Intelligence Dashboard
          </h2>
          <p className="text-xs text-slate-400 mt-1">{impact.disclosure}</p>
        </div>

        {impact.has_sufficient_data && (
          <button
            onClick={onResetImpact}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-xs text-slate-200 border border-slate-700 cursor-pointer"
          >
            <RotateCcw className="w-3.5 h-3.5" />
            Reset Logs
          </button>
        )}
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {cards.map((c) => (
          <div key={c.label} className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5">
            <div className="text-xs text-slate-400">{c.label}</div>
            <div className="mt-2 text-3xl font-bold text-white">{c.value}</div>
            <div className="mt-1 text-[11px] text-slate-500">{c.sub}</div>
          </div>
        ))}
      </div>

      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-3">
        <h3 className="text-sm font-semibold text-white">Transparent Calculation Breakdown</h3>
        {impact.calculation_breakdowns?.length > 0 ? (
          <ul className="space-y-2 text-sm text-slate-300">
            {impact.calculation_breakdowns.map((line, i) => (
              <li key={i} className="rounded-lg bg-slate-950/70 border border-slate-800 px-3 py-2 text-xs">
                {line}
              </li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-slate-400">
            No completed actions logged yet. Visit the <strong>Sustainable Alternatives</strong> tab and log an action to see exact exposure and CO2e math here.
          </p>
        )}
      </div>
    </div>
  );
}
