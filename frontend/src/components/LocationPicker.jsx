import React, { useEffect, useState } from 'react';
import { Check, MapPin, Search, X } from 'lucide-react';
import { api } from '../api';

export default function LocationPicker({ isOpen, onClose, onApplyLocation }) {
  const [tree, setTree] = useState(null);
  const [country, setCountry] = useState('India');
  const [stateName, setStateName] = useState('Maharashtra');
  const [district, setDistrict] = useState('Thane');
  const [taluka, setTaluka] = useState('Shahapur');
  const [area, setArea] = useState('Vasind');
  const [pincode, setPincode] = useState('421601');

  const [pinInput, setPinInput] = useState('');
  const [pinResult, setPinResult] = useState(null);
  const [pinError, setPinError] = useState('');
  const [loadingPin, setLoadingPin] = useState(false);

  useEffect(() => {
    if (isOpen && !tree) {
      api.getLocationHierarchy().then(setTree).catch(() => {});
    }
  }, [isOpen, tree]);

  if (!isOpen) return null;

  const countries = tree ? Object.keys(tree) : ['India'];
  const states = tree?.[country] ? Object.keys(tree[country]) : [];
  const districts = tree?.[country]?.[stateName] ? Object.keys(tree[country][stateName]) : [];
  const talukas = tree?.[country]?.[stateName]?.[district] ? Object.keys(tree[country][stateName][district]) : [];
  const areas = tree?.[country]?.[stateName]?.[district]?.[taluka] || [];

  const handleStateChange = (nextState) => {
    setStateName(nextState);
    const nextDistricts = Object.keys(tree?.[country]?.[nextState] || {});
    const d = nextDistricts[0] || '';
    setDistrict(d);
    const nextTalukas = Object.keys(tree?.[country]?.[nextState]?.[d] || {});
    const t = nextTalukas[0] || '';
    setTaluka(t);
    const nextAreas = tree?.[country]?.[nextState]?.[d]?.[t] || [];
    setArea(nextAreas[0]?.area || '');
    setPincode(nextAreas[0]?.pincode || '');
    setPinResult(null);
  };

  const handleDistrictChange = (nextDistrict) => {
    setDistrict(nextDistrict);
    const nextTalukas = Object.keys(tree?.[country]?.[stateName]?.[nextDistrict] || {});
    const t = nextTalukas[0] || '';
    setTaluka(t);
    const nextAreas = tree?.[country]?.[stateName]?.[nextDistrict]?.[t] || [];
    setArea(nextAreas[0]?.area || '');
    setPincode(nextAreas[0]?.pincode || '');
    setPinResult(null);
  };

  const handleTalukaChange = (nextTaluka) => {
    setTaluka(nextTaluka);
    const nextAreas = tree?.[country]?.[stateName]?.[district]?.[nextTaluka] || [];
    setArea(nextAreas[0]?.area || '');
    setPincode(nextAreas[0]?.pincode || '');
    setPinResult(null);
  };

  const handleAreaChange = (nextArea) => {
    setArea(nextArea);
    const found = areas.find((a) => a.area === nextArea);
    if (found?.pincode) setPincode(found.pincode);
  };

  const handlePincodeLookup = async (e) => {
    e.preventDefault();
    const cleaned = pinInput.trim();
    if (!/^\d{6}$/.test(cleaned)) {
      setPinError('Enter a valid 6-digit Indian pincode (e.g., 421601 or 421301).');
      return;
    }
    setLoadingPin(true);
    setPinError('');
    try {
      const res = await api.lookupPincode(cleaned);
      if (!res.found) {
        setPinError(`No postal records found for pincode ${cleaned}.`);
        setPinResult(null);
      } else {
        setPinResult(res);
        setCountry(res.country || 'India');
        setStateName(res.state || '');
        setDistrict(res.district || '');
        setTaluka(res.taluka || '');
        setArea(res.areas?.[0]?.area || '');
        setPincode(cleaned);
      }
    } catch (err) {
      setPinError(err.message || 'Pincode lookup failed.');
    } finally {
      setLoadingPin(false);
    }
  };

  const handleConfirm = async () => {
    const selectedFromTree = areas.find((a) => a.area === area);
    if (pinResult && pinResult.pincode === pincode) {
      const resolved = await api.resolveLocation({
        country,
        state: stateName,
        district,
        taluka,
        area,
        pincode,
      });
      onApplyLocation(resolved);
      onClose();
      return;
    }

    const resolved = await api.resolveLocation({
      country,
      state: stateName,
      district,
      taluka,
      area,
      pincode,
      lat: selectedFromTree?.lat,
      lon: selectedFromTree?.lon,
    });
    onApplyLocation(resolved);
    onClose();
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 backdrop-blur-sm p-4">
      <div className="w-full max-w-2xl rounded-2xl border border-slate-700 bg-slate-900 p-6 space-y-5 shadow-2xl animate-fade-up">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3 className="text-lg font-bold text-white flex items-center gap-2">
              <MapPin className="w-5 h-5 text-sky-400" />
              Choose Exact Hierarchical Location
            </h3>
            <p className="text-xs text-slate-400 mt-0.5">
              Country → State → District → Taluka → City / Village / Area → Pincode
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1.5 rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-300 cursor-pointer"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Direct 6-digit Pincode Lookup */}
        <form onSubmit={handlePincodeLookup} className="rounded-xl bg-slate-950/80 border border-slate-800 p-4 space-y-2.5">
          <label className="text-xs font-semibold text-sky-300 block">
            Quick Auto-Fill by 6-Digit Indian Pincode (All 19,000+ Pincodes)
          </label>
          <div className="flex gap-2">
            <div className="relative flex-1">
              <Search className="w-4 h-4 text-slate-400 absolute left-3 top-2.5" />
              <input
                type="text"
                maxLength={6}
                value={pinInput}
                onChange={(e) => setPinInput(e.target.value.replace(/\D/g, ''))}
                placeholder="Enter pincode e.g. 421601 (Vasind), 421301 (Khadakpada), 400606 (Thane)"
                className="w-full rounded-lg bg-slate-900 border border-slate-700 pl-9 pr-3 py-2 text-sm text-white placeholder-slate-500"
              />
            </div>
            <button
              type="submit"
              disabled={loadingPin}
              className="px-4 py-2 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-sm cursor-pointer disabled:opacity-50"
            >
              {loadingPin ? 'Looking up...' : 'Auto-Fill'}
            </button>
          </div>
          {pinError && <div className="text-xs text-rose-400">{pinError}</div>}
          {pinResult?.found && (
            <div className="text-xs text-emerald-300">
              Verified India Post: {pinResult.country} › {pinResult.state} › {pinResult.district} › {pinResult.taluka} Taluka ({pinResult.areas?.length || 0} areas)
            </div>
          )}
        </form>

        {/* Cascading Country -> State -> District -> Taluka -> Area -> Pincode */}
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 text-sm">
          <div>
            <label className="text-xs text-slate-400 block mb-1">1. Country</label>
            <select
              value={country}
              onChange={(e) => setCountry(e.target.value)}
              className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
            >
              {countries.map((c) => (
                <option key={c} value={c}>{c}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-xs text-slate-400 block mb-1">2. State</label>
            {pinResult ? (
              <input value={stateName} readOnly className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-200" />
            ) : (
              <select
                value={stateName}
                onChange={(e) => handleStateChange(e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
              >
                {states.map((s) => (
                  <option key={s} value={s}>{s}</option>
                ))}
              </select>
            )}
          </div>

          <div>
            <label className="text-xs text-slate-400 block mb-1">3. District</label>
            {pinResult ? (
              <input value={district} readOnly className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-200" />
            ) : (
              <select
                value={district}
                onChange={(e) => handleDistrictChange(e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
              >
                {districts.map((d) => (
                  <option key={d} value={d}>{d}</option>
                ))}
              </select>
            )}
          </div>

          <div>
            <label className="text-xs text-slate-400 block mb-1">4. Taluka / Block</label>
            {pinResult ? (
              <input value={taluka} readOnly className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-slate-200" />
            ) : (
              <select
                value={taluka}
                onChange={(e) => handleTalukaChange(e.target.value)}
                className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
              >
                {talukas.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
            )}
          </div>

          <div>
            <label className="text-xs text-slate-400 block mb-1">5. City / Village / Area / Nagar</label>
            <select
              value={area}
              onChange={(e) => handleAreaChange(e.target.value)}
              className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white"
            >
              {(pinResult?.areas || areas).map((a) => (
                <option key={a.area} value={a.area}>{a.area}</option>
              ))}
            </select>
          </div>

          <div>
            <label className="text-xs text-slate-400 block mb-1">6. Pincode</label>
            <input
              type="text"
              value={pincode}
              onChange={(e) => setPincode(e.target.value)}
              className="w-full rounded-lg bg-slate-950 border border-slate-700 px-3 py-2 text-white font-semibold"
            />
          </div>
        </div>

        <div className="flex items-center justify-between gap-3 pt-2 border-t border-slate-800">
          <div className="text-xs text-slate-400 truncate">
            Selected: <span className="text-white font-medium">{country} › {stateName} › {district} › {taluka} › {area} ({pincode})</span>
          </div>
          <button
            type="button"
            onClick={handleConfirm}
            className="inline-flex items-center gap-1.5 px-5 py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 text-slate-950 font-bold text-sm cursor-pointer shrink-0"
          >
            <Check className="w-4 h-4" />
            Apply Location
          </button>
        </div>
      </div>
    </div>
  );
}
