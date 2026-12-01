import React from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Bot,
  Cpu,
  FileText,
  HardDrive,
  LayoutDashboard,
  LogOut,
  Shield,
  UploadCloud,
  Users,
} from "lucide-react";
import { ROLE_META, useAuth } from "../context/AuthContext";

export default function Layout({ children }) {
  const { user, logout, canAccess } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const roleInfo = ROLE_META[user?.role] || ROLE_META.analyst;

  const navItems = [
    {
      key: "dashboard",
      to: "/dashboard",
      label: "Overview Dashboard",
      icon: LayoutDashboard,
    },
    {
      key: "logs",
      to: "/logs",
      label: "Log Ingestion",
      icon: UploadCloud,
    },
    {
      key: "threats",
      to: "/threats",
      label: user?.role === "investigator" ? "Incident Timeline" : "Threat Detection & Timeline",
      icon: Activity,
    },
    {
      key: "evidence",
      to: "/evidence",
      label: "Digital Evidence Vault",
      icon: HardDrive,
    },
    {
      key: "investigations",
      to: "/investigations?tab=report",
      label: "Investigation Reports",
      icon: FileText,
      matchPath: "/investigations",
      matchQuery: "report",
    },
    {
      key: "investigations",
      to: "/investigations?tab=ai",
      label: "AI Investigation Assistant",
      icon: Bot,
      matchPath: "/investigations",
      matchQuery: "ai",
    },
    {
      key: "users",
      to: "/users",
      label: "User & Role Management",
      icon: Users,
    },
  ];

  function handleLogout() {
    logout();
    navigate("/login");
  }

  return (
    <div className="min-h-screen bg-[#0B1120] text-slate-100 flex">
      {/* Sidebar */}
      <aside className="w-64 shrink-0 border-r border-slate-800/90 bg-[#0F172A]/90 flex flex-col">
        <div className="h-16 px-5 border-b border-slate-800 flex items-center gap-3">
          <div className="h-9 w-9 rounded-lg bg-cyan-500/15 border border-cyan-500/40 flex items-center justify-center">
            <Shield className="h-5 w-5 text-cyan-400" />
          </div>
          <div>
            <div className="text-sm font-bold tracking-wide text-slate-100">CYBERGUARD AI</div>
            <div className="text-[11px] font-mono text-cyan-400/90">SOC &amp; FORENSICS v0.3</div>
          </div>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-1 overflow-y-auto">
          <div className="px-3 pb-2 text-[10px] font-mono uppercase tracking-widest text-slate-500">
            Authorized Modules
          </div>
          {navItems
            .filter((item) => canAccess(item.key))
            .map((item) => {
              const Icon = item.icon;
              const isInvRoute = item.matchPath === "/investigations";
              const currentTab = new URLSearchParams(location.search).get("tab") || "ai";
              const customActive = isInvRoute
                ? location.pathname === "/investigations" && currentTab === item.matchQuery
                : undefined;

              return (
                <NavLink
                  key={item.to}
                  to={item.to}
                  className={({ isActive }) => {
                    const active = customActive !== undefined ? customActive : isActive;
                    return `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                      active
                        ? "bg-cyan-500/15 text-cyan-300 border border-cyan-500/30 shadow-sm"
                        : "text-slate-400 hover:bg-slate-800/70 hover:text-slate-200 border border-transparent"
                    }`;
                  }}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span className="truncate">{item.label}</span>
                </NavLink>
              );
            })}

          <div className="pt-4 mt-4 border-t border-slate-800/80">
            <div className="px-3 pb-2 text-[10px] font-mono uppercase tracking-widest text-slate-500">
              Faculty Review
            </div>
            <NavLink
              to="/blueprint"
              className={({ isActive }) =>
                `flex items-center gap-3 rounded-lg px-3 py-2.5 text-sm font-medium transition ${
                  isActive
                    ? "bg-emerald-500/15 text-emerald-300 border border-emerald-500/30"
                    : "text-slate-400 hover:bg-slate-800/70 hover:text-slate-200 border border-transparent"
                }`
              }
            >
              <Cpu className="h-4 w-4 shrink-0" />
              <span>System Blueprint</span>
            </NavLink>
          </div>
        </nav>

        <div className="p-4 border-t border-slate-800 bg-[#0B1120]/60">
          <div className="flex items-center justify-between text-xs text-slate-400 mb-2">
            <span className="font-mono">SQLite + FastAPI</span>
            <span className="text-emerald-400 font-mono">● ONLINE</span>
          </div>
          <p className="text-[11px] text-slate-500 leading-relaxed">
            BAI586 Mini-Project · Dept. of AIML, JNNCE
          </p>
        </div>
      </aside>

      {/* Main Column */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Bar */}
        <header className="h-16 border-b border-slate-800 bg-[#0F172A]/75 backdrop-blur px-6 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="inline-flex items-center gap-2 rounded-full border border-emerald-500/30 bg-emerald-500/10 px-3 py-1 text-xs font-mono text-emerald-300">
              <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse" />
              Local Single-Instance Mode
            </span>
            <span className="hidden md:inline text-xs text-slate-400 font-mono">
              Phase: Week 1–3 Architecture &amp; RBAC MVP
            </span>
          </div>

          <div className="flex items-center gap-3">
            <div className="text-right hidden sm:block">
              <div className="text-xs font-semibold text-slate-200">{user?.username}</div>
              <div className="text-[11px] font-mono text-slate-400">{user?.email}</div>
            </div>
            <span className={`rounded-full border px-3 py-1 text-xs font-medium ${roleInfo.badgeClass}`}>
              {roleInfo.label}
            </span>
            <button
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-1.5 text-xs font-medium text-slate-300 hover:bg-slate-700 hover:text-white transition"
            >
              <LogOut className="h-3.5 w-3.5" />
              Logout
            </button>
          </div>
        </header>

        <main className="flex-1 p-6 overflow-y-auto">{children}</main>
      </div>
    </div>
  );
}
