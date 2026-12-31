import { useEffect } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes, useLocation } from "react-router-dom";
import { Shell } from "../components/shell/Shell";
import { Skeleton } from "../components/ui/Skeleton";
import { ToastProvider } from "../components/ui/Toast";
import { LoginPage, RegisterPage } from "../features/auth/AuthPages";
import { BatchPage, BatchesPage, NewBatchPage } from "../features/automation/Batches";
import { WorkflowPage, WorkflowRunPage, WorkflowsPage } from "../features/automation/Workflows";
import { ChatPage } from "../features/chat/ChatPage";
import { KnowledgePage } from "../features/knowledge/KnowledgePage";
import { AuditPage } from "../features/workspace/Audit";
import { Dashboard } from "../features/workspace/Dashboard";
import { DrawingEditorPage } from "../features/drawings/DrawingEditor";
import { DrawingWizardPage } from "../features/drawings/DrawingWizard";
import { DocumentPage } from "../features/workspace/DocumentPage";
import { JobPage, JobsPage } from "../features/workspace/Jobs";
import { ProjectPage, ProjectsPage } from "../features/workspace/Projects";
import { SettingsPage } from "../features/workspace/Settings";
import { useAuth } from "../stores/auth";
import "../stores/next-person";

function RequireAuth() {
  const status = useAuth((s) => s.status);
  const { pathname, search } = useLocation();
  // Only a link to a plan (F58) is remembered over the sign-in; everything else starts at the home page.
  const back = pathname.startsWith("/c/") && new URLSearchParams(search).has("project") ? pathname + search : null;
  if (status === "loading") {
    return (
      <div role="status" aria-label="Loading" style={{ padding: 32, display: "grid", gap: 12 }}>
        <Skeleton width={240} height={24} />
        <Skeleton width="60%" height={16} />
        <span className="sr-only">Loading</span>
      </div>
    );
  }
  return status === "signed_in" ? <Outlet /> : <Navigate to="/login" replace state={back} />;
}

export function App() {
  const bootstrap = useAuth((s) => s.bootstrap);
  useEffect(() => void bootstrap(), [bootstrap]);
  return (
    <ToastProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />
          <Route element={<RequireAuth />}>
            <Route element={<Shell />}>
              <Route index element={<ChatPage />} />
              <Route path="c/:conversationId" element={<ChatPage />} />
              <Route path="dashboard" element={<Dashboard />} />
              <Route path="projects" element={<ProjectsPage />} />
              <Route path="projects/:projectId" element={<ProjectPage />} />
              <Route path="projects/:projectId/documents/:name" element={<DocumentPage />} />
              <Route path="projects/:projectId/documents/:name/drawing/edit" element={<DrawingEditorPage />} />
              <Route path="projects/:projectId/documents/:name/drawing/new" element={<DrawingWizardPage />} />
              <Route path="projects/:projectId/jobs" element={<JobsPage />} />
              <Route path="projects/:projectId/jobs/:jobId" element={<JobPage />} />
              <Route path="projects/:projectId/workflows" element={<WorkflowsPage />} />
              <Route path="projects/:projectId/workflows/:workflowId" element={<WorkflowPage />} />
              <Route path="projects/:projectId/workflow-runs/:jobId" element={<WorkflowRunPage />} />
              <Route path="projects/:projectId/batches" element={<BatchesPage />} />
              <Route path="projects/:projectId/batches/new" element={<NewBatchPage />} />
              <Route path="projects/:projectId/batches/:batchId" element={<BatchPage />} />
              <Route path="projects/:projectId/knowledge" element={<KnowledgePage />} />
              <Route path="projects/:projectId/audit" element={<AuditPage />} />
              <Route path="settings" element={<SettingsPage />} />
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  );
}
