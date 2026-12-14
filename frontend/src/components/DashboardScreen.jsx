import React, { useEffect, useRef, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  BarChart2,
  ChevronRight,
  CloudSun,
  Cpu,
  Droplets,
  LineChart as LineChartIcon,
  RefreshCw,
  Thermometer,
  TrendingUp,
  Wind,
} from 'lucide-react';
import { api } from '../api';
import { FreshnessBadge, NaqiBadge } from './AqiBadge';
import AirQualityMap from './AirQualityMap';
import { classifyForecastModel, formatHorizonDisplay } from '../utils/forecastIdentity';
import {
  describePollutantStatus,
  formatPollutantValue,
  resolveTrendLocation,
} from '../utils/dataIntegrity';

const CITY_CENTERS = {
  mumbai: [19.076, 72.8777],
  delhi: [28.6139, 77.209],
  pune: [18.5204, 73.8567],
  bengaluru: [12.9716, 77.5946],
  nashik: [19.9975, 73.7898],
  thane: [19.2183, 72.9781],
  vasind: [19.4063, 73.261],
};

function getHeroTheme(category) {
  switch (category) {
    case 'Good':
      return {
        gradient: 'from-emerald-900/90 via-teal-950/90 to-slate-900/95 border-emerald-500/40',
        glow: 'text-emerald-300',
        pill: 'bg-emerald-500/20 text-emerald-200 border-emerald-400/40',
      };
    case 'Satisfactory':
      return {
        gradient: 'from-lime-900/75 via-emerald-950/85 to-slate-900/95 border-lime-500/35',
        glow: 'text-lime-300',
        pill: 'bg-lime-500/20 text-lime-200 border-lime-400/40',
      };
    case 'Moderate':
      return {
        gradient: 'from-amber-900/75 via-orange-950/85 to-slate-900/95 border-amber-500/40',
        glow: 'text-amber-300',
        pill: 'bg-amber-500/20 text-amber-200 border-amber-400/40',
      };
    case 'Poor':
      return {
        gradient: 'from-orange-900/80 via-rose-950/85 to-slate-900/95 border-orange-500/45',
        glow: 'text-orange-300',
        pill: 'bg-orange-500/25 text-orange-200 border-orange-400/40',
      };
    case 'Very Poor':
    case 'Severe':
      return {
        gradient: 'from-rose-900/85 via-red-950/90 to-slate-900/95 border-rose-500/50',
        glow: 'text-rose-300',
        pill: 'bg-rose-500/25 text-rose-200 border-rose-400/50',
      };
    default:
      return {
        gradient: 'from-slate-800/80 via-slate-900 to-slate-950 border-slate-700',
        glow: 'text-slate-200',
        pill: 'bg-slate-800 text-slate-300 border-slate-700',
      };
  }
}

function getPollutantStripe(key, val) {
  if (val == null) return 'border-l-slate-700';
  const limits = { pm25: [30, 60, 90], pm10: [50, 100, 250], no2: [40, 80, 180], so2: [40, 80, 380], co: [1, 2, 10], o3: [50, 100, 168] };
  const [g, m, p] = limits[key] || [50, 100, 200];
  if (val <= g) return 'border-l-emerald-400';
  if (val <= m) return 'border-l-lime-400';
  if (val <= p) return 'border-l-amber-400';
  return 'border-l-rose-500';
}

