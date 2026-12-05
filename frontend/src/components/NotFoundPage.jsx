import React from 'react';
import { ArrowLeft, Compass } from 'lucide-react';

export default function NotFoundPage({ currentPath, onGoHome }) {
  return (
    <section
      aria-labelledby="not-found-heading"
      className="my-10 mx-auto max-w-xl rounded-2xl border border-slate-800 bg-slate-900/80 p-8 text-center shadow-2xl space-y-5"
    >
      <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl border border-rose-500/30 bg-rose-500/15 text-rose-300">
        <Compass className="h-7 w-7" />
      </div>

      <div className="space-y-2">
        <span className="inline-block rounded-full border border-rose-500/40 bg-rose-500/10 px-3 py-0.5 text-xs font-semibold uppercase tracking-wider text-rose-300">
          404 · Page Not Found
        </span>
        <h2 id="not-found-heading" className="text-2xl font-bold text-white">
          This route does not exist
        </h2>
        <p className="text-sm text-slate-400">
          No view is configured for{' '}
          <code className="rounded bg-slate-950 px-1.5 py-0.5 text-xs text-sky-300 border border-slate-800">
            {currentPath || '/'}
          </code>
          . Return to the main VayuMitra dashboard to inspect live air quality and household plans.
        </p>
      </div>

      <div className="flex flex-wrap items-center justify-center gap-3 pt-2">
        <button
          type="button"
          onClick={onGoHome}
          className="inline-flex items-center gap-2 rounded-xl bg-sky-500 hover:bg-sky-400 px-5 py-2.5 text-sm font-semibold text-slate-950 transition cursor-pointer"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to Air Quality Dashboard
        </button>
      </div>
    </section>
  );
}
