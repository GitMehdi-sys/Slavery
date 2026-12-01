'use client';

import React, { createContext, useContext, useEffect, useState, useCallback } from 'react';
import { authApi, tokenStorage } from './api';
import type { UserProfile } from './types';

interface AuthContextValue {
  user: UserProfile | null;
  loading: boolean;
  isLoggedIn: boolean;
  isSuperAdmin: boolean;
  login: (email: string, password: string, totpCode?: string) => Promise<UserProfile>;
  register: (email: string, password: string, gamertag: string) => Promise<UserProfile>;
  logout: () => Promise<void>;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserProfile | null>(null);
  const [loading, setLoading] = useState(true);

  const refreshUser = useCallback(async () => {
    if (!tokenStorage.getAccess()) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await authApi.me();
      setUser(me);
    } catch {
      tokenStorage.clear();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshUser();
  }, [refreshUser]);

  const login = async (email: string, password: string, totpCode = '') => {
    const loggedIn = await authApi.login(email, password, totpCode);
    setUser(loggedIn);
    return loggedIn;
  };

  const register = async (email: string, password: string, gamertag: string) => {
    const created = await authApi.register(email, password, gamertag);
    setUser(created);
    return created;
  };

  const logout = async () => {
    await authApi.logout();
    setUser(null);
  };

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        isLoggedIn: !!user,
        isSuperAdmin: !!user?.is_superadmin,
        login,
        register,
        logout,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
