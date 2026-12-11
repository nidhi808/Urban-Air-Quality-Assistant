import React, { useEffect, useState } from 'react';
import { Building2, Megaphone, ShieldAlert } from 'lucide-react';
import { api } from '../api';
import AirQualityMap from './AirQualityMap';

const CITY_CENTERS = {
  mumbai: [19.076, 72.8777],
  delhi: [28.6139, 77.209],
  pune: [18.5204, 73.8567],
  bengaluru: [12.9716, 77.5946],
  nashik: [19.9975, 73.7898],
  thane: [19.2183, 72.9781],
  vasind: [19.4063, 73.261],
};

export default function CommunityScreen({ cityId, aq, liveCoords, user, onOpenAuth }) {
  const [reports, setReports] = useState([]);
  const [disclosure, setDisclosure] = useState('');
  const [neighborhood, setNeighborhood] = useState('');
  const [observationType, setObservationType] = useState('traffic_idling');
  const [severity, setSeverity] = useState('moderate');
  const [note, setNote] = useState('');
  const [submitError, setSubmitError] = useState('');

  const activeCoords =
    liveCoords?.lat != null && liveCoords?.lon != null
      ? { lat: liveCoords.lat, lon: liveCoords.lon, name: liveCoords.area || liveCoords.name || aq?.city_name }
      : aq?.latitude != null && aq?.longitude != null
      ? { lat: aq.latitude, lon: aq.longitude, name: aq.city_name }
      : null;

  const load = async () => {
    const res = await api.getCommunity(cityId, activeCoords);
    setReports(res.reports || []);
    setDisclosure(res.disclosure || '');
  };

  useEffect(() => {
    load();
  }, [cityId, activeCoords?.lat, activeCoords?.lon]);

  const submitReport = async (e) => {
    e.preventDefault();
    if (!user) {
      setSubmitError('Please sign in to submit a neighbourhood observation.');
      onOpenAuth?.('login');
      return;
    }
    if (!neighborhood.trim()) return;
    setSubmitError('');
    try {
      await api.postCommunity({
        city_id: activeCoords ? `coords_${cityId}` : cityId,
        neighborhood: neighborhood.trim(),
        observation_type: observationType,
        severity,
        note,
        lat: activeCoords?.lat ?? null,
        lon: activeCoords?.lon ?? null,
        location_name: activeCoords?.name ?? null,
      });
      setNeighborhood('');
      setNote('');
      load();
    } catch (err) {
      if (err?.status === 401 || err?.status === 403) {
        setSubmitError(err?.message || 'Authenticated session and CSRF validation required.');
      } else {
        setSubmitError(err?.message || 'Unable to submit community report.');
      }
    }
  };

  return (
    <div className="space-y-6">
      <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-2">
        <h2 className="text-lg font-bold text-white flex items-center gap-2">
          <Building2 className="w-5 h-5 text-sky-400" />
          Community & School Air Quality Intelligence — {aq?.city_name}
        </h2>
        <p className="text-xs text-slate-400">{disclosure}</p>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
        {/* Submit Observation */}
        <form onSubmit={submitReport} className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-3">
          <h3 className="text-sm font-semibold text-white flex items-center gap-2">
            <Megaphone className="w-4 h-4 text-amber-400" />
            Report Local Hotspot
          </h3>

          <input
            type="text"
            value={neighborhood}
            onChange={(e) => setNeighborhood(e.target.value)}
            placeholder="Neighbourhood / School / Sector"
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white"
            required
          />

          <select
            value={observationType}
            onChange={(e) => setObservationType(e.target.value)}
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white"
          >
            <option value="traffic_idling">School Gate / Signal Traffic Idling</option>
            <option value="construction_dust">Unshielded Construction Dust</option>
            <option value="garbage_burning">Open Waste / Leaf Burning</option>
            <option value="smoky_evening">Visible Evening Smog Haze</option>
          </select>

          <select
            value={severity}
            onChange={(e) => setSeverity(e.target.value)}
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white"
          >
            <option value="mild">Mild</option>
            <option value="moderate">Moderate</option>
            <option value="high">High</option>
          </select>

          <textarea
            rows={2}
            value={note}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Brief context (e.g., 8 AM school drop-off queue)"
            className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white"
          />

          <button
            type="submit"
            className="w-full py-2 rounded-xl bg-amber-500 hover:bg-amber-400 text-slate-950 font-semibold text-sm cursor-pointer"
          >
            Submit Neighbourhood Observation
          </button>
          {submitError && (
            <p className="text-xs text-amber-300 bg-amber-500/10 border border-amber-500/30 rounded-lg px-3 py-2">
              {submitError}
            </p>
          )}
        </form>

        {/* Verified Reference + Crowdsourced Feed */}
        <div className="lg:col-span-2 space-y-4">
          <div className="rounded-2xl border border-emerald-500/30 bg-emerald-500/10 p-4 space-y-1">
            <div className="text-xs font-semibold text-emerald-300 uppercase">
              Verified Official Reference ({aq?.station?.provider})
            </div>
            <div className="text-sm text-white">
              {aq?.station?.station_name} · NAQI {aq?.naqi ?? '--'} ({aq?.naqi_category}) · PM2.5 {aq?.pollutants?.pm25 ?? '--'} ug/m3
            </div>
            <div className="text-xs text-slate-300">
              School / Society Advisory: {
                (aq?.pollutants?.pm25 || 0) >= 90
                  ? 'Move outdoor sports & assemblies indoors; enforce zero-idling at school pickup gates.'
                  : 'Normal outdoor activities with dust-mitigation and afternoon scheduling.'
              }
            </div>
          </div>

          <div className="rounded-2xl border border-slate-800 bg-slate-900/70 p-5 space-y-3">
            <h3 className="text-sm font-semibold text-white flex items-center gap-2">
              <ShieldAlert className="w-4 h-4 text-amber-400" />
              Recent Neighbourhood Reports (Separate from Verified Sensors)
            </h3>

            {reports.length === 0 ? (
              <p className="text-xs text-slate-400">No neighbourhood hotspot reports submitted for this city yet.</p>
            ) : (
              <div className="space-y-2">
                {reports.map((r) => (
                  <div key={r.id} className="rounded-xl bg-slate-950/70 border border-slate-800 p-3 flex flex-wrap justify-between gap-2">
                    <div>
                      <div className="text-sm font-semibold text-white">
                        {r.neighborhood} · <span className="capitalize text-amber-300">{r.observation_type.replace('_', ' ')}</span>
                      </div>
                      {r.note && <p className="text-xs text-slate-300 mt-0.5">{r.note}</p>}
                    </div>
                    <div className="text-right">
                      <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-500/15 text-amber-300 border border-amber-500/30">
                        {r.source_badge}
                      </span>
                      <div className="text-[11px] text-slate-500 mt-1 capitalize">Severity: {r.severity}</div>
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {(() => {
            const base = activeCoords
              ? [activeCoords.lat, activeCoords.lon]
              : CITY_CENTERS[cityId] || [19.076, 72.8777];
            const stLat = aq?.station?.latitude || base[0];
            const stLng = aq?.station?.longitude || base[1];
            const verifiedMarkers =
              aq?.nearby_stations?.length > 0
                ? aq.nearby_stations.slice(0, 8).map((st, idx) => ({
                    lat: st.latitude,
                    lng: st.longitude,
                    title: `${idx === 0 ? '★ Closest: ' : ''}${st.station_name}`,
                    badge: `Verified (${st.provider}) · ${st.distance_km ?? '--'} km`,
                    detail: `NAQI ${st.naqi ?? '--'} (${st.naqi_category}) · PM2.5 ${st.pm25 ?? '--'} ug/m3`,
                    aqiLabel: st.naqi != null ? String(st.naqi) : '--',
                    aqiValue: st.naqi ?? 100,
                    isClosest: idx === 0,
                  }))
                : [
                    {
                      lat: stLat,
                      lng: stLng,
                      title: aq?.station?.station_name || `${aq?.city_name} Station`,
                      badge: `Verified Station (${aq?.station?.provider || 'Official'})`,
                      detail: `NAQI ${aq?.naqi ?? '--'} (${aq?.naqi_category}) · PM2.5 ${aq?.pollutants?.pm25 ?? '--'} ug/m3`,
                      color: '#10b981',
                      radius: 12,
                    },
                  ];
            const markers = [
              ...verifiedMarkers,
              ...reports.map((r, i) => ({
                lat: r.latitude ?? base[0] + (((i % 3) - 1) * 0.015 + 0.008),
                lng: r.longitude ?? base[1] + (((Math.floor(i / 3) % 3) - 1) * 0.015 - 0.008),
                title: `${r.neighborhood} (${r.observation_type.replace('_', ' ')})`,
                badge: r.distance_km != null ? `${r.source_badge} · ${r.distance_km} km` : r.source_badge,
                detail: `Severity: ${r.severity}${r.location_name ? ` · ${r.location_name}` : ''}${r.note ? ` · ${r.note}` : ''}`,
                color: '#f59e0b',
                radius: 9,
              })),
            ];
            return (
              <AirQualityMap
                center={base}
                zoom={11}
                height="300px"
                title={`Verified Stations vs. Neighbourhood Reports — ${aq?.city_name || cityId}`}
                subtitle="Numbered Circles: Official Monitoring Stations · Amber Dots: Unverified Crowdsourced Reports"
                markers={markers}
              />
            );
          })()}
        </div>
      </div>
    </div>
  );
}
