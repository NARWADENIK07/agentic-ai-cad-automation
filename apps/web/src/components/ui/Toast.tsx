import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

interface ToastItem {
  id: number;
  message: string;
}

const ToastContext = createContext<{ show: (message: string) => void } | null>(null);

export const TOAST_MS = 4000;

/** Bottom-center toasts, 4 s. Repeat the action verb ("Approved", "Exported STEP"). The region is a polite live region. */
export function ToastProvider({ children, durationMs = TOAST_MS }: { children: ReactNode; durationMs?: number }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const next = useRef(1);
  const timers = useRef(new Set<ReturnType<typeof setTimeout>>());

  const show = useCallback(
    (message: string) => {
      const id = next.current++;
      setItems((list) => [...list, { id, message }]);
      const t = setTimeout(() => {
        timers.current.delete(t);
        setItems((list) => list.filter((x) => x.id !== id));
      }, durationMs);
      timers.current.add(t);
    },
    [durationMs],
  );

  useEffect(() => {
    const all = timers.current;
    return () => all.forEach(clearTimeout);
  }, []);

  const value = useMemo(() => ({ show }), [show]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="ui-toasts" role="status" aria-live="polite" aria-atomic="false">
        {items.map((t) => (
          <div key={t.id} className="ui-toast">{t.message}</div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): { show: (message: string) => void } {
  const ctx = useContext(ToastContext);
  if (!ctx) throw new Error("useToast needs a <ToastProvider>.");
  return ctx;
}
