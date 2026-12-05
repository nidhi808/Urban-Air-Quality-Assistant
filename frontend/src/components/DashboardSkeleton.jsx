import React from 'react';

function Bone({ className = '' }) {
  return <div className={`animate-pulse rounded-xl bg-slate-800/75 ${className}`} />;
}

export default function DashboardSkeleton() {
  return (
    <div
      role="status"
      aria-busy="true"
      aria-label="Loading live air quality, weather, and household plan"
      className="space-y-6"
    >
      <span className="sr-only">
        Loading live air quality, weather, and personalized household plan...
      </span>

      {/* Hero NAQI Banner + Side Mini Map Skeleton */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-8 rounded-2xl border border-slate-800 bg-slate-900/75 p-6 space-y-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="space-y-2">
              <Bone className="h-6 w-52" />
              <Bone className="h-3.5 w-72" />
            </div>
            <Bone className="h-7 w-28 rounded-full" />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-5 items-center">
            <div className="flex items-center gap-4">
              <Bone className="h-24 w-24 rounded-2xl shrink-0" />
              <div className="space-y-2.5 flex-1">
                <Bone className="h-6 w-32" />
                <Bone className="h-3.5 w-44" />
                <Bone className="h-3 w-36" />
              </div>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <Bone className="h-16 w-full" />
              <Bone className="h-16 w-full" />
              <Bone className="h-16 w-full" />
              <Bone className="h-16 w-full" />
            </div>
          </div>

          <Bone className="h-3 w-full rounded-full" />
        </div>

        <div className="lg:col-span-4 rounded-2xl border border-slate-800 bg-slate-900/75 p-4 min-h-[290px] flex flex-col justify-between">
          <Bone className="h-5 w-40" />
          <Bone className="h-56 w-full my-3" />
          <Bone className="h-3 w-48" />
        </div>
      </div>

      {/* 6 Major Air Pollutants Skeleton */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <Bone className="h-4 w-56" />
          <Bone className="h-3.5 w-28" />
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {Array.from({ length: 6 }).map((_, idx) => (
            <div
              key={idx}
              className="rounded-xl border border-slate-800 bg-slate-900/75 p-4 flex items-center justify-between"
            >
              <div className="space-y-2">
                <Bone className="h-3.5 w-24" />
                <Bone className="h-3 w-32" />
              </div>
              <div className="space-y-1.5 text-right">
                <Bone className="h-6 w-14 ml-auto" />
                <Bone className="h-3 w-10 ml-auto" />
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* Historical Chart + ML Forecast Row Skeleton */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-8 rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <Bone className="h-5 w-60" />
            <div className="flex gap-2">
              <Bone className="h-8 w-20" />
              <Bone className="h-8 w-24" />
              <Bone className="h-8 w-28" />
            </div>
          </div>
          <Bone className="h-64 w-full" />
        </div>

        <div className="lg:col-span-4 rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-4">
          <Bone className="h-5 w-44" />
          <div className="grid grid-cols-3 gap-2.5">
            <Bone className="h-20 w-full" />
            <Bone className="h-20 w-full" />
            <Bone className="h-20 w-full" />
          </div>
          <Bone className="h-14 w-full" />
        </div>
      </div>
    </div>
  );
}
