import React, { useEffect, useRef, useState } from 'react';
import { Lock, ShieldCheck, UserPlus, X } from 'lucide-react';
import { api } from '../api';
import { useAuth } from '../context/AuthContext';
import { validateCredentialsInput } from '../utils/authSession';

const GSI_SCRIPT_ID = 'google-identity-services-script';
const GSI_SCRIPT_SRC = 'https://accounts.google.com/gsi/client';

function GoogleGIcon() {
  return (
    <svg className="w-4 h-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#EA4335"
        d="M12 10.2v3.9h5.5c-.2 1.3-1.5 3.8-5.5 3.8-3.3 0-6-2.7-6-6s2.7-6 6-6c1.9 0 3.1.8 3.9 1.5l2.7-2.6C16.9 3.2 14.7 2.2 12 2.2 6.6 2.2 2.2 6.6 2.2 12S6.6 21.8 12 21.8c6.9 0 9.6-4.8 9.6-7.3 0-.5-.1-.9-.1-1.3H12z"
      />
      <path
        fill="#34A853"
        d="M3.3 7.4l3.2 2.3C7.4 7.7 9.5 6 12 6c1.9 0 3.1.8 3.9 1.5l2.7-2.6C16.9 3.2 14.7 2.2 12 2.2 8.2 2.2 4.9 4.4 3.3 7.4z"
      />
      <path
        fill="#FBBC05"
        d="M12 21.8c2.6 0 4.9-.9 6.5-2.4l-3-2.5c-.8.6-1.9 1-3.5 1-2.6 0-4.8-1.7-5.6-4.1l-3.2 2.5c1.6 3.2 4.9 5.5 8.8 5.5z"
      />
      <path
        fill="#4285F4"
        d="M21.6 14.5c0-.5-.1-.9-.1-1.3H12v3.9h5.5c-.3 1.2-1 2.2-2 2.9l3 2.5c1.8-1.6 3.1-4.1 3.1-8z"
      />
    </svg>
  );
}

