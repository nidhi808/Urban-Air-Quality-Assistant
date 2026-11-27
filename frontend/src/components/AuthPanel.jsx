import React, { useState } from 'react';
import { Lock, ShieldCheck, UserPlus, X } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { validateCredentialsInput } from '../utils/authSession';

export default function AuthPanel() {
  const { authModalMode, openAuthModal, closeAuthModal, login, register, authNotice } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');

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

        <p className="text-[11px] text-slate-400 leading-relaxed">
          Note: Password reset, email verification, and MFA are not currently enabled. Keep your password stored safely in a password manager.
        </p>
      </div>
    </div>
  );
}
