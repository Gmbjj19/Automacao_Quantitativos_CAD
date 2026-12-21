import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { api, getStoredCompanyId, getStoredToken, setStoredCompanyId, setStoredToken } from '../api/client';

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  const loadSession = useCallback(async () => {
    const token = getStoredToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await api.me();
      if (me.active_company_id) {
        setStoredCompanyId(me.active_company_id);
      }
      setUser(me);
    } catch {
      setStoredToken(null);
      setStoredCompanyId(null);
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadSession();
  }, [loadSession]);

  const login = async (email, password) => {
    const res = await api.login({ email, password });
    setStoredToken(res.access_token);
    if (res.user.active_company_id) {
      setStoredCompanyId(res.user.active_company_id);
    }
    setUser(res.user);
    return res.user;
  };

  const register = async (payload) => {
    const res = await api.register(payload);
    setStoredToken(res.access_token);
    if (res.user.active_company_id) {
      setStoredCompanyId(res.user.active_company_id);
    }
    setUser(res.user);
    return res.user;
  };

  const switchCompany = async (companyId) => {
    setStoredCompanyId(companyId);
    const me = await api.me();
    setUser(me);
  };

  const logout = () => {
    setStoredToken(null);
    setStoredCompanyId(null);
    setUser(null);
  };

  const hasPermission = (perm) => {
    if (!user) return false;
    const perms = user.permissions || [];
    return perms.includes('*') || perms.includes(perm);
  };

  const activeCompany =
    user?.companies?.find((c) => c.id === (user.active_company_id || getStoredCompanyId())) ||
    user?.companies?.[0] ||
    null;

  return (
    <AuthContext.Provider
      value={{
        user,
        activeCompany,
        loading,
        login,
        register,
        logout,
        switchCompany,
        refreshUser: loadSession,
        hasPermission,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
