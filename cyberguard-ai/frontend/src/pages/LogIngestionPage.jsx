import React, { useEffect, useRef, useState } from "react";
import { Download, FileSpreadsheet, ShieldAlert, UploadCloud } from "lucide-react";
import { apiFetch, getStoredToken } from "../api/client";
import { useToast } from "../components/Toast";

export default function LogIngestionPage() {
  const { addToast } = useToast();
  const fileInputRef = useRef(null);
  const [sourceType, setSourceType] = useState("User");
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [errorMsg, setErrorMsg] = useState("");
  const [logFiles, setLogFiles] = useState([]);

  async function loadFiles() {
    try {
      const files = await apiFetch("/api/logs/files");
      setLogFiles(files);
    } catch (err) {
      addToast(err.message, "error");
    }
  }

  useEffect(() => {
    loadFiles();
  }, []);

  async function handleFileUpload(file) {
    if (!file) return;
    setErrorMsg("");
    setUploading(true);

    try {
      const formData = new FormData();
      formData.append("file", file);
      formData.append("source_type", sourceType);

      const res = await apiFetch("/api/logs/upload", {
        method: "POST",
        body: formData,
      });

      addToast(
        `${res.records_stored} log records stored from "${res.log_file.filename}". ` +
          `Detected ${res.anomalies_detected} anomalies (${res.brute_force_sequences} brute-force sequence).`,
        "success"
      );
      await loadFiles();
    } catch (err) {
      setErrorMsg(err.message);
      addToast(err.message, "error");
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = "";
    }
  }

  async function handleDownloadSample() {
    try {
      const token = getStoredToken();
      const res = await fetch("/api/logs/sample-csv", {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error("Failed to download sample CSV.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "sample_security_logs.csv";
      a.click();
      URL.revokeObjectURL(url);
      addToast("Downloaded sample_security_logs.csv (contains 6 failed logins -> success).", "info");
    } catch (err) {
      addToast(err.message, "error");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Log Ingestion Module</h1>
          <p className="text-sm text-slate-400 mt-1">
            FR-02 / UC-01 · Upload and validate security logs (`timestamp`, `source_ip`, `username`,
            `event_type`, `status`).
          </p>
        </div>
        <button
          onClick={handleDownloadSample}
          className="inline-flex items-center gap-2 rounded-lg border border-cyan-500/40 bg-cyan-500/15 px-4 py-2 text-xs font-semibold text-cyan-300 hover:bg-cyan-500/25 transition"
        >
          <Download className="h-4 w-4" />
          Download Sample Security Log CSV
        </button>
      </div>

      {/* Upload Dropzone */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <label className="text-xs font-mono uppercase tracking-wider text-slate-400">
              Log Source Type:
            </label>
            <div className="inline-flex rounded-lg border border-slate-700 bg-[#0B1120] p-1">
              {["System", "Network", "User"].map((type) => (
                <button
                  key={type}
                  type="button"
                  onClick={() => setSourceType(type)}
                  className={`px-3 py-1 rounded-md text-xs font-medium transition ${
                    sourceType === type
                      ? "bg-cyan-500 text-slate-950 font-semibold"
                      : "text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {type}
                </button>
              ))}
            </div>
          </div>

          <span className="text-xs font-mono text-slate-400">
            Required CSV Columns: timestamp, source_ip, username, event_type, status
          </span>
        </div>

        <div
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            const dropped = e.dataTransfer.files?.[0];
            if (dropped) handleFileUpload(dropped);
          }}
          onClick={() => fileInputRef.current?.click()}
          className={`cursor-pointer rounded-xl border-2 border-dashed p-10 text-center transition ${
            dragging
              ? "border-cyan-400 bg-cyan-500/10"
              : "border-slate-700 bg-[#0B1120]/70 hover:border-cyan-500/60"
          }`}
        >
          <input
            ref={fileInputRef}
            type="file"
            accept=".csv,.log,.txt"
            className="hidden"
            onChange={(e) => handleFileUpload(e.target.files?.[0])}
          />
          <UploadCloud className="h-10 w-10 text-cyan-400 mx-auto mb-3" />
          <p className="text-sm font-semibold text-slate-200">
            {uploading
              ? "Validating columns, running rule checks & storing in SQLite..."
              : "Drag & drop your CSV / Log file here, or click to browse"}
          </p>
          <p className="text-xs text-slate-400 mt-1.5">
            Automatically detects 5+ consecutive FAILED logins followed by SUCCESS and applies mock
            Isolation Forest scoring.
          </p>
        </div>

        {errorMsg && (
          <div className="flex items-start gap-2.5 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-200">
            <ShieldAlert className="h-5 w-5 text-rose-400 shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold">Validation Rejected: </span>
              {errorMsg}
            </div>
          </div>
        )}
      </div>

      {/* Stored Log Files Table */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FileSpreadsheet className="h-4 w-4 text-cyan-400" />
            <h2 className="text-base font-semibold text-white">Ingested Log Files (`log_files`)</h2>
          </div>
          <span className="text-xs font-mono text-slate-400">{logFiles.length} file(s) stored</span>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-[#0F172A] text-xs font-mono uppercase text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-5 py-3">ID</th>
                <th className="px-5 py-3">Filename</th>
                <th className="px-5 py-3">Source Type</th>
                <th className="px-5 py-3">Uploaded By</th>
                <th className="px-5 py-3">Records</th>
                <th className="px-5 py-3">Uploaded At</th>
                <th className="px-5 py-3">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {logFiles.map((lf) => (
                <tr key={lf.id} className="hover:bg-slate-800/40">
                  <td className="px-5 py-3 font-mono text-cyan-400">#{lf.id}</td>
                  <td className="px-5 py-3 font-mono text-slate-200">{lf.filename}</td>
                  <td className="px-5 py-3">
                    <span className="rounded border border-slate-700 bg-slate-800 px-2 py-0.5 text-xs text-slate-300">
                      {lf.source_type}
                    </span>
                  </td>
                  <td className="px-5 py-3 text-slate-300">{lf.uploader_username || `User #${lf.uploaded_by}`}</td>
                  <td className="px-5 py-3 font-mono text-white">{lf.record_count}</td>
                  <td className="px-5 py-3 font-mono text-xs text-slate-400">
                    {new Date(lf.uploaded_at).toLocaleString()}
                  </td>
                  <td className="px-5 py-3">
                    <span className="rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-0.5 text-xs font-mono text-emerald-300">
                      {lf.status}
                    </span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
