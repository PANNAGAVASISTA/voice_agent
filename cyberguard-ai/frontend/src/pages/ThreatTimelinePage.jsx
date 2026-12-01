import React, { useEffect, useState } from "react";
import { Activity, AlertTriangle, Clock, Filter, Network, Play, Search } from "lucide-react";
import { apiFetch } from "../api/client";
import { useAuth } from "../context/AuthContext";
import { useToast } from "../components/Toast";

export default function ThreatTimelinePage() {
  const { user } = useAuth();
  const { addToast } = useToast();
  const [activeTab, setActiveTab] = useState(user?.role === "investigator" ? "timeline" : "events");

  // Events table state
  const [events, setEvents] = useState([]);
  const [filtersMeta, setFiltersMeta] = useState({ users: [], source_ips: [], log_files: [] });
  const [anomalousOnly, setAnomalousOnly] = useState(false);
  const [statusFilter, setStatusFilter] = useState("");
  const [selectedLogFileId, setSelectedLogFileId] = useState("");
  const [search, setSearch] = useState("");

  // Timeline state
  const [entityType, setEntityType] = useState("user");
  const [entityValue, setEntityValue] = useState("fin_admin");
  const [timelineData, setTimelineData] = useState({
    timeline: [],
    correlations: [],
    available_users: [],
    available_ips: [],
  });

  async function fetchEvents() {
    const params = new URLSearchParams();
    if (anomalousOnly) params.set("anomalous_only", "true");
    if (statusFilter) params.set("status_filter", statusFilter);
    if (selectedLogFileId) params.set("log_file_id", selectedLogFileId);
    if (search.trim()) params.set("search", search.trim());

    try {
      const res = await apiFetch(`/api/threats/events?${params.toString()}`);
      setEvents(res.events);
      setFiltersMeta(res.filters);
    } catch (err) {
      addToast(err.message, "error");
    }
  }

  async function fetchTimeline(type = entityType, val = entityValue) {
    const params = new URLSearchParams({ entity_type: type });
    if (type !== "all" && val) params.set("entity_value", val);
    try {
      const res = await apiFetch(`/api/threats/timeline?${params.toString()}`);
      setTimelineData(res);
    } catch (err) {
      addToast(err.message, "error");
    }
  }

  useEffect(() => {
    fetchEvents();
  }, [anomalousOnly, statusFilter, selectedLogFileId]);

  useEffect(() => {
    fetchTimeline(entityType, entityValue);
  }, [entityType, entityValue]);

  async function handleRunAnalysis() {
    if (!selectedLogFileId) {
      addToast("Select a log file in the filter dropdown to re-run analysis.", "info");
      return;
    }
    try {
      const res = await apiFetch(`/api/threats/analyze/${selectedLogFileId}`, { method: "POST" });
      addToast(res.message, res.anomalies_detected > 0 ? "success" : "info");
      fetchEvents();
      fetchTimeline();
    } catch (err) {
      addToast(err.message, "error");
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white">Threat Detection &amp; Incident Timeline</h1>
          <p className="text-sm text-slate-400 mt-1">
            FR-03 / FR-04 · Rule-based brute-force detection, mock Isolation Forest anomaly scores,
            and correlated attack timeline.
          </p>
        </div>

        <div className="inline-flex rounded-lg border border-slate-700 bg-[#0F172A] p-1">
          <button
            onClick={() => setActiveTab("events")}
            className={`px-3.5 py-1.5 rounded-md text-xs font-semibold transition ${
              activeTab === "events" ? "bg-cyan-500 text-slate-950" : "text-slate-300 hover:text-white"
            }`}
          >
            Security Events ({events.length})
          </button>
          <button
            onClick={() => setActiveTab("timeline")}
            className={`px-3.5 py-1.5 rounded-md text-xs font-semibold transition ${
              activeTab === "timeline" ? "bg-cyan-500 text-slate-950" : "text-slate-300 hover:text-white"
            }`}
          >
            Chronological Timeline
          </button>
        </div>
      </div>

      {activeTab === "events" ? (
        <div className="space-y-4">
          {/* Filters Bar */}
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-4 flex flex-wrap items-center gap-3">
            <div className="relative flex-1 min-w-[200px]">
              <Search className="h-4 w-4 text-slate-500 absolute left-3 top-2.5" />
              <input
                type="text"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                onKeyDown={(e) => e.key === "Enter" && fetchEvents()}
                placeholder="Search IP, user, event type, reason..."
                className="w-full rounded-lg border border-slate-700 bg-[#0B1120] pl-9 pr-3 py-2 text-xs text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <select
              value={selectedLogFileId}
              onChange={(e) => setSelectedLogFileId(e.target.value)}
              className="rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
            >
              <option value="">All Log Files</option>
              {filtersMeta.log_files.map((lf) => (
                <option key={lf.id} value={lf.id}>
                  #{lf.id} {lf.filename} ({lf.source_type})
                </option>
              ))}
            </select>

            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
              className="rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
            >
              <option value="">All Statuses</option>
              <option value="FAILED">FAILED Only</option>
              <option value="SUCCESS">SUCCESS Only</option>
            </select>

            <label className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-200 cursor-pointer">
              <input
                type="checkbox"
                checked={anomalousOnly}
                onChange={(e) => setAnomalousOnly(e.target.checked)}
                className="accent-rose-500"
              />
              Anomalies Only
            </label>

            <button
              onClick={fetchEvents}
              className="inline-flex items-center gap-1.5 rounded-lg bg-slate-800 border border-slate-700 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700"
            >
              <Filter className="h-3.5 w-3.5" /> Apply
            </button>

            {user?.role !== "investigator" && (
              <button
                onClick={handleRunAnalysis}
                className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500/15 border border-emerald-500/40 px-3 py-2 text-xs font-semibold text-emerald-300 hover:bg-emerald-500/25"
              >
                <Play className="h-3.5 w-3.5" /> Run Analysis
              </button>
            )}
          </div>

          {/* Events Table */}
          <div className="rounded-xl border border-slate-800 bg-[#111827] overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="bg-[#0F172A] font-mono uppercase text-slate-400 border-b border-slate-800">
                  <tr>
                    <th className="px-4 py-3">Event ID</th>
                    <th className="px-4 py-3">Timestamp</th>
                    <th className="px-4 py-3">User</th>
                    <th className="px-4 py-3">Source → Dest IP</th>
                    <th className="px-4 py-3">Event Type</th>
                    <th className="px-4 py-3">Status</th>
                    <th className="px-4 py-3">Anomaly Score</th>
                    <th className="px-4 py-3">Detection Reason</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/80">
                  {events.map((ev) => (
                    <tr
                      key={ev.id}
                      className={
                        ev.is_anomalous ? "bg-rose-950/15 hover:bg-rose-950/25" : "hover:bg-slate-800/40"
                      }
                    >
                      <td className="px-4 py-3 font-mono text-cyan-400">
                        EVT-{String(ev.id).padStart(4, "0")}
                      </td>
                      <td className="px-4 py-3 font-mono text-slate-300 whitespace-nowrap">
                        {ev.timestamp}
                      </td>
                      <td className="px-4 py-3 font-mono text-white">{ev.username}</td>
                      <td className="px-4 py-3 font-mono text-slate-300 whitespace-nowrap">
                        {ev.source_ip} <span className="text-slate-500">→</span> {ev.destination_ip}
                      </td>
                      <td className="px-4 py-3 font-mono text-slate-200">{ev.event_type}</td>
                      <td className="px-4 py-3">
                        <span
                          className={`rounded px-2 py-0.5 font-mono text-[11px] ${
                            ev.status === "FAILED"
                              ? "bg-rose-500/15 text-rose-300 border border-rose-500/30"
                              : "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                          }`}
                        >
                          {ev.status}
                        </span>
                      </td>
                      <td className="px-4 py-3">
                        <div className="flex items-center gap-2">
                          <div className="w-16 h-1.5 rounded-full bg-slate-800 overflow-hidden">
                            <div
                              className={`h-full ${
                                ev.anomaly_score >= 0.85
                                  ? "bg-rose-500"
                                  : ev.anomaly_score >= 0.65
                                  ? "bg-amber-500"
                                  : "bg-emerald-500"
                              }`}
                              style={{ width: `${Math.round(ev.anomaly_score * 100)}%` }}
                            />
                          </div>
                          <span
                            className={`font-mono font-semibold ${
                              ev.is_anomalous ? "text-rose-300" : "text-slate-400"
                            }`}
                          >
                            {ev.anomaly_score.toFixed(2)}
                          </span>
                        </div>
                      </td>
                      <td className="px-4 py-3 text-slate-300 max-w-sm">
                        {ev.is_anomalous && (
                          <AlertTriangle className="inline h-3.5 w-3.5 text-amber-400 mr-1.5 -mt-0.5" />
                        )}
                        {ev.detection_reason}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      ) : (
        /* Chronological Incident Timeline */
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="lg:col-span-2 rounded-xl border border-slate-800 bg-[#111827] p-6">
            <div className="flex flex-wrap items-center justify-between gap-3 mb-6">
              <div className="flex items-center gap-2">
                <Clock className="h-5 w-5 text-cyan-400" />
                <h2 className="text-base font-semibold text-white">
                  Chronological Attack Reconstruction
                </h2>
              </div>

              <div className="flex items-center gap-2">
                <select
                  value={entityType}
                  onChange={(e) => {
                    const nextType = e.target.value;
                    setEntityType(nextType);
                    if (nextType === "user") {
                      setEntityValue(timelineData.available_users[0] || "fin_admin");
                    } else if (nextType === "ip") {
                      setEntityValue(timelineData.available_ips[0] || "185.220.101.44");
                    } else {
                      setEntityValue("");
                    }
                  }}
                  className="rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs text-slate-200"
                >
                  <option value="user">Correlate by User</option>
                  <option value="ip">Correlate by IP</option>
                  <option value="all">All Correlated Events</option>
                </select>

                {entityType !== "all" && (
                  <select
                    value={entityValue}
                    onChange={(e) => setEntityValue(e.target.value)}
                    className="rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs font-mono text-cyan-300"
                  >
                    {(entityType === "user"
                      ? timelineData.available_users
                      : timelineData.available_ips
                    ).map((val) => (
                      <option key={val} value={val}>
                        {val}
                      </option>
                    ))}
                  </select>
                )}
              </div>
            </div>

            {/* Vertical Timeline */}
            <div className="relative pl-6 border-l-2 border-slate-800 space-y-4">
              {timelineData.timeline.map((ev) => (
                <div key={ev.id} className="relative">
                  <span
                    className={`absolute -left-[31px] top-2 h-3.5 w-3.5 rounded-full border-2 ${
                      ev.is_anomalous
                        ? "bg-rose-500 border-rose-300 shadow-[0_0_10px_rgba(244,63,94,0.7)]"
                        : "bg-emerald-500 border-emerald-300"
                    }`}
                  />
                  <div
                    className={`rounded-lg border p-4 ${
                      ev.is_anomalous
                        ? "border-rose-500/35 bg-rose-950/15"
                        : "border-slate-800 bg-[#0B1120]/70"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span className="font-mono text-xs text-cyan-400">{ev.timestamp}</span>
                        <span className="font-mono text-xs text-slate-500">
                          EVT-{String(ev.id).padStart(4, "0")}
                        </span>
                      </div>
                      <span
                        className={`rounded px-2 py-0.5 text-[11px] font-mono ${
                          ev.is_anomalous
                            ? "bg-rose-500/20 text-rose-300"
                            : "bg-emerald-500/15 text-emerald-300"
                        }`}
                      >
                        {ev.event_type} · {ev.status} (Score {ev.anomaly_score.toFixed(2)})
                      </span>
                    </div>
                    <div className="mt-1.5 text-xs font-mono text-slate-300">
                      Actor: <span className="text-white">{ev.username}</span> | Path:{" "}
                      <span className="text-cyan-300">{ev.source_ip}</span> →{" "}
                      <span className="text-amber-300">{ev.destination_ip}</span>
                    </div>
                    <p className="mt-1 text-xs text-slate-400">{ev.detection_reason}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* NetworkX-style Entity Correlation Panel */}
          <div className="rounded-xl border border-slate-800 bg-[#111827] p-6 h-fit">
            <div className="flex items-center gap-2 mb-4">
              <Network className="h-5 w-5 text-emerald-400" />
              <h2 className="text-base font-semibold text-white">Event Correlation Graph (Mock NetworkX)</h2>
            </div>
            <p className="text-xs text-slate-400 mb-4">
              Linked actor-to-host edges extracted from the correlated timeline.
            </p>
            <div className="space-y-3">
              {timelineData.correlations.map((edge, idx) => (
                <div
                  key={idx}
                  className="rounded-lg border border-slate-800 bg-[#0B1120] p-3 text-xs space-y-1.5"
                >
                  <div className="flex items-center justify-between">
                    <span className="font-mono font-semibold text-cyan-300">{edge.username}</span>
                    <span className="font-mono text-slate-400">{edge.event_count} event(s)</span>
                  </div>
                  <div className="font-mono text-slate-300">
                    {edge.source_ip} → {edge.destination_ip}
                  </div>
                  {edge.anomalous_count > 0 && (
                    <div className="inline-flex items-center gap-1 text-[11px] font-mono text-rose-300">
                      <Activity className="h-3 w-3" /> {edge.anomalous_count} anomalous transition(s)
                    </div>
                  )}
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