export default function AuthPanel() {
  const { authModalMode, openAuthModal, closeAuthModal, login, register, loginWithGoogle, authNotice } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [googleConfig, setGoogleConfig] = useState({ loaded: false, enabled: false, client_id: '' });
  const [gsiReady, setGsiReady] = useState(false);
  const googleBtnRef = useRef(null);

  useEffect(() => {
    if (!authModalMode) return;
    let active = true;
    api
      .authGoogleConfig()
      .then((cfg) => {
        if (!active) return;
        setGoogleConfig({
          loaded: true,
          enabled: Boolean(cfg?.enabled && cfg?.client_id),
          client_id: cfg?.client_id || '',
        });
      })
      .catch(() => {
        if (!active) return;
        setGoogleConfig({ loaded: true, enabled: false, client_id: '' });
      });
    return () => {
      active = false;
    };
  }, [authModalMode]);

  useEffect(() => {
    if (!authModalMode || !googleConfig.enabled || !googleConfig.client_id) return;

    const renderButton = () => {
      if (!window.google?.accounts?.id || !googleBtnRef.current) return;
      window.google.accounts.id.initialize({
        client_id: googleConfig.client_id,
        callback: async (response) => {
          if (!response?.credential) {
            setError('Google did not return a valid credential.');
            return;
          }
          setError('');
          setSubmitting(true);
          try {
            await loginWithGoogle(response.credential);
            setPassword('');
          } catch (err) {
            setError(err?.message || 'Google Sign-In failed.');
          } finally {
            setSubmitting(false);
          }
        },
      });
      googleBtnRef.current.innerHTML = '';
      window.google.accounts.id.renderButton(googleBtnRef.current, {
        theme: 'filled_black',
        size: 'large',
        shape: 'rectangular',
        text: 'continue_with',
        width: 368,
      });
      setGsiReady(true);
    };

    if (window.google?.accounts?.id) {
      renderButton();
      return;
    }

    let script = document.getElementById(GSI_SCRIPT_ID);
    const onLoad = () => renderButton();
    const onError = () => {
      setGsiReady(false);
      setError('Could not load Google Sign-In script. Check your internet connection or use email/password.');
    };

    if (!script) {
      script = document.createElement('script');
      script.id = GSI_SCRIPT_ID;
      script.src = GSI_SCRIPT_SRC;
      script.async = true;
      script.defer = true;
      document.head.appendChild(script);
    }
    script.addEventListener('load', onLoad);
    script.addEventListener('error', onError);
    return () => {
      script.removeEventListener('load', onLoad);
      script.removeEventListener('error', onError);
    };
  }, [authModalMode, googleConfig.enabled, googleConfig.client_id, loginWithGoogle]);

  if (!authModalMode) return null;
  const isRegister = authModalMode === 'register';

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    const validationErr = validateCredentialsInput({
      mode: isRegister ? 'register' : 'login',
      email,
      password,
    });
    if (validationErr) {
      setError(validationErr);
      return;
    }

    setSubmitting(true);
    try {
      if (isRegister) {
        await register({ email: email.trim(), password, display_name: displayName });
      } else {
        await login({ email: email.trim(), password });
      }
      setPassword('');
    } catch (err) {
      setError(err?.message || 'Authentication failed.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/80 backdrop-blur-sm p-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-slate-900 p-6 shadow-2xl space-y-5">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold text-white flex items-center gap-2">
              {isRegister ? (
                <UserPlus className="w-5 h-5 text-emerald-400" />
              ) : (
                <Lock className="w-5 h-5 text-sky-400" />
              )}
              {isRegister ? 'Create Your Account' : 'Sign In to VayuMitra'}
            </h2>
            <p className="text-xs text-slate-400 mt-1">
              Session cookies are stored HttpOnly on the server; passwords use Argon2id hashing.
            </p>
          </div>
          <button
            type="button"
            onClick={closeAuthModal}
            className="p-1 rounded-lg text-slate-400 hover:text-white hover:bg-slate-800 cursor-pointer"
            aria-label="Close authentication dialog"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex gap-2 rounded-xl bg-slate-950 p-1 border border-slate-800">
          <button
            type="button"
            onClick={() => {
              setError('');
              openAuthModal('login');
            }}
            className={`flex-1 py-1.5 rounded-lg text-xs font-semibold transition cursor-pointer ${
              !isRegister ? 'bg-sky-500 text-slate-950' : 'text-slate-300 hover:text-white'
            }`}
          >
            Sign In
          </button>
          <button
            type="button"
            onClick={() => {
              setError('');
              openAuthModal('register');
            }}
            className={`flex-1 py-1.5 rounded-lg text-xs font-semibold transition cursor-pointer ${
              isRegister ? 'bg-emerald-500 text-slate-950' : 'text-slate-300 hover:text-white'
            }`}
          >
            Register
          </button>
        </div>

        {authNotice && (
          <div className="rounded-xl border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs text-amber-200">
            {authNotice}
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-red-500/40 bg-red-500/10 px-3 py-2 text-xs text-red-200">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit} className="space-y-3.5">
          {isRegister && (
            <label className="block space-y-1 text-xs">
              <span className="text-slate-300 font-medium">Display Name (optional)</span>
              <input
                type="text"
                maxLength={120}
                value={displayName}
                onChange={(e) => setDisplayName(e.target.value)}
                placeholder="e.g. Aarav Sharma"
                className="w-full rounded-xl bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white placeholder-slate-500"
              />
            </label>
          )}

          <label className="block space-y-1 text-xs">
            <span className="text-slate-300 font-medium">Email Address</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="you@example.com"
              className="w-full rounded-xl bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white placeholder-slate-500"
            />
          </label>

          <label className="block space-y-1 text-xs">
            <span className="text-slate-300 font-medium">
              Password {isRegister && <span className="text-slate-400">(minimum 12 characters)</span>}
            </span>
            <input
              type="password"
              required
              minLength={isRegister ? 12 : 1}
              autoComplete={isRegister ? 'new-password' : 'current-password'}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder={isRegister ? 'At least 12 characters' : 'Your password'}
              className="w-full rounded-xl bg-slate-950 border border-slate-700 px-3 py-2 text-sm text-white placeholder-slate-500"
            />
          </label>

          <button
            type="submit"
            disabled={submitting}
            className="w-full py-2.5 rounded-xl bg-sky-500 hover:bg-sky-400 disabled:opacity-60 text-slate-950 font-semibold text-sm flex items-center justify-center gap-2 transition cursor-pointer"
          >
            <ShieldCheck className="w-4 h-4" />
            {submitting
              ? isRegister
                ? 'Creating account...'
                : 'Signing in...'
              : isRegister
                ? 'Create Account'
                : 'Sign In'}
          </button>
        </form>

        <div className="flex items-center gap-3">
          <div className="h-px flex-1 bg-slate-800" />
          <span className="text-[11px] uppercase tracking-wider text-slate-500">or</span>
          <div className="h-px flex-1 bg-slate-800" />
        </div>

        {googleConfig.enabled ? (
          <div className="flex flex-col items-center gap-1.5">
            <div ref={googleBtnRef} className="min-h-[40px] flex items-center justify-center w-full" />
            {!gsiReady && (
              <p className="text-[11px] text-slate-400">Loading Google Sign-In...</p>
            )}
          </div>
        ) : (
          <button
            type="button"
            disabled={submitting}
            onClick={() =>
              setError(
                googleConfig.loaded
                  ? 'Google Sign-In is not configured yet. Add GOOGLE_CLIENT_ID to your .env file and restart the backend.'
                  : 'Checking Google Sign-In configuration...'
              )
            }
            className="w-full py-2.5 rounded-xl border border-slate-700 bg-slate-950 hover:bg-slate-800/80 disabled:opacity-60 text-slate-100 font-medium text-sm flex items-center justify-center gap-2.5 transition cursor-pointer"
          >
            <GoogleGIcon />
            Continue with Google
          </button>
        )}

        <p className="text-[11px] text-slate-400 leading-relaxed">
          Note: Password reset, email verification, and MFA are not currently enabled. Keep your password stored safely in a password manager.
        </p>
      </div>
    </div>
  );
}
