import React, { useEffect, useRef, useState } from "react";
import {
  AlertOctagon,
  CheckCircle2,
  Fingerprint,
  RotateCcw,
  ShieldCheck,
  Upload,
  Zap,
} from "lucide-react";
import { apiFetch } from "../api/client";
import { useToast } from "../components/Toast";

export default function EvidenceVaultPage() {
  const { addToast } = useToast();
  const uploadRef = useRef(null);
  const [items, setItems] = useState([]);
  const [lastCheck, setLastCheck] = useState(null);
  const [busyId, setBusyId] = useState(null);

  async function loadEvidence() {
    try {
      const data = await apiFetch("/api/evidence");
      setItems(data);
    } catch (err) {
      addToast(err.message, "error");
    }
  }

  useEffect(() => {
    loadEvidence();
  }, []);

  async function runAction(id, action) {
    setBusyId(id);
    try {
      const res = await apiFetch(`/api/evidence/${id}/${action}`, { method: "POST" });
      setLastCheck(res);
      addToast(`${res.evidence.evidence_code}: ${res.verdict}`, res.matched ? "success" : "error");
      await loadEvidence();
    } catch (err) {
      addToast(err.message, "error");
    } finally {
      setBusyId(null);
    }
  }

  async function handleUploadEvidence(file) {
    if (!file) return;
    const formData = new FormData();
    formData.append("file", file);
    try {
      const created = await apiFetch("/api/evidence/upload", {
        method: "POST",
        body: formData,
      });
      addToast(`Preserved ${created.evidence_code} (${created.filename}) with SHA-256.`, "success");
      await loadEvidence();
    } catch (err) {
      addToast(err.message, "error");
    } finally {
      if (uploadRef.current) uploadRef.current.value = "";
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Digital Evidence Vault</h1>
          <p className="text-sm text-slate-400 mt-1">
            FR-05 / FR-06 / UC-03 · Cryptographic SHA-256 preservation and live byte-level
            integrity verification via FastAPI <code className="text-cyan-300">hashlib.sha256</code>.
          </p>
        </div>

        <div>
          <input
            ref={uploadRef}
            type="file"
            className="hidden"
            onChange={(e) => handleUploadEvidence(e.target.files?.[0])}
          />
          <button
            onClick={() => uploadRef.current?.click()}
            className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-4 py-2 text-xs font-semibold text-cyan-300 hover:bg-cyan-500/25 transition"
          >
            <Upload className="h-4 w-4" />
            Preserve New Evidence File
          </button>
        </div>
      </div>

      {/* Live Hash Verification Result Banner */}
      {lastCheck && (
        <div
          className={`rounded-xl border p-5 ${
            lastCheck.matched
              ? "border-emerald-500/40 bg-emerald-950/20"
              : "border-rose-500/50 bg-rose-950/25"
          }`}
        >
          <div className="flex items-start gap-3">
            {lastCheck.matched ? (
              <CheckCircle2 className="h-6 w-6 text-emerald-400 shrink-0 mt-0.5" />
            ) : (
              <AlertOctagon className="h-6 w-6 text-rose-400 shrink-0 mt-0.5" />
            )}
            <div className="flex-1 min-w-0">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h3
                  className={`text-sm font-bold ${
                    lastCheck.matched ? "text-emerald-300" : "text-rose-300"
                  }`}
                >
                  {lastCheck.verdict} — {lastCheck.evidence.evidence_code} ({lastCheck.evidence.filename})
                </h3>
                <span className="text-xs font-mono text-slate-400">
                  Verified: {new Date(lastCheck.evidence.last_verified_at).toLocaleString()}
                </span>
              </div>
              <div className="mt-3 grid grid-cols-1 gap-1.5 font-mono text-xs">
                <div className="truncate">
                  <span className="text-slate-400">Stored SHA-256:   </span>
                  <span className="text-cyan-300">{lastCheck.expected_hash}</span>
                </div>
                <div className="truncate">
                  <span className="text-slate-400">Computed SHA-256: </span>
                  <span className={lastCheck.matched ? "text-emerald-300" : "text-rose-300"}>
                    {lastCheck.computed_hash}
                  </span>
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Evidence Table */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Fingerprint className="h-4 w-4 text-cyan-400" />
            <h2 className="text-base font-semibold text-white">Preserved Evidence Items (`evidence_vault`)</h2>
          </div>
          <span className="text-xs font-mono text-slate-400">
            Demo Tip: Click &quot;Simulate Tamper&quot; then &quot;Verify Integrity&quot;
          </span>
        </div>

        <div className="divide-y divide-slate-800">
          {items.map((item) => {
            const isTampered = item.integrity_status === "TAMPERED";
            return (
              <div key={item.id} className="p-5 hover:bg-slate-800/25 transition">
                <div className="flex flex-wrap items-start justify-between gap-4">
                  <div className="space-y-1.5 min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <span className="font-mono text-xs font-bold text-cyan-400">
                        {item.evidence_code}
                      </span>
                      <span className="font-mono text-sm font-semibold text-white">
                        {item.filename}
                      </span>
                      <span
                        className={`rounded-full border px-2.5 py-0.5 text-[11px] font-mono font-semibold ${
                          isTampered
                            ? "border-rose-500/50 bg-rose-500/15 text-rose-300"
                            : "border-emerald-500/40 bg-emerald-500/15 text-emerald-300"
                        }`}
                      >
                        {item.integrity_status}
                      </span>
                      <span className="text-xs font-mono text-slate-400">
                        {item.file_size} bytes
                      </span>
                    </div>

                    <div className="font-mono text-xs bg-[#0B1120] border border-slate-800 rounded-lg px-3 py-2 text-slate-300 break-all">
                      <span className="text-slate-500 select-none">SHA-256: </span>
                      {item.sha256_hash}
                    </div>

                    <div className="flex flex-wrap gap-4 text-xs text-slate-400 font-mono">
                      <span>Collected by: {item.collector_username || `User #${item.collected_by}`}</span>
                      <span>Collected: {new Date(item.collected_at).toLocaleString()}</span>
                      <span>Last Verified: {new Date(item.last_verified_at).toLocaleString()}</span>
                    </div>
                  </div>

                  <div className="flex flex-wrap items-center gap-2 shrink-0">
                    <button
                      disabled={busyId === item.id}
                      onClick={() => runAction(item.id, "verify")}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-2 text-xs font-semibold text-emerald-300 hover:bg-emerald-500/25 disabled:opacity-50 transition"
                    >
                      <ShieldCheck className="h-3.5 w-3.5" />
                      Verify Integrity
                    </button>

                    {!isTampered ? (
                      <button
                        disabled={busyId === item.id}
                        onClick={() => runAction(item.id, "tamper")}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3 py-2 text-xs font-semibold text-rose-300 hover:bg-rose-500/25 disabled:opacity-50 transition"
                      >
                        <Zap className="h-3.5 w-3.5" />
                        Simulate Tamper
                      </button>
                    ) : (
                      <button
                        disabled={busyId === item.id}
                        onClick={() => runAction(item.id, "restore")}
                        className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-2 text-xs font-semibold text-amber-300 hover:bg-amber-500/25 disabled:opacity-50 transition"
                      >
                        <RotateCcw className="h-3.5 w-3.5" />
                        Restore Original
                      </button>
                    )}
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
