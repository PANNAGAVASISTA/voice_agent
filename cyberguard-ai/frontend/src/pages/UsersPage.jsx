import React, { useEffect, useState } from "react";
import { UserPlus, Users } from "lucide-react";
import { apiFetch } from "../api/client";
import { ROLE_META, useAuth } from "../context/AuthContext";
import { useToast } from "../components/Toast";

export default function UsersPage() {
  const { user: currentUser } = useAuth();
  const { addToast } = useToast();
  const [users, setUsers] = useState([]);
  const [form, setForm] = useState({ username: "", email: "", password: "", role: "analyst" });

  async function loadUsers() {
    try {
      const data = await apiFetch("/api/users");
      setUsers(data);
    } catch (err) {
      addToast(err.message, "error");
    }
  }

  useEffect(() => {
    loadUsers();
  }, []);

  async function handleCreateUser(e) {
    e.preventDefault();
    try {
      await apiFetch("/api/users", {
        method: "POST",
        body: JSON.stringify(form),
      });
      addToast(`Created user "${form.username}" with role "${form.role}".`, "success");
      setForm({ username: "", email: "", password: "", role: "analyst" });
      loadUsers();
    } catch (err) {
      addToast(err.message, "error");
    }
  }

  async function handleRoleChange(userId, nextRole) {
    try {
      await apiFetch(`/api/users/${userId}/role`, {
        method: "PATCH",
        body: JSON.stringify({ role: nextRole }),
      });
      addToast("Updated user role.", "success");
      loadUsers();
    } catch (err) {
      addToast(err.message, "error");
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">User &amp; Role Management</h1>
        <p className="text-sm text-slate-400 mt-1">
          Admin-only RBAC administration (`users` SQLite table). Manage SOC analysts, forensics
          investigators, and IT managers.
        </p>
      </div>

      {/* Create User Form */}
      <form
        onSubmit={handleCreateUser}
        className="rounded-xl border border-slate-800 bg-[#111827] p-5 grid grid-cols-1 sm:grid-cols-5 gap-3 items-end"
      >
        <div>
          <label className="block text-[11px] font-mono text-slate-400 mb-1">Username</label>
          <input
            type="text"
            required
            value={form.username}
            onChange={(e) => setForm({ ...form, username: e.target.value })}
            placeholder="new_analyst"
            className="w-full rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-100"
          />
        </div>
        <div>
          <label className="block text-[11px] font-mono text-slate-400 mb-1">Email</label>
          <input
            type="email"
            required
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })}
            placeholder="user@cyberguard.local"
            className="w-full rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-100"
          />
        </div>
        <div>
          <label className="block text-[11px] font-mono text-slate-400 mb-1">Password</label>
          <input
            type="password"
            required
            minLength={4}
            value={form.password}
            onChange={(e) => setForm({ ...form, password: e.target.value })}
            placeholder="Min 4 chars"
            className="w-full rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-100"
          />
        </div>
        <div>
          <label className="block text-[11px] font-mono text-slate-400 mb-1">Role</label>
          <select
            value={form.role}
            onChange={(e) => setForm({ ...form, role: e.target.value })}
            className="w-full rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-100"
          >
            <option value="admin">admin</option>
            <option value="analyst">analyst</option>
            <option value="investigator">investigator</option>
            <option value="manager">manager</option>
          </select>
        </div>
        <button
          type="submit"
          className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-cyan-500 hover:bg-cyan-400 text-slate-950 font-semibold px-4 py-2 text-xs transition"
        >
          <UserPlus className="h-4 w-4" /> Add User
        </button>
      </form>

      {/* Users Table */}
      <div className="rounded-xl border border-slate-800 bg-[#111827] overflow-hidden">
        <div className="px-6 py-4 border-b border-slate-800 flex items-center gap-2">
          <Users className="h-4 w-4 text-cyan-400" />
          <h2 className="text-base font-semibold text-white">Registered Accounts ({users.length})</h2>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="bg-[#0F172A] text-xs font-mono uppercase text-slate-400 border-b border-slate-800">
              <tr>
                <th className="px-5 py-3">ID</th>
                <th className="px-5 py-3">Username</th>
                <th className="px-5 py-3">Email</th>
                <th className="px-5 py-3">Role Badge</th>
                <th className="px-5 py-3">Assign Role</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/80">
              {users.map((u) => {
                const meta = ROLE_META[u.role] || ROLE_META.analyst;
                return (
                  <tr key={u.id} className="hover:bg-slate-800/30">
                    <td className="px-5 py-3 font-mono text-cyan-400">#{u.id}</td>
                    <td className="px-5 py-3 font-mono text-white">{u.username}</td>
                    <td className="px-5 py-3 font-mono text-xs text-slate-300">{u.email}</td>
                    <td className="px-5 py-3">
                      <span className={`rounded-full border px-2.5 py-0.5 text-xs ${meta.badgeClass}`}>
                        {meta.label}
                      </span>
                    </td>
                    <td className="px-5 py-3">
                      <select
                        disabled={u.id === currentUser?.id}
                        value={u.role}
                        onChange={(e) => handleRoleChange(u.id, e.target.value)}
                        className="rounded-lg border border-slate-700 bg-[#0B1120] px-2.5 py-1 text-xs font-mono text-slate-200 disabled:opacity-50"
                      >
                        <option value="admin">admin</option>
                        <option value="analyst">analyst</option>
                        <option value="investigator">investigator</option>
                        <option value="manager">manager</option>
                      </select>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
