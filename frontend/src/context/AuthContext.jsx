import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { api, setCsrfToken, setUnauthorizedHandler } from '../api';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [authProfile, setAuthProfile] = useState(null);
  const [authLoading, setAuthLoading] = useState(true);
  const [authModalMode, setAuthModalMode] = useState(null); // null | 'login' | 'register'
  const [authNotice, setAuthNotice] = useState('');

  const clearSessionState = useCallback((notice = '') => {
    setCsrfToken('');
    setUser(null);
    setAuthProfile(null);
    if (notice) {
      setAuthNotice(notice);
    }
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => {
      clearSessionState('Your session expired or is no longer valid. Please sign in again.');
      setAuthModalMode('login');
    });
    return () => setUnauthorizedHandler(null);
  }, [clearSessionState]);

  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const res = await api.authMe();
        if (!active) return;
        setCsrfToken(res.csrf_token || '');
        setUser(res.user || null);
        setAuthProfile(res.profile || null);
      } catch {
        if (!active) return;
        setCsrfToken('');
        setUser(null);
        setAuthProfile(null);
      } finally {
        if (active) setAuthLoading(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);

  const login = async ({ email, password }) => {
    const res = await api.authLogin({ email, password });
    setCsrfToken(res.csrf_token || '');
    setUser(res.user || null);
    setAuthProfile(res.profile || null);
    setAuthNotice('');
    setAuthModalMode(null);
    return res;
  };

  const register = async ({ email, password, display_name }) => {
    const payload = { email, password };
    if (display_name && display_name.trim()) {
      payload.display_name = display_name.trim();
    }
    const res = await api.authRegister(payload);
    setCsrfToken(res.csrf_token || '');
    setUser(res.user || null);
    setAuthProfile(res.profile || null);
    setAuthNotice('');
    setAuthModalMode(null);
    return res;
  };

  const loginWithGoogle = useCallback(async (credential) => {
    const res = await api.authGoogle(credential);
    setCsrfToken(res.csrf_token || '');
    setUser(res.user || null);
    setAuthProfile(res.profile || null);
    setAuthNotice('');
    setAuthModalMode(null);
    return res;
  }, []);

  const logout = async () => {
    try {
      await api.authLogout();
    } catch {
      // Clear client state even if server session already expired
    } finally {
      clearSessionState('');
    }
  };

  const openAuthModal = useCallback((mode = 'login') => {
    setAuthNotice('');
    setAuthModalMode(mode);
  }, []);

  const closeAuthModal = useCallback(() => {
    setAuthModalMode(null);
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        authProfile,
        setAuthProfile,
        authLoading,
        authModalMode,
        authNotice,
        openAuthModal,
        closeAuthModal,
        login,
        register,
        loginWithGoogle,
        logout,
        clearSessionState,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error('useAuth must be used inside AuthProvider');
  }
  return ctx;
}
