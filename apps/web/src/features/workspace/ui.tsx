import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Button } from "../../components/ui/Button";
import { Details } from "../../components/ui/Details";
import { Skeleton } from "../../components/ui/Skeleton";
import { ApiError } from "../../services/api";
import "./workspace.css";

export interface Loaded<T> {
  data: T | null;
  error: ApiError | null;
  loading: boolean;
  reload: () => void;
}

/** Load once per key and again on `reload()`. A stale answer (the key changed meanwhile) is dropped. */
export function useLoad<T>(load: () => Promise<T>, key: string): Loaded<T> {
  const [state, setState] = useState<{ data: T | null; error: ApiError | null; loading: boolean }>({ data: null, error: null, loading: true });
  const [tick, setTick] = useState(0);
  const loader = useRef(load);
  loader.current = load;
  useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    loader.current().then(
      (data) => live && setState({ data, error: null, loading: false }),
      (e: unknown) => live && setState({ data: null, error: e instanceof ApiError ? e : new ApiError(0, "INTERNAL_ERROR", "Something went wrong. Retry in a moment."), loading: false }),
    );
    return () => {
      live = false;
    };
  }, [key, tick]);
  const reload = useCallback(() => setTick((n) => n + 1), []);
  return { ...state, reload };
}

export function Page({ title, back, actions, children, wide }: { title: string; back?: { to: string; label: string }; actions?: ReactNode; children: ReactNode; wide?: boolean }) {
  return (
    <div className={`page ${wide ? "page--wide" : ""}`}>
      <header className="page__head">
        {back && <Link to={back.to} className="page__back">← {back.label}</Link>}
        <div className="page__titlerow">
          <h1 className="page__title serif">{title}</h1>
          {actions && <div className="page__actions">{actions}</div>}
        </div>
      </header>
      {children}
    </div>
  );
}

export function Loading({ rows = 3 }: { rows?: number }) {
  return (
    <div role="status" aria-label="Loading" className="loading">
      {Array.from({ length: rows }, (_, i) => <Skeleton key={i} width={i === 0 ? "40%" : "100%"} height={i === 0 ? 20 : 44} />)}
      <span className="sr-only">Loading</span>
    </div>
  );
}

/** What happened, why, what to do (DESIGN_SYSTEM section 8). */
export function ErrorNote({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  const hint = error.code === "PERMISSION_DENIED" ? "Ask an organization admin for access." : error.retryable ? "Retry in a moment." : "";
  return (
    <div role="alert" className="note note--danger">
      <p>{error.message} {hint}</p>
      {onRetry && <Button variant="secondary" onClick={onRetry}>Retry</Button>}
      {error.correlationId && <Details><p className="muted mono">Reference {error.correlationId}</p></Details>}
    </div>
  );
}

export function Empty({ children, action }: { children: ReactNode; action?: ReactNode }) {
  return (
    <div className="empty" data-testid="empty">
      <p className="muted">{children}</p>
      {action}
    </div>
  );
}

/** Handles the three states every screen needs, then hands the data to `children`. */
export function Async<T>({ state, children, rows }: { state: Loaded<T>; children: (data: T) => ReactNode; rows?: number }) {
  if (state.loading && !state.data) return <Loading rows={rows} />;
  if (state.error) return <ErrorNote error={state.error} onRetry={state.reload} />;
  return state.data === null ? null : <>{children(state.data)}</>;
}
