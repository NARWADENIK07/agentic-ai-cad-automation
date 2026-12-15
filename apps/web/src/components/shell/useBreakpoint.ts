import { useEffect, useState } from "react";

/** DESIGN_SYSTEM section 9: wide >= 1200 px, mid 900-1199 px, narrow < 900 px. */
export type Breakpoint = "wide" | "mid" | "narrow";

const read = (): Breakpoint => {
  const w = window.innerWidth;
  return w >= 1200 ? "wide" : w >= 900 ? "mid" : "narrow";
};

export function useBreakpoint(): Breakpoint {
  const [bp, setBp] = useState<Breakpoint>(read);
  useEffect(() => {
    const on = () => setBp(read());
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);
  return bp;
}
