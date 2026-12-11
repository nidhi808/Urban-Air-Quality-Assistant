import React, { useEffect, useState } from 'react';
import {
  Activity,
  BarChart3,
  Bot,
  Building2,
  CalendarClock,
  Home,
  Leaf,
  LocateFixed,
  LogIn,
  LogOut,
  MapPin,
  Search,
  UserCheck,
  Wind,
} from 'lucide-react';
import { api } from './api';
import { useAuth } from './context/AuthContext';
import AuthPanel from './components/AuthPanel';
import DashboardScreen from './components/DashboardScreen';
import RoutineScreen from './components/RoutineScreen';
import IndoorScreen from './components/IndoorScreen';
import SustainableScreen from './components/SustainableScreen';
import ImpactScreen from './components/ImpactScreen';
import ChatScreen from './components/ChatScreen';
import CommunityScreen from './components/CommunityScreen';
import LocationPicker from './components/LocationPicker';
import DashboardSkeleton from './components/DashboardSkeleton';
import NotFoundPage from './components/NotFoundPage';
import { isKnownRoute, resolveTabFromPath } from './utils/routing';

const TABS = [
  { id: 'dashboard', label: 'Air Quality', icon: Activity },
  { id: 'routine', label: 'Daily Routine & Routes', icon: CalendarClock },
  { id: 'indoor', label: 'Indoor Advisor', icon: Home },
  { id: 'sustainable', label: 'Sustainable Swaps', icon: Leaf },
  { id: 'impact', label: 'Impact Tracker', icon: BarChart3 },
  { id: 'chat', label: 'AI Assistant', icon: Bot },
  { id: 'community', label: 'Community', icon: Building2 },
];

const PREVIEW_PROFILE_TEMPLATE = {
  profile_id: 'anonymous_preview',
  city_id: 'mumbai',
  household_size: 4,
  cooking_fuel: 'lpg',
  has_kitchen_exhaust: false,
  burns_incense_or_coils: true,
  has_air_purifier: false,
  purifier_cadr_m3h: 0,
  road_proximity: 'main_road',
  window_type: 'openable',
  budget_tier: 'low',
  members: [],
};

