import React from 'react';

const CATEGORY_STYLES = {
  Good: 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40',
  Satisfactory: 'bg-lime-500/20 text-lime-300 border-lime-500/40',
  Moderate: 'bg-amber-500/20 text-amber-300 border-amber-500/40',
  Poor: 'bg-orange-500/20 text-orange-300 border-orange-500/40',
  'Very Poor': 'bg-red-500/20 text-red-300 border-red-500/40',
  Severe: 'bg-rose-900/50 text-rose-200 border-rose-500/60',
  Unavailable: 'bg-slate-800 text-slate-300 border-slate-700',
};

const FRESHNESS_STYLES = {
  live: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  delayed: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
  forecast: 'bg-sky-500/15 text-sky-300 border-sky-500/30',
  unavailable: 'bg-slate-800 text-slate-400 border-slate-700',
};

export function NaqiBadge({ category }) {
  const cls = CATEGORY_STYLES[category] || CATEGORY_STYLES.Unavailable;
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-semibold border ${cls}`}>
      {category}
    </span>
  );
}

export function FreshnessBadge({ freshness, sourceTier }) {
  const cls = FRESHNESS_STYLES[freshness] || FRESHNESS_STYLES.unavailable;
  const labelMap = {
    live: 'Live Ground Reading',
    delayed: 'Delayed Reading',
    forecast: 'Model Estimate (CAMS)',
    unavailable: 'Unavailable',
  };
  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-medium border ${cls}`}>
      <span className="h-1.5 w-1.5 rounded-full bg-current" />
      {labelMap[freshness] || freshness}
      {sourceTier === 'ground_station' && freshness !== 'forecast' ? ' · Verified Station' : ''}
    </span>
  );
}
