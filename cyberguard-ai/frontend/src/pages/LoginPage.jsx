import React, { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { AlertCircle, KeyRound, Lock, Shield, UserCheck } from "lucide-react";
import { useAuth } from "../context/AuthContext";

const DEMO_ACCOUNTS = [
  {
    role: "Admin",
    username: "admin",
    password: "admin123",
    desc: "Full access + User & Role Management",
    accent: "border-cyan-500/40 hover:border-cyan-400 bg-cyan-500/5 text-cyan-300",
  },
  {
    role: "Security Analyst",
    username: "analyst",
    password: "analyst123",
    desc: "Dashboard, Log Ingestion, Threat Detection & Timeline",
    accent: "border-emerald-500/40 hover:border-emerald-400 bg-emerald-500/5 text-emerald-300",
  },
  {
    role: "Forensics Investigator",
    username: "investigator",
    password: "investigator123",
    desc: "Dashboard, SHA-256 Evidence Vault, Incident Timeline",
    accent: "border-amber-500/40 hover:border-amber-400 bg-amber-500/5 text-amber-300",
  },
  {
    role: "IT Manager",
    username: "manager",
    password: "manager123",
    desc: "Dashboard, Investigation Reports, AI Assistant",
    accent: "border-violet-500/40 hover:border-violet-400 bg-violet-500/5 text-violet-300",
  },
];

export default function LoginPage() {
  const { user, login } = useAuth();
  const navigate = useNavigate();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [submitting, setSubmitting] = useState(false);

  if (user) {
    return <Navigate to="/dashboard" replace />;
  }

  async function submitCredentials(u, p) {
    setError("");
    setSubmitting(true);
    try {
      await login(u, p);
      navigate("/dashboard");
    } catch (err) {
      setError(err.message || "Authentication failed.");
    } finally {
      setSubmitting(false);
    }
  }

  function handleFormSubmit(e) {
    e.preventDefault();
    submitCredentials(username, password);
  }

  return (
    <div className="min-h-screen bg-[#0B1120] flex flex-col justify-center items-center px-4 py-10 relative overflow-hidden">
      {/* Subtle SOC grid backdrop */}
      <div
        className="pointer-events-none absolute inset-0 opacity-20"
        style={{
          backgroundImage:
            "radial-gradient(circle at 1px 1px, rgba(6,182,212,0.25) 1px, transparent 0)",
          backgroundSize: "28px 28px",
        }}
      />

      <div className="relative z-10 w-full max-w-4xl grid md:grid-cols-5 rounded-2xl border border-slate-800 bg-[#111827]/95 shadow-2xl overflow-hidden">
        {/* Left Branding & Credentials Form */}
        <div className="md:col-span-3 p-8">
          <div className="flex items-center gap-3 mb-6">
            <div className="h-11 w-11 rounded-xl bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center">
              <Shield className="h-6 w-6 text-cyan-400" />
            </div>
            <div>
              <h1 className="text-xl font-bold tracking-tight text-white">CyberGuard AI</h1>
              <p className="text-xs font-mono text-cyan-400">
                Autonomous Investigation &amp; Digital Forensics
              </p>
            </div>
          </div>

          <p className="text-sm text-slate-400 mb-6">
            Sign in with your assigned SOC role to access log ingestion, anomaly timelines, SHA-256
            evidence verification, and forensic reporting.
          </p>

          {error && (
            <div className="mb-5 flex items-center gap-2.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-sm text-rose-200">
              <AlertCircle className="h-4 w-4 text-rose-400 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleFormSubmit} className="space-y-4">
            <div>
              <label className="block text-xs font-mono uppercase tracking-wider text-slate-400 mb-1.5">
                Username
              </label>
              <div className="relative">
                <UserCheck className="h-4 w-4 text-slate-500 absolute left-3.5 top-3" />
                <input
                  type="text"
                  required
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  placeholder="admin / analyst / investigator / manager"
                  className="w-full rounded-lg border border-slate-700 bg-[#0B1120] pl-10 pr-4 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-xs font-mono uppercase tracking-wider text-slate-400 mb-1.5">
                Password
              </label>
              <div className="relative">
                <Lock className="h-4 w-4 text-slate-500 absolute left-3.5 top-3" />
                <input
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter password"
                  className="w-full rounded-lg border border-slate-700 bg-[#0B1120] pl-10 pr-4 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={submitting}
              className="w-full rounded-lg bg-cyan-500 hover:bg-cyan-400 disabled:opacity-50 text-slate-950 font-semibold py-2.5 text-sm transition flex items-center justify-center gap-2"
            >
              <KeyRound className="h-4 w-4" />
              {submitting ? "Authenticating..." : "Authenticate Session"}
            </button>
          </form>

          <div className="mt-6 pt-5 border-t border-slate-800 flex items-center justify-between text-xs text-slate-500">
            <span className="font-mono">FR-01 · NFR-03 RBAC Enforced</span>
            <span className="font-mono text-emerald-400">● Local Single-Instance Mode</span>
          </div>
        </div>

        {/* Right Quick-Fill Demo Accounts */}
        <div className="md:col-span-2 bg-[#0F172A] border-t md:border-t-0 md:border-l border-slate-800 p-6 flex flex-col justify-between">
          <div>
            <div className="text-xs font-mono uppercase tracking-widest text-cyan-400 mb-1">
              Demo Quick Login
            </div>
            <h2 className="text-sm font-semibold text-slate-200 mb-4">
              One-Click Role Profiles (Week 1–3 MVP)
            </h2>

            <div className="space-y-2.5">
              {DEMO_ACCOUNTS.map((acct) => (
                <button
                  key={acct.username}
                  type="button"
                  disabled={submitting}
                  onClick={() => {
                    setUsername(acct.username);
                    setPassword(acct.password);
                    submitCredentials(acct.username, acct.password);
                  }}
                  className={`w-full text-left rounded-xl border p-3 transition ${acct.accent}`}
                >
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-semibold">{acct.role}</span>
                    <span className="text-[11px] font-mono opacity-85">
                      {acct.username} / {acct.password}
                    </span>
                  </div>
                  <p className="text-xs text-slate-400 mt-1">{acct.desc}</p>
                </button>
              ))}
            </div>
          </div>

          <p className="text-[11px] text-slate-500 mt-5 font-mono">
            Dept. of AIML, JNNCE · Mini-Project BAI586
          </p>
        </div>
      </div>
    </div>
  );
}