export default function App() {
  const { user, authProfile, setAuthProfile, authLoading, openAuthModal, logout } = useAuth();
  const [cities, setCities] = useState([]);
  const [cityId, setCityId] = useState('mumbai');
  const [liveCoords, setLiveCoords] = useState(null);
  const [locating, setLocating] = useState(false);
  const [areaQuery, setAreaQuery] = useState('');
  const [areaResults, setAreaResults] = useState([]);
  const [pickerOpen, setPickerOpen] = useState(false);
  const [routePath, setRoutePath] = useState(() =>
    typeof window !== 'undefined' ? window.location.pathname : '/'
  );
  const [activeTab, setActiveTab] = useState(() =>
    resolveTabFromPath(typeof window !== 'undefined' ? window.location.pathname : '/') || 'dashboard'
  );
  const isNotFound = !isKnownRoute(routePath);
  const [aq, setAq] = useState(null);
  const [mlMetrics, setMlMetrics] = useState(null);
  const [profile, setProfile] = useState(PREVIEW_PROFILE_TEMPLATE);
  const [plan, setPlan] = useState(null);
  const [impact, setImpact] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const [mutationNotice, setMutationNotice] = useState('');

  const loadCityBundle = async (
    targetCity,
    profOverride = null,
    force = false,
    coords = liveCoords,
    activeUser = user
  ) => {
    setError('');
    try {
      const aqData = coords
        ? await api.getAirQualityByCoords(coords.lat, coords.lon, coords.name || 'Custom Location', force, coords)
        : await api.getAirQuality(targetCity, force);

      let profData = profOverride;
      if (!profData) {
        if (activeUser?.user_id) {
          profData = authProfile || (await api.getProfile(activeUser.user_id));
        } else {
          profData = PREVIEW_PROFILE_TEMPLATE;
        }
      }

      const resolvedCoords = coords
        ? {
            ...coords,
            name: coords.area || aqData.city_name,
            country: aqData.country || coords.country,
            state: aqData.state || coords.state,
            district: aqData.district || coords.district,
            taluka: aqData.taluka || coords.taluka,
            area: aqData.area || coords.area,
            pincode: aqData.pincode || coords.pincode,
          }
        : null;
      if (resolvedCoords) {
        setLiveCoords(resolvedCoords);
      }
      const lowerName = (aqData.city_name || '').toLowerCase();
      const matchedCity = ['delhi', 'mumbai', 'pune', 'bengaluru', 'nashik', 'thane', 'vasind'].find((c) => lowerName.includes(c));
      const effectiveCity = matchedCity || targetCity;
      if (matchedCity) {
        setCityId(matchedCity);
      }
      const updatedProf = { ...profData, city_id: effectiveCity };
      setAq(aqData);
      setProfile(updatedProf);

      const planPromise = api.getActionPlan(effectiveCity, updatedProf, resolvedCoords);
      const impactPromise = activeUser?.user_id
        ? api.getImpact(activeUser.user_id, effectiveCity, resolvedCoords)
        : Promise.resolve(null);
      const [planData, impactData] = await Promise.all([planPromise, impactPromise]);
      setPlan(planData);
      setImpact(impactData);
    } catch (err) {
      setError(err.message || 'Failed to connect to backend API.');
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    api.getCities().then(setCities).catch(() => {});
    api.getMlMetrics().then(setMlMetrics).catch(() => {});
  }, []);

  useEffect(() => {
    const onPopState = () => {
      const nextPath = window.location.pathname;
      setRoutePath(nextPath);
      const matched = resolveTabFromPath(nextPath);
      if (matched) setActiveTab(matched);
    };
    window.addEventListener('popstate', onPopState);
    return () => window.removeEventListener('popstate', onPopState);
  }, []);

  const navigateTab = (tabId) => {
    const nextUrl = tabId === 'dashboard' ? '/' : `/${tabId}`;
    if (typeof window !== 'undefined' && window.location.pathname !== nextUrl) {
      window.history.pushState({}, '', nextUrl);
    }
    setRoutePath(nextUrl);
    setActiveTab(tabId);
  };

  useEffect(() => {
    if (authLoading) return;
    // Restore city data cleanly after auth state resolves (and on login/logout transitions)
    if (user?.user_id) {
      loadCityBundle(cityId, authProfile || null, false, liveCoords, user);
      return;
    }

    setImpact(null);
    if (!aq && navigator.geolocation) {
      setLocating(true);
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const coords = {
            lat: Number(pos.coords.latitude.toFixed(4)),
            lon: Number(pos.coords.longitude.toFixed(4)),
            name: 'Custom Location',
          };
          setLocating(false);
          loadCityBundle(cityId, PREVIEW_PROFILE_TEMPLATE, false, coords, null);
        },
        () => {
          setLocating(false);
          loadCityBundle(cityId, PREVIEW_PROFILE_TEMPLATE, false, null, null);
        },
        { enableHighAccuracy: true, timeout: 6000 }
      );
    } else {
      loadCityBundle(cityId, PREVIEW_PROFILE_TEMPLATE, false, liveCoords, null);
    }
  }, [authLoading, user?.user_id]);

  useEffect(() => {
    const q = areaQuery.trim();
    if (q.length < 3) {
      setAreaResults([]);
      return;
    }
    const timer = setTimeout(() => {
      api.geocodeArea(q).then(setAreaResults).catch(() => {});
    }, 350);
    return () => clearTimeout(timer);
  }, [areaQuery]);

  const handleAreaSearch = async (e) => {
    e.preventDefault();
    const q = areaQuery.trim();
    if (q.length < 2) return;
    setError('');
    setMutationNotice('');
    try {
      const matches = await api.geocodeArea(q);
      setAreaResults(matches);
      if (!matches || matches.length === 0) {
        setMutationNotice(`No matching locations found for "${q}".`);
      }
    } catch (err) {
      setError(err?.message || 'Location search failed.');
    }
  };

  const handleSelectArea = (item) => {
    setAreaResults([]);
    setAreaQuery(item.name);
    const coords = { lat: item.lat, lon: item.lon, name: item.name };
    setLoading(true);
    loadCityBundle(cityId, profile, false, coords);
  };

  const handleCityChange = (newCity) => {
    setLiveCoords(null);
    setCityId(newCity);
    setLoading(true);
    loadCityBundle(newCity, profile, false, null);
  };

  const handleUseLiveLocation = () => {
    if (!navigator.geolocation) {
      setError('Geolocation is not supported by your browser.');
      return;
    }
    setLocating(true);
    setError('');
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        const coords = {
          lat: Number(pos.coords.latitude.toFixed(4)),
          lon: Number(pos.coords.longitude.toFixed(4)),
          name: 'Custom Location',
        };
        setLocating(false);
        setLoading(true);
        loadCityBundle(cityId, profile, false, coords);
      },
      (geoErr) => {
        setLocating(false);
        setError(`Location access denied or unavailable (${geoErr.message}).`);
      },
      { enableHighAccuracy: true, timeout: 10000 }
    );
  };

  const handleSaveProfile = async (nextProfile) => {
    setProfile(nextProfile);
    setMutationNotice('');
    if (!user?.user_id) {
      setMutationNotice('Local preview updated. Sign in or register to save household settings to your account.');
      try {
        const nextPlan = await api.getActionPlan(cityId, nextProfile, liveCoords);
        setPlan(nextPlan);
      } catch (err) {
        setError(err?.message || 'Failed to refresh action plan.');
      }
      return;
    }
    try {
      const serverProfile = await api.updateProfile(user.user_id, {
        ...nextProfile,
        profile_id: user.user_id,
      });
      setProfile(serverProfile);
      setAuthProfile(serverProfile);
    } catch (err) {
      if (err?.status === 401 || err?.status === 403) {
        setMutationNotice(err?.message || 'Sign in with your account to save profile changes.');
      } else {
        setError(err?.message || 'Failed to save profile.');
      }
    }
    try {
      const nextPlan = await api.getActionPlan(cityId, nextProfile, liveCoords);
      setPlan(nextPlan);
    } catch (err) {
      setError(err?.message || 'Failed to refresh action plan.');
    }
  };

  const handleLogAction = async (payload) => {
    setMutationNotice('');
    if (!user?.user_id) {
      setMutationNotice('Please sign in or register to log completed actions.');
      openAuthModal('login');
      return false;
    }
    try {
      const res = await api.logImpact(
        { ...payload, profile_id: user.user_id },
        cityId,
        liveCoords
      );
      setImpact(res);
      return true;
    } catch (err) {
      if (err?.status === 401 || err?.status === 403) {
        setMutationNotice(err?.message || 'Authenticated session and CSRF validation required.');
        return false;
      }
      throw err;
    }
  };

  const handleResetImpact = async () => {
    setMutationNotice('');
    if (!user?.user_id) {
      openAuthModal('login');
      return;
    }
    try {
      const res = await api.resetImpact(user.user_id);
      setImpact(res);
    } catch (err) {
      if (err?.status === 401 || err?.status === 403) {
        setMutationNotice(err?.message || 'Session authentication required (HTTP ' + err.status + ').');
      } else {
        setError(err?.message || 'Failed to reset impact logs.');
      }
    }
  };

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100">
      {/* Top Navbar */}
      <header className="sticky top-0 z-20 border-b border-slate-800/80 bg-slate-950/90 backdrop-blur">
        <div className="max-w-7xl mx-auto px-4 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="h-9 w-9 rounded-xl bg-gradient-to-br from-sky-400 to-emerald-400 flex items-center justify-center text-slate-950">
              <Wind className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-base font-bold tracking-tight text-white">
                VayuMitra · Urban Air Quality Assistant
              </h1>
              <p className="text-[11px] text-slate-400">
                From AQI Awareness to Personal Air Quality Action Intelligence
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <form onSubmit={handleAreaSearch} className="relative">
              <div className="flex items-center rounded-lg bg-slate-900 border border-slate-700 px-2.5 py-1">
                <Search className="w-3.5 h-3.5 text-slate-400 mr-1.5" />
                <input
                  type="text"
                  value={areaQuery}
                  onChange={(e) => setAreaQuery(e.target.value)}
                  placeholder="Search area (Thane, Andheri...)"
                  className="bg-transparent text-xs text-white placeholder-slate-400 focus:outline-none w-44"
                />
              </div>
              {areaResults.length > 0 && (
                <div className="absolute right-0 mt-1 w-72 rounded-xl border border-slate-700 bg-slate-900 shadow-2xl z-30 overflow-hidden">
                  {areaResults.map((item, idx) => (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => handleSelectArea(item)}
                      className="w-full text-left px-3 py-2 text-xs text-slate-200 hover:bg-slate-800 border-b border-slate-800 last:border-b-0 cursor-pointer"
                    >
                      <div className="font-semibold text-white">{item.name}</div>
                      <div className="text-[10px] text-slate-400 truncate">{item.display_name}</div>
                    </button>
                  ))}
                </div>
              )}
            </form>

            <button
              type="button"
              onClick={handleUseLiveLocation}
              disabled={locating}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-semibold border transition cursor-pointer ${
                liveCoords
                  ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40'
                  : 'bg-slate-900 hover:bg-slate-800 text-sky-300 border-slate-700'
              }`}
              title="Detect your live GPS coordinates and find the nearest monitoring station"
            >
              <LocateFixed className={`w-3.5 h-3.5 ${locating ? 'animate-spin' : ''}`} />
              {locating ? 'Locating...' : liveCoords ? `Live GPS: ${liveCoords.name}` : 'Use My Live Location'}
            </button>

            <button
              type="button"
              onClick={() => setPickerOpen(true)}
              className="flex items-center gap-1.5 rounded-lg border border-indigo-500/40 bg-indigo-500/15 px-3 py-1.5 text-xs font-medium text-indigo-200 hover:bg-indigo-500/25 transition"
              title="Choose Country -> State -> District -> Taluka -> Area / Pincode"
            >
              <MapPin className="w-3.5 h-3.5 text-indigo-300" />
              Region / Pincode
            </button>

            <span className="text-xs text-slate-400">City:</span>
            {(() => {
              const lowerAqName = (aq?.city_name || '').toLowerCase();
              const isPresetCityMatch =
                !liveCoords ||
                ['delhi', 'mumbai', 'pune', 'bengaluru', 'nashik', 'thane', 'vasind'].some((c) =>
                  lowerAqName.includes(c)
                );
              const selectValue = isPresetCityMatch ? cityId : '__custom__';
              return (
                <select
                  value={selectValue}
                  onChange={(e) => {
                    if (e.target.value !== '__custom__') handleCityChange(e.target.value);
                  }}
                  className="rounded-lg bg-slate-900 border border-slate-700 px-3 py-1.5 text-sm font-medium text-white"
                >
                  {!isPresetCityMatch && (
                    <option value="__custom__">
                      Custom: {liveCoords?.area || liveCoords?.name || aq?.city_name || 'GPS Location'}
                    </option>
                  )}
                  {(cities.length > 0
                    ? cities
                    : [
                        { id: 'mumbai', name: 'Mumbai' },
                        { id: 'delhi', name: 'Delhi' },
                        { id: 'pune', name: 'Pune' },
                        { id: 'bengaluru', name: 'Bengaluru' },
                        { id: 'nashik', name: 'Nashik' },
                        { id: 'thane', name: 'Thane' },
                        { id: 'vasind', name: 'Vasind' },
                      ]
                  ).map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.name}
                    </option>
                  ))}
                </select>
              );
            })()}

            {user ? (
              <div className="flex items-center gap-2 ml-1 pl-2 border-l border-slate-800">
                <span
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-emerald-500/15 border border-emerald-500/30 text-xs text-emerald-200 max-w-[170px] truncate"
                  title={user.email}
                >
                  <UserCheck className="w-3.5 h-3.5 shrink-0 text-emerald-400" />
                  <span className="truncate">{user.display_name || user.email}</span>
                </span>
                <button
                  type="button"
                  onClick={logout}
                  className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-300 cursor-pointer"
                >
                  <LogOut className="w-3.5 h-3.5" />
                  Sign Out
                </button>
              </div>
            ) : (
              <div className="flex items-center gap-1.5 ml-1 pl-2 border-l border-slate-800">
                <button
                  type="button"
                  onClick={() => openAuthModal('login')}
                  className="inline-flex items-center gap-1 px-3 py-1 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-semibold text-xs cursor-pointer"
                >
                  <LogIn className="w-3.5 h-3.5" />
                  Sign In
                </button>
                <button
                  type="button"
                  onClick={() => openAuthModal('register')}
                  className="px-2.5 py-1 rounded-lg bg-slate-900 hover:bg-slate-800 border border-slate-700 text-xs text-slate-200 cursor-pointer"
                >
                  Register
                </button>
              </div>
            )}
          </div>
        </div>

        {/* 7-Screen Navigation Tabs */}
        <nav className="max-w-7xl mx-auto px-4 flex gap-1 overflow-x-auto pb-2">
          {TABS.map((t) => {
            const Icon = t.icon;
            const active = !isNotFound && activeTab === t.id;
            return (
              <button
                key={t.id}
                onClick={() => navigateTab(t.id)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium whitespace-nowrap transition cursor-pointer ${
                  active
                    ? 'bg-sky-500 text-slate-950 font-semibold'
                    : 'text-slate-300 hover:bg-slate-900'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                {t.label}
              </button>
            );
          })}
        </nav>
      </header>

      {/* Main Content */}
      <main className="max-w-7xl mx-auto px-4 py-6">
        {error && (
          <div className="mb-4 rounded-xl border border-red-500/40 bg-red-500/10 p-4 text-sm text-red-300">
            {error}
          </div>
        )}
        {mutationNotice && (
          <div className="mb-4 rounded-xl border border-amber-500/40 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
            {mutationNotice}
          </div>
        )}

        {isNotFound ? (
          <NotFoundPage currentPath={routePath} onGoHome={() => navigateTab('dashboard')} />
        ) : loading ? (
          <DashboardSkeleton />
        ) : !aq ? (
          <div className="my-8 rounded-2xl border border-slate-800 bg-slate-900/75 p-8 text-center space-y-4">
            <h2 className="text-lg font-semibold text-white">Live air quality data could not be loaded</h2>
            <p className="text-sm text-slate-400">
              {error || 'Check your connection or backend status and retry.'}
            </p>
            <button
              type="button"
              onClick={() => {
                setLoading(true);
                loadCityBundle(cityId, profile, false, liveCoords);
              }}
              className="rounded-xl bg-sky-500 hover:bg-sky-400 px-5 py-2 text-sm font-semibold text-slate-950 transition cursor-pointer"
            >
              Retry Live Data
            </button>
          </div>
        ) : (
          <>
            {activeTab === 'dashboard' && (
              <DashboardScreen
                aq={aq}
                cityId={cityId}
                mlMetrics={mlMetrics}
                liveCoords={liveCoords}
                refreshing={refreshing}
                onSelectStation={(st) => {
                  if (st?.latitude && st?.longitude) {
                    setLoading(true);
                    loadCityBundle(cityId, profile, false, {
                      lat: st.latitude,
                      lon: st.longitude,
                      name: st.station_name,
                    });
                  }
                }}
                onRefresh={() => {
                  setRefreshing(true);
                  loadCityBundle(cityId, profile, true, liveCoords);
                }}
              />
            )}
            {activeTab === 'routine' && <RoutineScreen plan={plan} cityId={cityId} liveCoords={liveCoords} />}
            {activeTab === 'indoor' && (
              <IndoorScreen
                profile={profile}
                onSaveProfile={handleSaveProfile}
                plan={plan}
                user={user}
                onOpenAuth={openAuthModal}
                onRefreshPlan={() => loadCityBundle(cityId, profile, false, liveCoords)}
              />
            )}
            {activeTab === 'sustainable' && (
              <SustainableScreen
                plan={plan}
                onLogAction={handleLogAction}
                user={user}
                onOpenAuth={openAuthModal}
              />
            )}
            {activeTab === 'impact' && (
              <ImpactScreen
                impact={impact}
                onResetImpact={handleResetImpact}
                user={user}
                onOpenAuth={openAuthModal}
              />
            )}
            {activeTab === 'chat' && (
              <ChatScreen
                key={user?.user_id || 'anon'}
                cityId={cityId}
                profile={profile}
                liveCoords={liveCoords}
              />
            )}
            {activeTab === 'community' && (
              <CommunityScreen
                cityId={cityId}
                aq={aq}
                liveCoords={liveCoords}
                user={user}
                onOpenAuth={openAuthModal}
              />
            )}
          </>
        )}
      </main>

      <AuthPanel />

      <LocationPicker
        isOpen={pickerOpen}
        onClose={() => setPickerOpen(false)}
        onApplyLocation={(resolved) => {
          if (resolved?.lat != null && resolved?.lon != null) {
            setLoading(true);
            loadCityBundle(cityId, profile, false, {
              lat: resolved.lat,
              lon: resolved.lon,
              name: resolved.area || resolved.taluka || resolved.district || 'Selected Region',
              country: resolved.country,
              state: resolved.state,
              district: resolved.district,
              taluka: resolved.taluka,
              area: resolved.area,
              pincode: resolved.pincode,
            });
          }
        }}
      />
    </div>
  );
}
