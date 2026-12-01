import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  AlertTriangle,
  FileSearch,
  HardDrive,
  ShieldCheck,
  Terminal,
} from "lucide-react";
import { apiFetch } from "../api/client";
import { useAuth } from "../context/AuthContext";

const SEVERITY_COLORS = {
  CRITICAL: { bar: "bg-rose-500", badge: "bg-rose-500/15 text-rose-300 border-rose-500/40" },
  HIGH: { bar: "bg-amber-500", badge: "bg-amber-500/15 text-amber-300 border-amber-500/40" },
  MEDIUM: { bar: "bg-cyan-500", badge: "bg-cyan-500/15 text-cyan-300 border-cyan-500/40" },
  LOW: { bar: "bg-emerald-500", badge: "bg-emerald-500/15 text-emerald-300 border-emerald-500/40" },
};

export default function DashboardPage() {
  const { canAccess } = useAuth();
  const [data, setData] = useState(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch("/api/dashboard/overview")
      .then(setData)
      .catch((err) => setError(err.message));
  }, []);

  if (error) {
    return (
      <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 p-5 text-sm text-rose-200">
        {error}
      </div>
    );
  }

  if (!data) {
    return <div className="text-sm font-mono text-slate-400">Loading SOC telemetry...</div>;
  }

  const { kpis, severity_distribution, recent_alerts } = data;
  const maxSeverityCount = Math.max(1, ...severity_distribution.map((s) => s.count));

  const cards = [
    {
      label: "Total Logs Parsed",
      value: kpis.total_logs_parsed,
      sub: `${kpis.total_log_files} ingested log file(s)`,
      icon: Terminal,
      accent: "text-cyan-400 bg-cyan-500/10 border-cyan-500/30",
    },
    {
      label: "Flagged Anomalies",
      value: kpis.flagged_anomalies,
      sub: "Rule-based + Isolation Forest",
      icon: AlertTriangle,
      accent: "text-rose-400 bg-rose-500/10 border-rose-500/30",
    },
    {
      label: "Verified Evidence Items",
      value: `${kpis.verified_evidence_items}/${kpis.total_evidence_items}`,
      sub:
        kpis.tampered_evidence_items > 0
          ? `${kpis.tampered_evidence_items} TAMPERED ALERT`
          : "All SHA-256 digests intact",
      icon: HardDrive,
      accent:
        kpis.tampered_evidence_items > 0
          ? "text-amber-400 bg-amber-500/10 border-amber-500/30"
          : "text-emerald-400 bg-emerald-500/10 border-emerald-500/30",
    },
    {
      label: "Active Investigations",
      value: kpis.active_investigations,
      sub: "Open & In-Review cases",
      icon: FileSearch,
      accent: "text-violet-400 bg-violet-500/10 border-violet-500/30",
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white tracking-tight">
            Security Operations Overview
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Real-time telemetry summary across ingested logs, threat detections, evidence vault, and
            active cases.
          </p>
        </div>
        <div className="flex items-center gap-2">
          {canAccess("logs") && (
            <Link
              to="/logs"
              className="rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-3.5 py-2 text-xs font-semibold text-cyan-300 hover:bg-cyan-500/25 transition"
            >
              + Ingest Security Log
            </Link>
          )}
          {canAccess("evidence") && (
            <Link
              to="/evidence"
              className="rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3.5 py-2 text-xs font-semibold text-emerald-300 hover:bg-emerald-500/25 transition"
            >
              Verify SHA-256 Vault
            </Link>
          )}
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        {cards.map((card) => {
          const Icon = card.icon;
          return (
            <div
              key={card.label}
              className="rounded-xl border border-slate-800 bg-[#111827] p-5 flex items-start justify-between"
            >
              <div>
                <p className="text-xs font-mono uppercase tracking-wider text-slate-400">
                  {card.label}
                </p>
                <p className="text-3xl font-bold text-white mt-2 font-mono">{card.value}</p>
                <p className="text-xs text-slate-400 mt-1.5">{card.sub}</p>
              </div>
              <div className={`h-10 w-10 rounded-lg border flex items-center justify-center ${card.accent}`}>
                <Icon className="h-5 w-5" />
              </div>
            </div>
          );
        })}
      </div>

      {/* Severity Distribution & Recent Alerts */}
      <div className="grid grid-cols-1 lg:grid-cols-5 gap-6">
        <div className="lg:col-span-2 rounded-xl border border-slate-800 bg-[#111827] p-6">
          <div className="flex items-center justify-between mb-5">
            <div>
              <h2 className="text-base font-semibold text-white">Severity Distribution</h2>
              <p className="text-xs text-slate-400">Anomaly score tiers across parsed events</p>
            </div>
            <Activity className="h-4 w-4 text-cyan-400" />
          </div>

          <div className="space-y-4">
            {severity_distribution.map((item) => {
              const cfg = SEVERITY_COLORS[item.severity] || SEVERITY_COLORS.LOW;
              const pct = Math.round((item.count / maxSeverityCount) * 100);
              return (
                <div key={item.severity}>
                  <div className="flex items-center justify-between text-xs mb-1.5">
                    <span className={`rounded border px-2 py-0.5 font-mono font-medium ${cfg.badge}`}>
                      {item.severity}
                    </span>
                    <span className="font-mono text-slate-300">{item.count} event(s)</span>
                  </div>
                  <div className="h-2.5 w-full rounded-full bg-slate-800/90 overflow-hidden">
                    <div
                      className={`h-full rounded-full transition-all duration-500 ${cfg.bar}`}
                      style={{ width: `${Math.max(pct, item.count > 0 ? 8 : 0)}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>

          <div className="mt-6 pt-4 border-t border-slate-800 flex items-center gap-2 text-xs text-slate-400">
            <ShieldCheck className="h-4 w-4 text-emerald-400 shrink-0" />
            <span>Isolation Forest threshold: ≥ 0.65 | Rule: 5+ FAILED logins → SUCCESS</span>
          </div>
        </div>

        <div className="lg:col-span-3 rounded-xl border border-slate-800 bg-[#111827] p-6">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="text-base font-semibold text-white">Recent Flagged Alerts</h2>
              <p className="text-xs text-slate-400">Latest anomalous events correlated by CyberGuard AI</p>
            </div>
            {canAccess("threats") && (
              <Link to="/threats" className="text-xs font-mono text-cyan-400 hover:text-cyan-300">
                Inspect Timeline →
              </Link>
            )}
          </div>

          <div className="space-y-2.5 max-h-80 overflow-y-auto pr-1">
            {recent_alerts.map((alert) => (
              <div
                key={alert.id}
                className="rounded-lg border border-slate-800 bg-[#0B1120]/80 p-3.5 hover:border-slate-700 transition"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="font-mono text-xs text-cyan-400">EVT-{String(alert.id).padStart(4, "0")}</span>
                    <span className="text-xs font-semibold text-white">{alert.event_type}</span>
                    <span
                      className={`rounded px-1.5 py-0.5 text-[10px] font-mono ${
                        alert.status === "FAILED"
                          ? "bg-rose-500/15 text-rose-300"
                          : "bg-amber-500/15 text-amber-300"
                      }`}
                    >
                      {alert.status}
                    </span>
                  </div>
                  <span className="font-mono text-xs text-rose-300">
                    Score: {alert.anomaly_score.toFixed(2)}
                  </span>
                </div>
                <div className="mt-1.5 text-xs text-slate-400 font-mono">
                  {alert.timestamp} · {alert.username} · {alert.source_ip} → {alert.destination_ip}
                </div>
                <p className="mt-1 text-xs text-slate-300">{alert.detection_reason}</p>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
