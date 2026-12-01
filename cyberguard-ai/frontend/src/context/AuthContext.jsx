import React, { createContext, useContext, useEffect, useState } from "react";
import { apiFetch, clearSession, getStoredToken, getStoredUser, setSession } from "../api/client";

const AuthContext = createContext(null);

export const ROLE_META = {
  admin: {
    label: "System Admin",
    badgeClass: "bg-cyan-500/15 text-cyan-300 border-cyan-500/40",
    allowedRoutes: ["dashboard", "logs", "threats", "evidence", "investigations", "users", "blueprint"],
  },
  analyst: {
    label: "Security Analyst",
    badgeClass: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40",
    allowedRoutes: ["dashboard", "logs", "threats", "blueprint"],
  },
  investigator: {
    label: "Forensics Investigator",
    badgeClass: "bg-amber-500/15 text-amber-300 border-amber-500/40",
    allowedRoutes: ["dashboard", "threats", "evidence", "blueprint"],
  },
  manager: {
    label: "IT Manager",
    badgeClass: "bg-violet-500/15 text-violet-300 border-violet-500/40",
    allowedRoutes: ["dashboard", "investigations", "blueprint"],
  },
};

export function AuthProvider({ children }) {
  const [user, setUser] = useState(() => getStoredUser());
  const [token, setToken] = useState(() => getStoredToken());
  const [loading, setLoading] = useState(Boolean(getStoredToken()));

  useEffect(() => {
    let active = true;
    async function verify() {
      if (!token) {
        setLoading(false);
        return;
      }
      try {
        const me = await apiFetch("/api/auth/me");
        if (active) {
          setUser(me);
          setSession(token, me);
        }
      } catch {
        if (active) {
          clearSession();
          setUser(null);
          setToken(null);
        }
      } finally {
        if (active) setLoading(false);
      }
    }
    verify();
    return () => {
      active = false;
    };
  }, [token]);

  async function login(username, password) {
    const data = await apiFetch("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ username, password }),
    });
    setSession(data.access_token, data.user);
    setToken(data.access_token);
    setUser(data.user);
    return data.user;
  }

  function logout() {
    clearSession();
    setToken(null);
    setUser(null);
  }

  function canAccess(routeKey) {
    if (!user) return false;
    return ROLE_META[user.role]?.allowedRoutes.includes(routeKey) ?? false;
  }

  return (
    <AuthContext.Provider value={{ user, token, loading, login, logout, canAccess }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  return useContext(AuthContext);
}