export default function DashboardScreen({ aq, cityId, mlMetrics, liveCoords, onSelectStation, onRefresh, refreshing }) {
  const [histDays, setHistDays] = useState(1);
  const [chartType, setChartType] = useState('line'); // line | bar
  const [histMetric, setHistMetric] = useState('naqi'); // naqi | pm25
  const [compareCity, setCompareCity] = useState('');
  const [historyData, setHistoryData] = useState(null);
  const [histLoading, setHistLoading] = useState(false);
  const [histError, setHistError] = useState('');
  const [monthlyData, setMonthlyData] = useState(null);
  const [monthlyLoading, setMonthlyLoading] = useState(false);
  const [monthlyError, setMonthlyError] = useState('');
  const [forecastChartKey, setForecastChartKey] = useState('pm25'); // pm25 | pm10 | no2 | naqi_estimate
  const [showFlags, setShowFlags] = useState(false);
  const fullMapRef = useRef(null);

  const trendLoc = resolveTrendLocation(aq, liveCoords, CITY_CENTERS);
  const coordLabel =
    trendLoc.lat != null && trendLoc.lon != null
      ? `${trendLoc.name} (${trendLoc.lat.toFixed(4)}°N, ${trendLoc.lon.toFixed(4)}°E)`
      : trendLoc.name;

  useEffect(() => {
    if (!aq) return;
    let active = true;
    setHistLoading(true);
    setHistError('');
    api
      .getHistory({
        cityId: cityId || aq.city_id,
        lat: trendLoc.lat,
        lon: trendLoc.lon,
        locationName: trendLoc.name,
        days: histDays,
        compareCityId: compareCity,
      })
      .then((res) => {
        if (!active) return;
        setHistoryData(res);
      })
      .catch((err) => {
        if (!active) return;
        setHistoryData(null);
        setHistError(err?.message || 'Could not load historical chart data.');
      })
      .finally(() => {
        if (active) setHistLoading(false);
      });
    return () => {
      active = false;
    };
  }, [aq?.city_id, aq?.latitude, aq?.longitude, cityId, trendLoc.lat, trendLoc.lon, trendLoc.name, histDays, compareCity]);

  useEffect(() => {
    if (!aq) return;
    let active = true;
    setMonthlyLoading(true);
    setMonthlyError('');
    api
      .getMonthlyTrends({
        cityId: cityId || aq.city_id,
        lat: trendLoc.lat,
        lon: trendLoc.lon,
        locationName: trendLoc.name,
      })
      .then((res) => {
        if (!active) return;
        setMonthlyData(res);
      })
      .catch((err) => {
        if (!active) return;
        setMonthlyData(null);
        setMonthlyError(err?.message || 'Could not load monthly trend data.');
      })
      .finally(() => {
        if (active) setMonthlyLoading(false);
      });
    return () => {
      active = false;
    };
  }, [aq?.city_id, aq?.latitude, aq?.longitude, cityId, trendLoc.lat, trendLoc.lon, trendLoc.name]);

  if (!aq) return null;

  const p = aq.pollutants || {};
  const w = aq.weather || {};
  const ml = aq.ml_forecast || {};
  const forecastMeta = classifyForecastModel(ml, aq);
  const effectiveThemeCategory =
    aq.naqi != null ? aq.naqi_category : aq.indicative_category || aq.naqi_category;
  const theme = getHeroTheme(effectiveThemeCategory);

  const activeScaleAqi = aq.naqi ?? aq.indicative_naqi;
  const scalePct = activeScaleAqi != null ? Math.min(98, Math.max(2, (activeScaleAqi / 500) * 100)) : 0;

  const mapCenter =
    trendLoc.lat != null && trendLoc.lon != null
      ? [trendLoc.lat, trendLoc.lon]
      : aq.station?.latitude && aq.station?.longitude
      ? [aq.station.latitude, aq.station.longitude]
      : [19.4063, 73.261];

  const mapMarkers = [
    ...(trendLoc.lat != null && trendLoc.lon != null && (liveCoords || (aq.station?.distance_km ?? 0) > 0.5)
      ? [
          {
            lat: trendLoc.lat,
            lng: trendLoc.lon,
            title: liveCoords ? 'Your Selected / GPS Location' : `Selected Location (${trendLoc.name})`,
            badge: trendLoc.name,
            detail: `Lat: ${trendLoc.lat.toFixed(4)}, Lon: ${trendLoc.lon.toFixed(4)}`,
            color: '#38bdf8',
            radius: 10,
          },
        ]
      : []),
    ...(aq.nearby_stations?.length > 0
      ? aq.nearby_stations.map((st, idx) => ({
          lat: st.latitude,
          lng: st.longitude,
          title: `${idx === 0 ? '★ Closest: ' : ''}${st.station_name}`,
          badge: `${st.freshness.toUpperCase()} · ${st.distance_km ?? '--'} km · NAQI ${st.naqi ?? '--'} (${st.naqi_category})`,
          detail: `PM2.5: ${st.pm25 ?? '--'} ug/m3 · Provider: ${st.provider}`,
          aqiLabel: st.naqi != null ? String(st.naqi) : st.pm25 != null ? `${Math.round(st.pm25)}` : '--',
          aqiValue: st.naqi ?? 100,
          isClosest: idx === 0,
          stationData: st,
        }))
      : [
          {
            lat: mapCenter[0],
            lng: mapCenter[1],
            title: aq.station?.station_name || aq.city_name,
            badge: `${aq.freshness.toUpperCase()} · NAQI ${aq.naqi ?? '--'} (${aq.naqi_category})`,
            detail: `PM2.5: ${p.pm25 ?? '--'} ug/m3 · PM10: ${p.pm10 ?? '--'} ug/m3`,
            aqiLabel: aq.naqi != null ? String(aq.naqi) : '--',
            aqiValue: aq.naqi ?? 100,
            isClosest: true,
          },
        ]),
  ];

  const pollutantCards = [
    { key: 'pm25', label: 'Particulate Matter (PM2.5)', value: p.pm25, unit: 'µg/m³', limit: 'CPCB 24h: 60' },
    { key: 'pm10', label: 'Particulate Matter (PM10)', value: p.pm10, unit: 'µg/m³', limit: 'CPCB 24h: 100' },
    { key: 'co', label: 'Carbon Monoxide (CO)', value: p.co, unit: 'mg/m³', limit: 'CPCB 8h: 2.0' },
    { key: 'so2', label: 'Sulfur Dioxide (SO2)', value: p.so2, unit: 'µg/m³', limit: 'CPCB 24h: 80' },
    { key: 'no2', label: 'Nitrogen Dioxide (NO2)', value: p.no2, unit: 'µg/m³', limit: 'CPCB 24h: 80' },
    { key: 'o3', label: 'Ozone (O3)', value: p.o3, unit: 'µg/m³', limit: 'CPCB 8h: 100' },
    ...(p.nh3 != null || p.averaging_windows?.nh3 === 'unverified_unit'
      ? [{ key: 'nh3', label: 'Ammonia (NH3)', value: p.nh3, unit: 'µg/m³', limit: 'CPCB 24h: 400' }]
      : []),
  ];

  const weatherCondition =
    (p.pm25 || 0) >= 90 ? 'Smoky Haze' : (w.cloud_cover_pct || 0) > 60 ? 'Cloudy' : (w.relative_humidity_pct || 0) > 70 ? 'Humid Mist' : 'Clear / Light Haze';

  const primarySeriesKey = histMetric === 'naqi' ? 'naqi' : 'pm25';
  const compareSeriesKey = histMetric === 'naqi' ? 'compare_naqi' : 'compare_pm25';

  return (
    <div className="space-y-6 animate-fade-up">
      {/* Breadcrumb + Status */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5 text-xs text-slate-400">
          <span>Dashboard</span>
          <ChevronRight className="w-3.5 h-3.5" />
          <span>{aq.country || 'India'}</span>
          <ChevronRight className="w-3.5 h-3.5" />
          <span>{aq.state}</span>
          {aq.district && (
            <>
              <ChevronRight className="w-3.5 h-3.5" />
              <span>{aq.district}</span>
            </>
          )}
          {aq.taluka && (
            <>
              <ChevronRight className="w-3.5 h-3.5" />
              <span>{aq.taluka}</span>
            </>
          )}
          <ChevronRight className="w-3.5 h-3.5" />
          <span className="text-white font-semibold">
            {aq.area || aq.city_name}
            {aq.pincode ? ` (${aq.pincode})` : ''}
          </span>
          <ChevronRight className="w-3.5 h-3.5" />
          <span className="text-sky-300">{aq.station?.station_name}</span>
        </div>

        <div className="flex items-center gap-2">
          <FreshnessBadge freshness={aq.freshness} sourceTier={aq.source_tier} />
          <button
            onClick={onRefresh}
            disabled={refreshing}
            className="inline-flex items-center gap-1.5 text-xs px-3 py-1.5 rounded-lg bg-slate-900 hover:bg-slate-800 text-slate-200 border border-slate-700 transition cursor-pointer disabled:opacity-50"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${refreshing ? 'animate-spin' : ''}`} />
            Refresh
          </button>
        </div>
      </div>

      {/* Alerts Banner */}
      {aq.alerts?.length > 0 && (
        <div className="rounded-2xl border border-amber-500/35 bg-gradient-to-r from-amber-500/15 via-orange-500/10 to-slate-900/80 p-4 space-y-1.5 shadow-lg">
          <div className="flex items-center gap-2 text-amber-300 font-semibold text-xs uppercase tracking-wider">
            <AlertTriangle className="w-4 h-4 shrink-0 animate-pulse-soft" />
            <span>Live Pollution &amp; Inversion Advisories</span>
          </div>
          <ul className="text-sm text-amber-50/90 space-y-1 list-disc list-inside">
            {aq.alerts.map((a, i) => (
              <li key={i}>{a}</li>
            ))}
          </ul>
        </div>
      )}

      {/* Hero Gradient Card (8 cols) + Compact Mini Map (4 cols) */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        <div className={`lg:col-span-8 rounded-2xl border bg-gradient-to-br ${theme.gradient} p-6 flex flex-col justify-between space-y-5 shadow-2xl transition-all duration-300`}>
          <div className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <div className="inline-flex items-center gap-2 text-xs font-medium text-slate-300">
                <span className="h-2 w-2 rounded-full bg-rose-400 animate-ping" />
                <span>
                  Station {aq.station?.distance_km != null ? `${aq.station.distance_km} km away` : ''} · Measured{' '}
                  {aq.last_measured_ist || 'N/A'}
                  {aq.age_minutes != null ? ` (${aq.age_minutes}m ago)` : ''}
                </span>
              </div>
              <div className="mt-3 flex flex-wrap items-center gap-5">
                <div>
                  <div className="text-xs uppercase tracking-wider text-slate-300/80 font-semibold">
                    {aq.naqi_basis === 'cams_model_estimate'
                      ? 'Estimated AQI (CAMS Model)'
                      : aq.naqi_basis === 'partial_estimate'
                      ? 'Partial AQI Estimate'
                      : 'Official CPCB NAQI'}
                  </div>
                  <div className={`text-6xl font-extrabold tracking-tight ${theme.glow}`}>
                    {aq.naqi ?? 'N/A'}
                  </div>
                </div>
                <div className="space-y-1.5">
                  <div className="text-xs text-slate-300">
                    {aq.naqi == null && aq.indicative_naqi != null ? 'Indicative Spot AQI' : 'Air Quality is'}
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className={`inline-block px-4 py-1.5 rounded-xl border text-base font-bold ${theme.pill}`}>
                      {aq.naqi != null
                        ? aq.naqi_category
                        : aq.indicative_naqi != null
                        ? `${aq.indicative_naqi} — ${aq.indicative_category} (Spot)`
                        : aq.naqi_category}
                    </span>
                    {aq.naqi == null && aq.indicative_naqi != null && (
                      <span className="text-[10px] px-2 py-0.5 rounded-md bg-amber-500/15 border border-amber-400/30 text-amber-200">
                        Non-official · Insufficient 24h samples
                      </span>
                    )}
                  </div>
                  <div className="text-xs text-slate-300">
                    {p.averaging_windows?.pm25 === '24h_avg' || !p.averaging_windows?.pm25 ? '24h Avg ' : 'Spot '}
                    PM2.5: <strong>{formatPollutantValue('pm25', p.pm25)} µg/m³</strong> ·{' '}
                    {p.averaging_windows?.pm10 === '24h_avg' || !p.averaging_windows?.pm10 ? '24h Avg ' : 'Spot '}
                    PM10: <strong>{formatPollutantValue('pm10', p.pm10)} µg/m³</strong>
                  </div>
                  {(p.spot_pm25 != null || p.spot_pm10 != null) && (
                    <div className="text-[11px] text-slate-400">
                      Latest 1h/15m Spot: PM2.5 <strong>{formatPollutantValue('pm25', p.spot_pm25)} µg/m³</strong> · PM10{' '}
                      <strong>{formatPollutantValue('pm10', p.spot_pm10)} µg/m³</strong>
                    </div>
                  )}
                </div>
              </div>
            </div>

            {/* Embedded Weather Glass Card */}
            <div className="rounded-2xl bg-slate-950/55 backdrop-blur border border-white/10 p-4 min-w-[235px] space-y-3">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <CloudSun className="w-5 h-5 text-sky-300" />
                  <span className="text-2xl font-bold text-white">{w.temperature_c ?? '--'}°C</span>
                </div>
                <span className="text-xs text-sky-200 font-medium">{weatherCondition}</span>
              </div>
              <div className="grid grid-cols-3 gap-2 text-[11px] border-t border-white/10 pt-2.5">
                <div>
                  <div className="text-slate-400 flex items-center gap-1"><Droplets className="w-3 h-3" /> RH</div>
                  <div className="font-semibold text-white">{w.relative_humidity_pct ?? '--'}%</div>
                </div>
                <div>
                  <div className="text-slate-400 flex items-center gap-1"><Wind className="w-3 h-3" /> Wind</div>
                  <div className="font-semibold text-white">{w.wind_speed_kmh ?? '--'} km/h</div>
                </div>
                <div>
                  <div className="text-slate-400 flex items-center gap-1"><Thermometer className="w-3 h-3" /> Inv.</div>
                  <div className="font-semibold text-amber-300 capitalize">{w.inversion_risk}</div>
                </div>
              </div>
              <div className="grid grid-cols-3 gap-2 text-[10px] border-t border-white/10 pt-2 text-slate-400">
                <div>
                  Pres: <strong className="text-slate-200">{w.surface_pressure_hpa != null ? `${Math.round(w.surface_pressure_hpa)} hPa` : '--'}</strong>
                </div>
                <div>
                  Rain: <strong className="text-slate-200">{w.precipitation_mm != null ? `${w.precipitation_mm} mm` : '--'}</strong>
                </div>
                <div>
                  Cloud: <strong className="text-slate-200">{w.cloud_cover_pct != null ? `${Math.round(w.cloud_cover_pct)}%` : '--'}</strong>
                </div>
              </div>
            </div>
          </div>

          {/* Visual 0–500 CPCB NAQI Scale Bar */}
          <div className="space-y-2">
            <div className="relative h-2.5 rounded-full overflow-hidden bg-gradient-to-r from-emerald-500 via-amber-400 via-orange-500 to-purple-700 shadow-inner">
              {activeScaleAqi != null && (
                <div
                  className="absolute top-1/2 -translate-y-1/2 -translate-x-1/2 h-4 w-4 rounded-full bg-white border-2 border-slate-950 shadow-lg transition-all duration-700"
                  style={{ left: `${scalePct}%` }}
                />
              )}
            </div>
            <div className="flex justify-between text-[10px] font-medium text-slate-300/85">
              <span>0 Good</span>
              <span>50 Satis.</span>
              <span>100 Mod.</span>
              <span>200 Poor</span>
              <span>300 V.Poor</span>
              <span>400+ Severe</span>
            </div>
          </div>

          {/* WHO Guideline Multiplier */}
          {(aq.who_pm25_ratio != null || aq.naqi_validity_note) && (
            <div className="rounded-xl bg-slate-950/50 border border-white/10 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs">
              {aq.who_pm25_ratio != null ? (
                <span className="text-slate-200">
                  {p.averaging_windows?.pm25 === '24h_avg' || !p.averaging_windows?.pm25 ? '24h ' : 'Spot '}
                  PM2.5 (<strong>{formatPollutantValue('pm25', p.pm25)} µg/m³</strong>) is <strong className="text-rose-300">{aq.who_pm25_ratio}×</strong> the WHO 2021 24-hour guideline (15 µg/m³; annual target is 5 µg/m³).
                </span>
              ) : (
                <span className="text-slate-300">PM2.5 reading unavailable for WHO comparison.</span>
              )}
              <span className="text-slate-400">{aq.naqi_validity_note}</span>
            </div>
          )}
        </div>

        {/* Mini Side Map Card */}
        <div className="lg:col-span-4 min-h-[290px]">
          <AirQualityMap
            center={mapCenter}
            zoom={10}
            height="100%"
            compact={true}
            showHeatmapPlumes={true}
            markers={mapMarkers}
            onSelectMarker={(st) => onSelectStation?.(st)}
            onExpandClick={() => fullMapRef.current?.scrollIntoView({ behavior: 'smooth' })}
          />
        </div>
      </div>

      {/* 6+ Major Air Pollutants (Color-coded left border) */}
      <div className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-white">Major Air Pollutants ({aq.station?.station_name})</h3>
          <div className="flex items-center gap-3 text-xs text-slate-400">
            {p.nh3 == null && p.averaging_windows?.nh3 !== 'unverified_unit' && (
              <span className="text-[11px] px-2 py-0.5 rounded bg-slate-900 border border-slate-800">NH3: N/A</span>
            )}
            <span>Prominent: {aq.prominent_pollutant || aq.indicative_prominent || 'N/A'}</span>
          </div>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {pollutantCards.map((item) => {
            const st = describePollutantStatus(item.key, p);
            const displayVal = formatPollutantValue(item.key, item.value);
            return (
              <div
                key={item.key}
                className={`rounded-xl bg-slate-900/80 border border-slate-800 border-l-4 ${getPollutantStripe(item.key, item.value)} p-4 flex items-center justify-between gap-2 hover:-translate-y-0.5 hover:border-slate-700 transition-all duration-200 shadow-md`}
              >
                <div className="min-w-0">
                  <div className="text-xs font-medium text-slate-300">{item.label}</div>
                  <div className="text-[11px] text-slate-500 mt-0.5">{item.limit}</div>
                  <div className={`text-[10px] mt-1 ${st.isAqiEligible ? 'text-emerald-400/90' : 'text-amber-300/90'}`}>
                    {st.windowBadge}
                  </div>
                  {st.rawTrace && (
                    <div className="text-[10px] text-slate-500">{st.rawTrace}</div>
                  )}
                </div>
                <div className="text-right shrink-0">
                  <div className={`text-xl font-bold ${displayVal === 'N/A' ? 'text-slate-400' : 'text-white'}`}>
                    {displayVal}
                  </div>
                  <div className="text-[11px] text-slate-400">{item.unit}</div>
                </div>
              </div>
            );
          })}
        </div>
        {aq.validation_flags?.length > 0 && (
          <div className="rounded-xl border border-slate-800 bg-slate-900/60 px-4 py-2.5 text-xs">
            <button
              type="button"
              onClick={() => setShowFlags((prev) => !prev)}
              className="w-full flex items-center justify-between text-left text-slate-300 hover:text-white cursor-pointer"
            >
              <span className="font-medium">
                Data Provenance &amp; Validation Diagnostics ({aq.validation_flags.length})
              </span>
              <span className="text-[11px] text-sky-300">{showFlags ? 'Hide details' : 'Show details'}</span>
            </button>
            {showFlags && (
              <ul className="mt-2 space-y-1 text-[11px] text-slate-400 list-disc list-inside border-t border-slate-800 pt-2">
                {aq.validation_flags.map((flag, idx) => (
                  <li key={idx}>{flag}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </div>

      {/* Interactive Historical Graph (24h / 7d / 30d + Line/Bar + Min/Max + Compare) */}
      <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-4 shadow-xl">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-base font-bold text-white">Historical Air Quality Data — {trendLoc.name}</h3>
            <p className="text-xs text-slate-400">
              <span className="text-sky-300 font-medium">Modeled Reanalysis:</span>{' '}
              {historyData?.source || 'Open-Meteo CAMS Historical Reanalysis Archive'} ·{' '}
              <span className="text-slate-300">{coordLabel}</span>
            </p>
            <p className="text-[11px] text-slate-400 mt-0.5">
              Period: <strong className="text-slate-200">{historyData?.date_range_label || 'Loading period...'}</strong> ·{' '}
              {historyData?.index_methodology || 'Hourly modeled PM/NO2/SO2 with 8h rolling CO & O3'} (separate from physical CPCB stations)
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Line / Bar Toggle */}
            <div className="inline-flex rounded-lg bg-slate-950 border border-slate-800 p-0.5">
              <button
                type="button"
                onClick={() => setChartType('line')}
                className={`p-1.5 rounded-md cursor-pointer transition ${chartType === 'line' ? 'bg-sky-500 text-slate-950' : 'text-slate-400 hover:text-white'}`}
                title="Line chart"
              >
                <LineChartIcon className="w-4 h-4" />
              </button>
              <button
                type="button"
                onClick={() => setChartType('bar')}
                className={`p-1.5 rounded-md cursor-pointer transition ${chartType === 'bar' ? 'bg-sky-500 text-slate-950' : 'text-slate-400 hover:text-white'}`}
                title="Bar chart"
              >
                <BarChart2 className="w-4 h-4" />
              </button>
            </div>

            {/* Timeframe Selector */}
            <select
              value={histDays}
              onChange={(e) => setHistDays(Number(e.target.value))}
              className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs font-medium text-white"
            >
              <option value={1}>24 Hours</option>
              <option value={7}>7 Days</option>
              <option value={30}>30 Days</option>
            </select>

            {/* Metric Selector */}
            <select
              value={histMetric}
              onChange={(e) => setHistMetric(e.target.value)}
              className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5 text-xs font-medium text-white"
            >
              <option value="naqi">AQI (India NAQI)</option>
              <option value="pm25">PM2.5 (µg/m³)</option>
            </select>

            {/* + Add to Compare */}
            <select
              value={compareCity}
              onChange={(e) => setCompareCity(e.target.value)}
              className="rounded-lg bg-sky-500/10 border border-sky-500/40 px-3 py-1.5 text-xs font-medium text-sky-300"
            >
              <option value="">+ Add to Compare</option>
              {Object.keys(CITY_CENTERS)
                .filter((c) => c !== (cityId || aq.city_id))
                .map((c) => (
                  <option key={c} value={c} className="bg-slate-900 text-white">
                    vs. {c.charAt(0).toUpperCase() + c.slice(1)}
                  </option>
                ))}
            </select>
          </div>
        </div>

        {/* Min / Max Summary Cards */}
        {historyData && (
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs">
              <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-rose-500/15 text-rose-300 border border-rose-500/30">
                <span className="h-2 w-2 rounded-full bg-rose-400" /> {aq.city_name}
              </span>
              {historyData.compare_city_name && (
                <span className="inline-flex items-center gap-1.5 px-3 py-1 rounded-full bg-sky-500/15 text-sky-300 border border-sky-500/30">
                  <span className="h-2 w-2 rounded-full bg-sky-400" /> {historyData.compare_city_name}
                </span>
              )}
            </div>

            <div className="flex flex-wrap gap-3">
              {historyData.min_point && (
                <div className="flex items-center gap-2.5 rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-xs">
                  <span className="px-2 py-1 rounded-lg bg-emerald-500/20 text-emerald-300 font-bold">
                    {histMetric === 'naqi' ? historyData.min_point.naqi : historyData.min_point.pm25}
                  </span>
                  <div>
                    <div className="text-emerald-300 font-medium flex items-center gap-1">
                      <ArrowDownRight className="w-3.5 h-3.5" /> Min {histMetric.toUpperCase()}
                    </div>
                    <div className="text-[11px] text-slate-400">{historyData.min_point.full_time}</div>
                  </div>
                </div>
              )}
              {historyData.max_point && (
                <div className="flex items-center gap-2.5 rounded-xl bg-slate-950 border border-slate-800 px-3 py-2 text-xs">
                  <span className="px-2 py-1 rounded-lg bg-rose-500/20 text-rose-300 font-bold">
                    {histMetric === 'naqi' ? historyData.max_point.naqi : historyData.max_point.pm25}
                  </span>
                  <div>
                    <div className="text-rose-300 font-medium flex items-center gap-1">
                      <ArrowUpRight className="w-3.5 h-3.5" /> Max {histMetric.toUpperCase()}
                    </div>
                    <div className="text-[11px] text-slate-400">{historyData.max_point.full_time}</div>
                  </div>
                </div>
              )}
            </div>
          </div>
        )}

        <div className="h-64 w-full">
          {histLoading ? (
            <div className="h-full w-full animate-pulse rounded-xl bg-slate-800/60" />
          ) : histError ? (
            <div className="h-full w-full flex items-center justify-center rounded-xl border border-red-500/30 bg-red-500/10 text-xs text-red-300 px-4 text-center">
              {histError}
            </div>
          ) : (
            <ResponsiveContainer width="100%" height="100%">
              {chartType === 'line' ? (
                <LineChart data={historyData?.points || []}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="label" stroke="#94a3b8" fontSize={11} minTickGap={22} />
                  <YAxis stroke="#94a3b8" fontSize={11} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '10px', fontSize: '12px' }} />
                  <Line
                    type="monotone"
                    dataKey={primarySeriesKey}
                    name={aq.city_name}
                  stroke="#f43f5e"
                  strokeWidth={2.5}
                  dot={{ r: 2.5, fill: '#f43f5e' }}
                  activeDot={{ r: 5 }}
                />
                {historyData?.compare_city_name && (
                  <Line
                    type="monotone"
                    dataKey={compareSeriesKey}
                    name={historyData.compare_city_name}
                    stroke="#38bdf8"
                    strokeWidth={2.5}
                    dot={{ r: 2.5, fill: '#38bdf8' }}
                  />
                )}
              </LineChart>
            ) : (
              <BarChart data={historyData?.points || []}>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="label" stroke="#94a3b8" fontSize={11} minTickGap={22} />
                <YAxis stroke="#94a3b8" fontSize={11} />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '10px', fontSize: '12px' }} />
                <Bar dataKey={primarySeriesKey} name={aq.city_name} fill="#f43f5e" radius={[4, 4, 0, 0]} />
                {historyData?.compare_city_name && (
                  <Bar dataKey={compareSeriesKey} name={historyData.compare_city_name} fill="#38bdf8" radius={[4, 4, 0, 0]} />
                )}
              </BarChart>
            )}
          </ResponsiveContainer>
          )}
        </div>
      </div>

      {/* 48-Hour Trajectory + ML Multi-Horizon Predictions */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        <div className="lg:col-span-8 rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-3 shadow-xl">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-sm font-semibold text-white">48-Hour Air Quality Trajectory (Past 24h + Next 24h)</h3>
              <p className="text-xs text-slate-400">Afternoon dips mark the safest windows for errands and brief home ventilation.</p>
            </div>
            <div className="flex items-center gap-2">
              <select
                value={forecastChartKey}
                onChange={(e) => setForecastChartKey(e.target.value)}
                className="rounded-lg bg-slate-950 border border-slate-700 px-2.5 py-1 text-[11px] font-medium text-white"
              >
                <option value="pm25">PM2.5 (µg/m³)</option>
                <option value="pm10">PM10 (µg/m³)</option>
                <option value="no2">NO2 (µg/m³)</option>
                <option value="naqi_estimate">NAQI Estimate</option>
              </select>
              <span className="text-[11px] px-2.5 py-1 rounded bg-slate-950 border border-slate-800 text-slate-300">
                Open-Meteo CAMS
              </span>
            </div>
          </div>
          <div className="h-52 w-full">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={aq.hourly_forecast || []}>
                <defs>
                  <linearGradient id="pm25Grad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.45} />
                    <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.02} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                <XAxis dataKey="hour_label" stroke="#94a3b8" fontSize={11} interval={5} />
                <YAxis
                  stroke="#94a3b8"
                  fontSize={11}
                  unit={forecastChartKey === 'naqi_estimate' ? '' : ' µg'}
                />
                <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '10px', fontSize: '12px' }} />
                <Area
                  type="monotone"
                  dataKey={forecastChartKey}
                  name={
                    forecastChartKey === 'naqi_estimate'
                      ? 'NAQI Estimate'
                      : forecastChartKey === 'pm10'
                      ? 'PM10 (µg/m³)'
                      : forecastChartKey === 'no2'
                      ? 'NO2 (µg/m³)'
                      : 'PM2.5 (µg/m³)'
                  }
                  stroke="#38bdf8"
                  fill="url(#pm25Grad)"
                  strokeWidth={2}
                />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="lg:col-span-4 rounded-2xl border border-slate-800 bg-slate-900/75 p-5 flex flex-col justify-between space-y-4 shadow-xl">
          <div>
            <div className="flex items-start justify-between gap-2">
              <h3 className="text-sm font-semibold text-white flex items-center gap-2">
                <TrendingUp className={`w-4 h-4 ${forecastMeta.kind === 'fallback' ? 'text-amber-400' : 'text-sky-400'}`} />
                {forecastMeta.heading}
              </h3>
              <span
                className={`text-[10px] px-2 py-0.5 rounded-full border shrink-0 ${
                  forecastMeta.kind === 'xgboost'
                    ? 'bg-sky-500/15 text-sky-300 border-sky-500/30'
                    : 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                }`}
              >
                {forecastMeta.badge}
              </span>
            </div>
            <p className="text-[11px] text-slate-400 mt-1">{forecastMeta.modelLabel}</p>
          </div>

          <div className="grid grid-cols-3 gap-2.5">
            {[
              { label: '+1 hr', val: ml.horizon_1h_pm25, cat: ml.horizon_1h_category },
              { label: '+6 hrs', val: ml.horizon_6h_pm25, cat: ml.horizon_6h_category },
              { label: '+24 hrs', val: ml.horizon_24h_pm25, cat: ml.horizon_24h_category },
            ].map((h) => {
              const disp = formatHorizonDisplay(h.val, h.cat);
              return (
                <div key={h.label} className="rounded-xl bg-slate-950 border border-slate-800 p-3 text-center">
                  <div className="text-[11px] text-slate-400">{h.label}</div>
                  <div className={`font-bold mt-1 ${disp.isAvailable ? 'text-xl text-sky-300' : 'text-xs text-amber-300 py-1'}`}>
                    {disp.valueText}
                  </div>
                  <div className="text-[10px] text-slate-400 truncate">{disp.categoryText}</div>
                </div>
              );
            })}
          </div>

          <div className="space-y-1.5 text-[11px] text-slate-400">
            {forecastMeta.camsBaselinePm25 != null && (
              <p className="text-sky-300 font-medium">
                CAMS grid baseline now: {forecastMeta.camsBaselinePm25} µg/m³
                {ml.horizon_1h_pm25 != null
                  ? ` → +1h: ${ml.horizon_1h_pm25} (${ml.horizon_1h_pm25 - forecastMeta.camsBaselinePm25 >= 0 ? '+' : ''}${(
                      ml.horizon_1h_pm25 - forecastMeta.camsBaselinePm25
                    ).toFixed(1)})`
                  : ''}
              </p>
            )}
            {forecastMeta.stationGapNote && (
              <p className="text-amber-200/90 bg-amber-500/10 border border-amber-500/25 rounded-lg px-2.5 py-1.5">
                {forecastMeta.stationGapNote}
              </p>
            )}
            <p>{ml.confidence_note || 'No forecast confidence note provided.'}</p>
            <p className="text-slate-500">{forecastMeta.regimeNote}</p>
            {ml.forecast_timestamp_ist && (
              <p className="text-slate-500">Forecast base: {ml.forecast_timestamp_ist} IST</p>
            )}
          </div>
        </div>
      </div>

      {/* 2023–2026 Monthly & Annual Trends */}
      {monthlyLoading && !monthlyData && (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-4 shadow-xl">
          <div className="h-5 w-72 animate-pulse rounded-lg bg-slate-800/75" />
          <div className="h-80 w-full animate-pulse rounded-xl bg-slate-800/60" />
        </div>
      )}
      {monthlyError && !monthlyLoading && (
        <div className="rounded-2xl border border-red-500/30 bg-red-500/10 p-4 text-xs text-red-300">
          {monthlyError}
        </div>
      )}
      {!monthlyLoading && monthlyData && (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-4 shadow-xl">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-base font-bold text-white">2023–2026 Monthly &amp; Annual Air Quality Trends — {monthlyData.location_name || trendLoc.name}</h3>
              <p className="text-xs text-slate-400">
                <span className="text-sky-300 font-medium">{coordLabel}</span> · {monthlyData.source}
                {monthlyData.coverage_start_date && monthlyData.coverage_end_date && (
                  <>
                    {' '}· Coverage: <strong className="text-slate-300">{monthlyData.coverage_start_date}</strong> to{' '}
                    <strong className="text-slate-300">{monthlyData.coverage_end_date}</strong>
                  </>
                )}
                {monthlyData.last_timestamp_ist ? ` (Last hour: ${monthlyData.last_timestamp_ist})` : ''}. * denotes partial month.
              </p>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
            <div className="lg:col-span-8 h-80 rounded-xl bg-slate-950/60 border border-slate-800 p-3">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={monthlyData.monthly_bars || []} margin={{ top: 8, right: 12, left: 4, bottom: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis dataKey="short_label" stroke="#94a3b8" fontSize={10} interval={2} angle={-30} textAnchor="end" height={45} />
                  <YAxis stroke="#94a3b8" fontSize={11} />
                  <Tooltip contentStyle={{ backgroundColor: '#0f172a', borderColor: '#334155', borderRadius: '10px', fontSize: '12px' }} />
                  <Bar dataKey="naqi" name="Monthly Mean PM2.5 Sub-Index" radius={[4, 4, 0, 0]}>
                    {(monthlyData.monthly_bars || []).map((entry, idx) => (
                      <Cell key={idx} fill={entry.color} fillOpacity={entry.is_partial ? 0.65 : 1} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>

            <div className="lg:col-span-4 flex flex-col justify-between space-y-3">
              <div className="rounded-xl bg-slate-950/80 border border-slate-800 p-4 space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="text-xs font-semibold text-white">Annual Trends (PM2.5 YoY %)</div>
                  {monthlyData.comparison_window && (
                    <span className="text-[10px] px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-sky-300">
                      {monthlyData.comparison_window}
                    </span>
                  )}
                </div>
                {(monthlyData.annual_summary || []).map((yr) => (
                  <div key={yr.year} className="flex items-center justify-between text-xs">
                    <div className="flex items-center gap-2">
                      <span className="text-slate-300 font-medium min-w-[68px]">{yr.label || yr.year}</span>
                      <span className="px-2.5 py-0.5 rounded font-bold text-slate-950" style={{ backgroundColor: yr.color }}>
                        {yr.naqi}
                      </span>
                      {yr.is_partial && (
                        <span className="text-[10px] text-amber-300" title={`Coverage: ${yr.coverage_start} to ${yr.coverage_end}`}>
                          ({yr.days_covered}d)
                        </span>
                      )}
                    </div>
                    <div className="text-slate-300">
                      {yr.pm25} µg/m³
                      {yr.yoy_change_pct != null && (
                        <span
                          className={`ml-2 font-semibold ${yr.yoy_change_pct > 0 ? 'text-rose-400' : 'text-emerald-400'}`}
                          title="Year-over-year % change calculated from unrounded matched-window PM2.5 mean"
                        >
                          {yr.yoy_change_pct > 0 ? `+${yr.yoy_change_pct}%` : `${yr.yoy_change_pct}%`}
                        </span>
                      )}
                    </div>
                  </div>
                ))}
                {monthlyData.overall_change_pct != null && (
                  <div className="text-[11px] text-slate-400 pt-1.5 border-t border-slate-800/80 flex items-center justify-between">
                    <span>Net PM2.5 change (matched):</span>
                    <strong className={monthlyData.overall_change_pct > 0 ? 'text-rose-400' : 'text-emerald-400'}>
                      {monthlyData.overall_change_pct > 0 ? `+${monthlyData.overall_change_pct}%` : `${monthlyData.overall_change_pct}%`}
                    </strong>
                  </div>
                )}
              </div>

              {monthlyData.latest_partial_month && (
                <div className="rounded-xl bg-amber-500/10 border border-amber-500/30 px-3 py-2 text-[11px] text-amber-200">
                  <strong>Partial Month:</strong> {monthlyData.latest_partial_month.label} ({monthlyData.latest_partial_month.days_covered}/{monthlyData.latest_partial_month.days_in_month} days) — PM2.5 Sub-Index {monthlyData.latest_partial_month.naqi} ({monthlyData.latest_partial_month.pm25} µg/m³). Excluded from completed-month extremes.
                </div>
              )}

              <div className="grid grid-cols-2 gap-2.5">
                {monthlyData.most_polluted && (
                  <div className="rounded-xl bg-rose-500/10 border border-rose-500/30 p-3 text-xs">
                    <div className="text-rose-300 font-semibold">Most Polluted (Complete)</div>
                    <div className="text-white font-bold mt-1">{monthlyData.most_polluted.label}</div>
                    <div className="text-rose-200 mt-0.5">NAQI {monthlyData.most_polluted.naqi} ({monthlyData.most_polluted.pm25} µg)</div>
                  </div>
                )}
                {monthlyData.least_polluted && (
                  <div className="rounded-xl bg-emerald-500/10 border border-emerald-500/30 p-3 text-xs">
                    <div className="text-emerald-300 font-semibold">Least Polluted (Complete)</div>
                    <div className="text-white font-bold mt-1">{monthlyData.least_polluted.label}</div>
                    <div className="text-emerald-200 mt-0.5">NAQI {monthlyData.least_polluted.naqi} ({monthlyData.least_polluted.pm25} µg)</div>
                  </div>
                )}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Full Interactive Regional Map */}
      <div ref={fullMapRef}>
        <AirQualityMap
          center={mapCenter}
          zoom={10}
          height="410px"
          title={`Regional Live Air Quality Map — ${aq.city_name}`}
          subtitle={`Closest: ${aq.station?.station_name} (${aq.station?.provider}) · ${aq.nearby_stations?.length || 1} regional station(s) live`}
          showHeatmapPlumes={true}
          windSpeedKmh={w.wind_speed_kmh}
          windDirectionDeg={w.wind_direction_deg}
          onSelectMarker={(st) => onSelectStation?.(st)}
          markers={mapMarkers}
        />
      </div>

      {/* Clickable Nearby Area Stations */}
      {aq.nearby_stations?.length > 1 && (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="font-semibold text-slate-300">
              Nearby Area Monitoring Stations Detected ({aq.nearby_stations.length})
            </span>
            <span className="text-[11px] text-slate-400">Click any area station to focus your dashboard on that locality</span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5">
            {aq.nearby_stations.map((st, i) => (
              <button
                key={i}
                type="button"
                onClick={() => onSelectStation?.(st)}
                className="text-left rounded-xl bg-slate-950/75 hover:bg-slate-800/80 border border-slate-800 hover:border-sky-500/40 p-3 text-xs space-y-1 transition cursor-pointer"
              >
                <div className="font-semibold text-white truncate">{st.station_name}</div>
                <div className="text-slate-400">
                  {st.distance_km ?? '--'} km away · {st.provider}
                </div>
                <div className="flex items-center justify-between pt-1">
                  <span className="text-sky-300 font-semibold">PM2.5: {st.pm25 ?? '--'} µg</span>
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-slate-800 text-slate-200">{st.naqi_category}</span>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}

      {/* Outdoor ML Validation + Indoor Physics Scenario Estimator */}
      {(mlMetrics?.outdoor_forecaster || mlMetrics?.indoor_estimator) && (
        <div className="rounded-2xl border border-slate-800 bg-slate-900/75 p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <Cpu className="w-4 h-4 text-emerald-400" />
              Model Evaluation &amp; Indoor Physics Architecture
            </h3>
            <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-300 border border-emerald-500/30">
              v{mlMetrics?.outdoor_forecaster?.model_version || '2.0.0'} · Offline Historical Evaluation (CAMS/ERA5)
            </span>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 text-xs">
            {mlMetrics.outdoor_forecaster && (
              <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-3">
                <div>
                  <div className="font-semibold text-sky-300">
                    1. Outdoor PM2.5 Forecaster — Offline Historical Evaluation (Not Live Request Status)
                  </div>
                  <p className="text-[11px] text-slate-400 mt-0.5">
                    {mlMetrics.outdoor_forecaster.total_rows?.toLocaleString()} hourly CAMS/ERA5 rows (
                    {mlMetrics.outdoor_forecaster.training_period?.start_timestamp?.slice(0, 10)} to{' '}
                    {mlMetrics.outdoor_forecaster.training_period?.end_timestamp?.slice(0, 10)}) across 7 cities ·{' '}
                    Chronological 70/15/15 Test vs. 7-City LOCO validation.
                  </p>
                  <p className="text-[10px] text-slate-500 mt-1">
                    {mlMetrics?.outdoor_evaluation_context?.applies_to_live_requests ||
                      'Describes historical offline evaluation only; check the forecast card above to verify whether XGBoost or CAMS fallback served the current location.'}
                    {forecastMeta.kind === 'fallback'
                      ? ' Note: Current live forecast above is using CAMS fallback, not these XGBoost evaluation scores.'
                      : ''}
                  </p>
                </div>

                <div className="grid grid-cols-3 gap-2">
                  {['1h', '6h', '24h'].map((h) => {
                    const m = mlMetrics.outdoor_forecaster.horizons?.[h];
                    const loco = mlMetrics.outdoor_forecaster.loco_validation?.[h];
                    const cls = mlMetrics.classification_evaluation?.horizons?.[h];
                    if (!m) return null;
                    return (
                      <div key={h} className="rounded-lg bg-slate-900 border border-slate-800 p-2.5 space-y-0.5">
                        <div className="text-slate-300 font-semibold">
                          +{h} · {m.selected_algorithm}
                        </div>
                        <div className="text-[10px] text-sky-300 capitalize">{m.target_formulation} target</div>
                        <div className="text-white font-bold pt-0.5">Test MAE {m.test_mae} µg</div>
                        <div className="text-slate-400 text-[10px]">RMSE {m.test_rmse} · R² {m.test_r2}</div>
                        <div className="text-slate-500 text-[10px]">Persist MAE: {m.persistence_mae}</div>
                        {cls && (
                          <div className="text-[10px] text-sky-200 pt-0.5 border-t border-slate-800">
                            Acc {cls.accuracy_pct}% · Macro F1 {cls.macro_f1} · W-F1 {cls.weighted_f1}
                            <div className="text-[9px] text-slate-400">
                              P {cls.macro_precision} · R {cls.macro_recall} · Severe F1 {cls.severe_f1}
                            </div>
                          </div>
                        )}
                        {loco && (
                          <div className={`${loco.beats_persistence ? 'text-emerald-300' : 'text-amber-300'} text-[10px] pt-0.5 border-t border-slate-800`}>
                            LOCO {loco.mean_mae} vs P {loco.mean_persistence_mae} · R² {loco.mean_r2}
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
                {mlMetrics.classification_evaluation?.note && (
                  <p className="text-[10px] text-slate-400">
                    <span className="text-slate-300 font-semibold">Classification Balance:</span>{' '}
                    {mlMetrics.classification_evaluation.note}
                  </p>
                )}

                {mlMetrics.outdoor_forecaster.previous_version_benchmark?.horizons && (
                  <div className="rounded-lg bg-slate-900/70 border border-slate-800 px-3 py-2 text-[11px] text-slate-400">
                    <span className="text-slate-300 font-semibold">Previous v1 Benchmark (180d May–Nov Ridge):</span>{' '}
                    +1h MAE {mlMetrics.outdoor_forecaster.previous_version_benchmark.horizons['1h']?.test_mae} / +6h{' '}
                    {mlMetrics.outdoor_forecaster.previous_version_benchmark.horizons['6h']?.test_mae} / +24h{' '}
                    {mlMetrics.outdoor_forecaster.previous_version_benchmark.horizons['24h']?.test_mae} µg/m³
                  </div>
                )}

                {mlMetrics.outdoor_forecaster.loco_validation?.['6h']?.by_held_out_city && (
                  <div className="text-[10px] text-slate-400">
                    <span className="text-slate-300 font-semibold">Leave-One-City-Out (+6h MAE by unseen city):</span>{' '}
                    {Object.entries(mlMetrics.outdoor_forecaster.loco_validation['6h']?.by_held_out_city || {})
                      .map(([city, stat]) => `${city}: ${stat.mae}µg (R² ${stat.r2})`)
                      .join(' · ')}
                  </div>
                )}

                {mlMetrics.outdoor_forecaster.remaining_limitations?.length > 0 && (
                  <div className="text-[10px] text-amber-300/90 bg-amber-500/10 border border-amber-500/20 rounded-lg px-2.5 py-1.5">
                    <strong>Known Limitations:</strong> {mlMetrics.outdoor_forecaster.remaining_limitations.join(' ')}
                  </div>
                )}
              </div>
            )}

            {mlMetrics.indoor_estimator && (
              <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="font-semibold text-emerald-300">
                    2. Indoor Air Quality — Physics-Based Scenario Estimator
                  </div>
                  <span className="text-[10px] px-2 py-0.5 rounded bg-slate-900 border border-slate-700 text-amber-300">
                    No Synthetic ML Metrics
                  </span>
                </div>
                <p className="text-[11px] text-slate-300 font-mono bg-slate-900/90 border border-slate-800 rounded px-2.5 py-1.5">
                  dC_in/dt = P · λ · C_out + (S / V) - (λ + k) · C_in
                </p>
                <p className="text-[11px] text-slate-400">
                  {mlMetrics.indoor_estimator.calibration_status}
                </p>
                <div className="grid grid-cols-2 gap-2 text-[11px]">
                  <div className="rounded-lg bg-slate-900 border border-slate-800 p-2.5">
                    <div className="text-slate-300 font-semibold">Ventilation &amp; Penetration</div>
                    <div className="text-slate-400 text-[10px] mt-0.5">
                      Models air-exchange rate λ (h⁻¹) and P infiltration by window type &amp; road proximity.
                    </div>
                  </div>
                  <div className="rounded-lg bg-slate-900 border border-slate-800 p-2.5">
                    <div className="text-slate-300 font-semibold">Sources &amp; HEPA Filtration</div>
                    <div className="text-slate-400 text-[10px] mt-0.5">
                      Accounts for fuel emissions S/V, hood capture, CADR/V removal k, and ±30% uncertainty.
                    </div>
                  </div>
                </div>
                <div className="text-[10px] text-slate-500 border-t border-slate-800 pt-2">
                  3-Intelligence Separation: <strong>Outdoor</strong> = Validated CAMS/ERA5 ML · <strong>Indoor</strong> = Physics ODE Scenario · <strong>AI Chat</strong> = Grounded CPCB/WHO RAG.
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
