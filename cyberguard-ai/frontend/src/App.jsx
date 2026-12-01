import React from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import ProtectedRoute from "./components/ProtectedRoute";
import { ToastProvider } from "./components/Toast";
import { AuthProvider } from "./context/AuthContext";
import DashboardPage from "./pages/DashboardPage";
import EvidenceVaultPage from "./pages/EvidenceVaultPage";
import InvestigationsPage from "./pages/InvestigationsPage";
import LoginPage from "./pages/LoginPage";
import LogIngestionPage from "./pages/LogIngestionPage";
import SystemBlueprintPage from "./pages/SystemBlueprintPage";
import ThreatTimelinePage from "./pages/ThreatTimelinePage";
import UsersPage from "./pages/UsersPage";

function AppShell({ routeKey, children }) {
  return (
    <ProtectedRoute routeKey={routeKey}>
      <Layout>{children}</Layout>
    </ProtectedRoute>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AuthProvider>
        <ToastProvider>
          <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route
              path="/dashboard"
              element={
                <AppShell routeKey="dashboard">
                  <DashboardPage />
                </AppShell>
              }
            />
            <Route
              path="/logs"
              element={
                <AppShell routeKey="logs">
                  <LogIngestionPage />
                </AppShell>
              }
            />
            <Route
              path="/threats"
              element={
                <AppShell routeKey="threats">
                  <ThreatTimelinePage />
                </AppShell>
              }
            />
            <Route
              path="/evidence"
              element={
                <AppShell routeKey="evidence">
                  <EvidenceVaultPage />
                </AppShell>
              }
            />
            <Route
              path="/investigations"
              element={
                <AppShell routeKey="investigations">
                  <InvestigationsPage />
                </AppShell>
              }
            />
            <Route
              path="/users"
              element={
                <AppShell routeKey="users">
                  <UsersPage />
                </AppShell>
              }
            />
            <Route
              path="/blueprint"
              element={
                <AppShell routeKey="blueprint">
                  <SystemBlueprintPage />
                </AppShell>
              }
            />
            <Route path="*" element={<Navigate to="/dashboard" replace />} />
          </Routes>
        </ToastProvider>
      </AuthProvider>
    </BrowserRouter>
  );
}
