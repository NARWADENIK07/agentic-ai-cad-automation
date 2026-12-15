import { useEffect } from "react";
import { BrowserRouter, Navigate, Outlet, Route, Routes } from "react-router-dom";
import { Shell } from "../components/shell/Shell";
import { Skeleton } from "../components/ui/Skeleton";
import { ToastProvider } from "../components/ui/Toast";
import { LoginPage, RegisterPage } from "../features/auth/AuthPages";
import { ChatPage } from "../features/chat/ChatPage";
import { useAuth } from "../stores/auth";

function RequireAuth() {
  const status = useAuth((s) => s.status);
  if (status === "loading") {
    return (
      <div role="status" aria-label="Loading" style={{ padding: 32, display: "grid", gap: 12 }}>
        <Skeleton width={240} height={24} />
        <Skeleton width="60%" height={16} />
        <span className="sr-only">Loading</span>
      </div>
    );
  }
  return status === "signed_in" ? <Outlet /> : <Navigate to="/login" replace />;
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
            </Route>
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </ToastProvider>
  );
}
