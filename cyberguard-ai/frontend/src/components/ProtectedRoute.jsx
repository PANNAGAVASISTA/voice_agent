import React from "react";
import { Navigate, Link } from "react-router-dom";
import { ShieldAlert } from "lucide-react";
import { useAuth } from "../context/AuthContext";

export default function ProtectedRoute({ routeKey, children }) {
  const { user, loading, canAccess } = useAuth();

  if (loading) {
    return (
      <div className="min-h-screen bg-[#0B1120] flex items-center justify-center text-cyan-400 font-mono text-sm">
        Initializing CyberGuard AI session...
      </div>
    );
  }

  if (!user) {
    return <Navigate to="/login" replace />;
  }

  if (routeKey && !canAccess(routeKey)) {
    return (
      <div className="rounded-xl border border-rose-500/30 bg-[#111827] p-8 max-w-xl mx-auto mt-10 text-center">
        <ShieldAlert className="h-12 w-12 text-rose-400 mx-auto mb-3" />
        <h2 className="text-lg font-semibold text-slate-100">Access Restricted by RBAC Policy</h2>
        <p className="text-sm text-slate-400 mt-2">
          Your current role (<span className="font-mono text-cyan-300">{user.role}</span>) is not authorized to view this module.
        </p>
        <Link
          to="/dashboard"
          className="inline-flex items-center mt-5 rounded-lg bg-cyan-500/15 border border-cyan-500/40 px-4 py-2 text-sm font-medium text-cyan-300 hover:bg-cyan-500/25 transition"
        >
          Return to Overview Dashboard
        </Link>
      </div>
    );
  }

  return children;
}
