import React, { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Bot, FileDown, FileText, Send, Sparkles } from "lucide-react";
import { apiFetch, getStoredToken } from "../api/client";
import { useToast } from "../components/Toast";

const SUGGESTED_PROMPTS = [
  "Summarize the brute-force attack timeline with log IDs",
  "List all SHA-256 evidence hashes and integrity statuses",
  "What remediation recommendations apply to this incident?",
];

export default function InvestigationsPage() {
  const { addToast } = useToast();
  const [searchParams] = useSearchParams();
  const activeFocus = searchParams.get("tab") || "ai";

  const [investigations, setInvestigations] = useState([]);
  const [selectedId, setSelectedId] = useState(null);
  const [reportData, setReportData] = useState(null);

  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([
    {
      role: "assistant",
      text:
        "CyberGuard AI Forensic Assistant online (Mock Gemini RAG). Select a case or ask about correlated log IDs, SHA-256 evidence hashes, or mitigation recommendations.",
      citations: [],
    },
  ]);
  const [asking, setAsking] = useState(false);

  useEffect(() => {
    apiFetch("/api/investigations")
      .then((list) => {
        setInvestigations(list);
        if (list.length > 0) setSelectedId(list[0].id);
      })
      .catch((err) => addToast(err.message, "error"));
  }, []);

  useEffect(() => {
    if (!selectedId) return;
    apiFetch(`/api/investigations/${selectedId}/report-data`)
      .then(setReportData)
      .catch((err) => addToast(err.message, "error"));
  }, [selectedId]);

  async function askAssistant(promptText) {
    const q = (promptText ?? question).trim();
    if (!q) return;

    setMessages((prev) => [...prev, { role: "user", text: q, citations: [] }]);
    if (!promptText) setQuestion("");
    setAsking(true);

    try {
      const res = await apiFetch("/api/ai/chat", {
        method: "POST",
        body: JSON.stringify({ question: q, investigation_id: selectedId }),
      });
      setMessages((prev) => [
        ...prev,
        {
          role: "assistant",
          text: res.answer,
          citations: res.citations || [],
          modelMode: res.model_mode,
        },
      ]);
    } catch (err) {
      addToast(err.message, "error");
    } finally {
      setAsking(false);
    }
  }

  async function handleExportPdf() {
    if (!selectedId) return;
    try {
      const token = getStoredToken();
      const res = await fetch(`/api/investigations/${selectedId}/export-pdf`, {
        headers: { Authorization: `Bearer ${token}` },
      });
      if (!res.ok) throw new Error("Failed to export PDF report.");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `CyberGuard_Case_${selectedId}_Report.pdf`;
      a.click();
      URL.revokeObjectURL(url);
      addToast(`Exported CyberGuard_Case_${selectedId}_Report.pdf`, "success");
    } catch (err) {
      addToast(err.message, "error");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">
            AI Investigation Assistant &amp; Report Export
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            FR-07 / FR-08 / UC-04 · Evidence-grounded forensic Q&amp;A, NFR-02 evaluation metrics,
            and downloadable PDF report preview.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <select
            value={selectedId || ""}
            onChange={(e) => setSelectedId(Number(e.target.value))}
            className="rounded-lg border border-slate-700 bg-[#111827] px-3 py-2 text-xs text-slate-200 max-w-xs"
          >
            {investigations.map((inv) => (
              <option key={inv.id} value={inv.id}>
                Case #{inv.id} [{inv.severity}] — {inv.title}
              </option>
            ))}
          </select>

          <button
            onClick={handleExportPdf}
            className="inline-flex items-center gap-2 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold px-4 py-2 text-xs transition"
          >
            <FileDown className="h-4 w-4" />
            Export Investigation Report (PDF)
          </button>
        </div>
      </div>

      {/* Split-Pane Layout */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        {/* Left: AI Investigation Assistant */}
        <div
          className={`rounded-xl border bg-[#111827] flex flex-col h-[640px] ${
            activeFocus === "ai" ? "border-cyan-500/50" : "border-slate-800"
          }`}
        >
          <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <Bot className="h-5 w-5 text-cyan-400" />
              <div>
                <h2 className="text-sm font-semibold text-white">AI Investigation Assistant</h2>
                <p className="text-[11px] font-mono text-emerald-400">
                  Mock Gemini RAG · Cites Stored Log IDs &amp; SHA-256 Hashes
                </p>
              </div>
            </div>
            <Sparkles className="h-4 w-4 text-cyan-400" />
          </div>

          <div className="px-5 py-3 border-b border-slate-800/80 bg-[#0F172A]/60 flex flex-wrap gap-2">
            {SUGGESTED_PROMPTS.map((p) => (
              <button
                key={p}
                onClick={() => askAssistant(p)}
                className="rounded-full border border-slate-700 bg-[#0B1120] px-3 py-1 text-[11px] text-slate-300 hover:border-cyan-500/50 hover:text-cyan-300 transition"
              >
                {p}
              </button>
            ))}
          </div>

          <div className="flex-1 overflow-y-auto p-5 space-y-4">
            {messages.map((msg, idx) => (
              <div
                key={idx}
                className={`rounded-xl border p-4 text-xs leading-relaxed ${
                  msg.role === "user"
                    ? "ml-10 border-cyan-500/30 bg-cyan-500/10 text-cyan-100"
                    : "mr-4 border-slate-800 bg-[#0B1120] text-slate-200"
                }`}
              >
                <div className="font-mono text-[10px] uppercase tracking-wider text-slate-400 mb-1.5">
                  {msg.role === "user" ? "Investigator Query" : msg.modelMode || "CyberGuard RAG"}
                </div>
                <pre className="whitespace-pre-wrap font-sans text-xs leading-relaxed">
                  {msg.text}
                </pre>

                {msg.citations && msg.citations.length > 0 && (
                  <div className="mt-3 pt-3 border-t border-slate-800 space-y-1">
                    <div className="text-[10px] font-mono uppercase text-emerald-400">
                      Grounded Evidence Citations:
                    </div>
                    {msg.citations.map((c, cIdx) => (
                      <div key={cIdx} className="font-mono text-[11px] text-slate-400 truncate">
                        <span className="text-cyan-300">[{c.ref}]</span> {c.detail}
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>

          <form
            onSubmit={(e) => {
              e.preventDefault();
              askAssistant();
            }}
            className="p-4 border-t border-slate-800 flex gap-2"
          >
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              placeholder="Ask about attack timeline, SHA-256 hashes, or mitigation..."
              className="flex-1 rounded-lg border border-slate-700 bg-[#0B1120] px-3.5 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={asking}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 disabled:opacity-50 px-4 py-2 text-xs font-semibold text-slate-950 transition"
            >
              <Send className="h-3.5 w-3.5" />
              {asking ? "Thinking..." : "Ask"}
            </button>
          </form>
        </div>

        {/* Right: Investigation Report Preview */}
        <div
          className={`rounded-xl border bg-[#111827] flex flex-col h-[640px] ${
            activeFocus === "report" ? "border-cyan-500/50" : "border-slate-800"
          }`}
        >
          <div className="px-5 py-4 border-b border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <FileText className="h-5 w-5 text-emerald-400" />
              <div>
                <h2 className="text-sm font-semibold text-white">Investigation Report Preview</h2>
                <p className="text-[11px] font-mono text-slate-400">
                  Compiled Summary, Timeline, Metrics (NFR-02) &amp; Recommendations
                </p>
              </div>
            </div>
            {reportData && (
              <span className="rounded-full border border-rose-500/40 bg-rose-500/15 px-2.5 py-0.5 text-[11px] font-mono text-rose-300">
                {reportData.investigation.severity} · {reportData.investigation.status}
              </span>
            )}
          </div>

          {!reportData ? (
            <div className="p-6 text-xs font-mono text-slate-400">Loading report preview...</div>
          ) : (
            <div className="flex-1 overflow-y-auto p-5 space-y-5 text-xs">
              <div>
                <h3 className="text-sm font-bold text-white">{reportData.investigation.title}</h3>
                <p className="mt-2 text-slate-300 leading-relaxed">
                  {reportData.investigation.summary}
                </p>
              </div>

              {/* NFR-02 Evaluation Metrics Placeholder */}
              <div className="rounded-lg border border-slate-800 bg-[#0B1120] p-4">
                <div className="flex items-center justify-between mb-3">
                  <span className="font-mono text-[11px] uppercase tracking-wider text-cyan-400">
                    Evaluation Metrics (NFR-02 Benchmark Placeholder)
                  </span>
                </div>
                <div className="grid grid-cols-5 gap-2 text-center">
                  {[
                    ["Accuracy", `${reportData.evaluation_metrics.accuracy}%`],
                    ["Precision", `${reportData.evaluation_metrics.precision}%`],
                    ["Recall", `${reportData.evaluation_metrics.recall}%`],
                    ["F1-Score", `${reportData.evaluation_metrics.f1_score}%`],
                    ["FPR", `${reportData.evaluation_metrics.false_positive_rate}%`],
                  ].map(([k, v]) => (
                    <div key={k} className="rounded border border-slate-800 bg-[#111827] p-2">
                      <div className="text-[10px] text-slate-400">{k}</div>
                      <div className="font-mono text-sm font-bold text-emerald-300 mt-0.5">{v}</div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Flagged Events */}
              <div>
                <div className="font-mono text-[11px] uppercase tracking-wider text-slate-400 mb-2">
                  Flagged Events &amp; Timeline ({reportData.flagged_events.length})
                </div>
                <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
                  {reportData.flagged_events.slice(0, 8).map((ev) => (
                    <div
                      key={ev.id}
                      className="rounded border border-slate-800 bg-[#0B1120] px-3 py-2 font-mono text-[11px] text-slate-300"
                    >
                      <span className="text-cyan-400">EVT-{String(ev.id).padStart(4, "0")}</span>{" "}
                      [{ev.timestamp}] {ev.username} ({ev.source_ip}) → {ev.event_type} ({ev.status},
                      score {ev.anomaly_score.toFixed(2)})
                    </div>
                  ))}
                </div>
              </div>

              {/* Preserved Evidence */}
              <div>
                <div className="font-mono text-[11px] uppercase tracking-wider text-slate-400 mb-2">
                  Preserved Evidence SHA-256 Chain
                </div>
                <div className="space-y-1.5">
                  {reportData.evidence_items.map((item) => (
                    <div
                      key={item.id}
                      className="rounded border border-slate-800 bg-[#0B1120] px-3 py-2 font-mono text-[11px]"
                    >
                      <div className="flex justify-between text-slate-200">
                        <span>
                          {item.evidence_code} · {item.filename}
                        </span>
                        <span
                          className={
                            item.integrity_status === "VERIFIED"
                              ? "text-emerald-400"
                              : "text-rose-400"
                          }
                        >
                          {item.integrity_status}
                        </span>
                      </div>
                      <div className="text-slate-400 truncate mt-0.5">{item.sha256_hash}</div>
                    </div>
                  ))}
                </div>
              </div>

              {/* Recommendations */}
              <div className="rounded-lg border border-emerald-500/30 bg-emerald-950/15 p-4">
                <div className="font-mono text-[11px] uppercase tracking-wider text-emerald-300 mb-1.5">
                  Actionable Recommendations
                </div>
                <pre className="whitespace-pre-wrap font-sans text-slate-200 leading-relaxed">
                  {reportData.investigation.recommendations}
                </pre>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
