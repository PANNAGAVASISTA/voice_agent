import React, { useEffect, useState } from "react";
import { ArrowRight, Cpu, Database, Server, Shield } from "lucide-react";
import { apiFetch } from "../api/client";

export default function SystemBlueprintPage() {
  const [bp, setBp] = useState(null);

  useEffect(() => {
    apiFetch("/api/blueprint").then(setBp).catch(() => {});
  }, []);

  if (!bp) {
    return <div className="text-sm font-mono text-slate-400">Loading System Blueprint...</div>;
  }

  return (
    <div className="space-y-6">
      <div className="rounded-xl border border-cyan-500/30 bg-gradient-to-r from-[#0F172A] to-[#111827] p-6">
        <div className="text-xs font-mono uppercase tracking-widest text-cyan-400">
          Faculty Review Blueprint · {bp.project.course}
        </div>
        <h1 className="text-2xl font-bold text-white mt-1">{bp.project.name}</h1>
        <p className="text-sm text-slate-300 mt-1">{bp.project.subtitle}</p>
        <div className="mt-3 inline-flex rounded-full border border-emerald-500/40 bg-emerald-500/10 px-3 py-1 text-xs font-mono text-emerald-300">
          {bp.project.phase}
        </div>
      </div>

      {/* System Architecture Pipeline Flow */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-6">
        <div className="flex items-center gap-2 mb-4">
          <Cpu className="h-5 w-5 text-cyan-400" />
          <h2 className="text-base font-semibold text-white">System Architecture Flow (Slide 5)</h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-5 gap-3">
          {bp.architecture_layers.map((layer, idx) => (
            <div key={layer.layer} className="relative flex flex-col">
              <div className="flex-1 rounded-xl border border-slate-800 bg-[#0B1120] p-4">
                <div className="text-[11px] font-mono text-cyan-400">{layer.layer}</div>
                <div className="text-sm font-semibold text-white mt-1">{layer.component}</div>
                <p className="text-xs text-slate-400 mt-2 leading-relaxed">{layer.details}</p>
              </div>
              {idx < bp.architecture_layers.length - 1 && (
                <ArrowRight className="hidden md:block h-4 w-4 text-cyan-500 absolute -right-3.5 top-1/2 -translate-y-1/2 z-10" />
              )}
            </div>
          ))}
        </div>
      </div>

      {/* SQLite ER Schema */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-6">
        <div className="flex items-center gap-2 mb-4">
          <Database className="h-5 w-5 text-emerald-400" />
          <h2 className="text-base font-semibold text-white">SQLite ER Schema (SQLAlchemy ORM)</h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {bp.schema_tables.map((tbl) => (
            <div key={tbl.name} className="rounded-xl border border-slate-800 bg-[#0B1120] p-4">
              <div className="flex items-center justify-between border-b border-slate-800 pb-2 mb-2.5">
                <span className="font-mono text-sm font-bold text-cyan-300">{tbl.name}</span>
                <span className="text-[10px] font-mono text-slate-500">SQLite Table</span>
              </div>
              <ul className="space-y-1 font-mono text-xs text-slate-300">
                {tbl.columns.map((col) => (
                  <li key={col} className="flex items-center gap-1.5">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-400 shrink-0" />
                    <span>{col}</span>
                  </li>
                ))}
              </ul>
              <div className="mt-3 pt-2 border-t border-slate-800 text-[11px] font-mono text-amber-300/90">
                {tbl.relations}
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* REST API Endpoints Table */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Server className="h-5 w-5 text-violet-400" />
            <h2 className="text-base font-semibold text-white">FastAPI REST API Endpoints</h2>
          </div>
          <span className="text-xs font-mono text-slate-400">{bp.endpoints.length} endpoints</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="bg-[#0F172A] font-mono uppercase text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-5 py-3">Method</th>
                <th className="px-5 py-3">Endpoint Path</th>
                <th className="px-5 py-3">Allowed Roles</th>
                <th className="px-5 py-3">Purpose / Requirement</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {bp.endpoints.map((ep, idx) => (
                <tr key={idx} className="hover:bg-slate-800/30">
                  <td className="px-5 py-2.5 font-mono">
                    <span
                      className={`rounded px-2 py-0.5 text-[11px] font-bold ${
                        ep.method === "GET"
                          ? "bg-cyan-500/15 text-cyan-300"
                          : ep.method === "POST"
                          ? "bg-emerald-500/15 text-emerald-300"
                          : "bg-amber-500/15 text-amber-300"
                      }`}
                    >
                      {ep.method}
                    </span>
                  </td>
                  <td className="px-5 py-2.5 font-mono text-slate-200">{ep.path}</td>
                  <td className="px-5 py-2.5 font-mono text-cyan-300">{ep.roles}</td>
                  <td className="px-5 py-2.5 text-slate-300">{ep.purpose}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* RBAC Matrix Summary */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-6">
        <div className="flex items-center gap-2 mb-3">
          <Shield className="h-5 w-5 text-cyan-400" />
          <h2 className="text-base font-semibold text-white">RBAC Role Matrix (FR-01, NFR-03)</h2>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
          {[
            ["Admin", "Full access to all modules + User & Role Management"],
            ["Security Analyst", "Dashboard, Log Ingestion, Threat Detection & Timeline"],
            ["Forensics Investigator", "Dashboard, SHA-256 Evidence Vault, Incident Timeline"],
            ["IT Manager", "Dashboard, Investigation Reports (PDF), AI Assistant"],
          ].map(([role, scope]) => (
            <div key={role} className="rounded-lg border border-slate-800 bg-[#0B1120] p-3.5">
              <div className="font-semibold text-cyan-300">{role}</div>
              <p className="text-slate-400 mt-1">{scope}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
