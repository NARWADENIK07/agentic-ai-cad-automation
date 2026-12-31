import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { Button } from "../../components/ui/Button";
import { Skeleton } from "../../components/ui/Skeleton";
import { intakeApi } from "../../services/intake-api";
import "./intake.css";

const PdfPage = lazy(() => import("./PdfPage"));
const ZOOMS = [1, 2, 3, 4, 6];
const PAD = 0.004; // PDF text places are estimates; a little room keeps the text inside its mark

export interface Mark {
  id: string;
  number: number;
  /** A value that waits for a decision always shows its number; the others only when chosen, to keep the sheet readable. */
  waits: boolean;
  text: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

type Source = { state: "loading" } | { state: "failed" } | { state: "ready"; bytes: ArrayBuffer; type: string; url: string | null };

/** The original drawing, with numbered marks where values were read. If it cannot be shown it says so and the values stay usable. */
export function SourceViewer({ projectId, drawingId, name, pages = 1, marks = [], active = null, onPick }: {
  projectId: string;
  drawingId: string;
  name: string;
  pages?: number;
  marks?: Mark[];
  active?: string | null;
  onPick?: (id: string) => void;
}) {
  const [source, setSource] = useState<Source>({ state: "loading" });
  const [drawn, setDrawn] = useState(false);
  const [zoom, setZoom] = useState(0);
  const frame = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let live = true;
    let url: string | null = null;
    setSource({ state: "loading" });
    setDrawn(false);
    intakeApi.source(projectId, drawingId).then(
      ({ bytes, type }) => {
        if (!live) return;
        if (type !== "application/pdf") url = URL.createObjectURL(new Blob([bytes], { type }));
        setSource({ state: "ready", bytes, type, url });
      },
      () => live && setSource({ state: "failed" }),
    );
    return () => {
      live = false;
      if (url) URL.revokeObjectURL(url);
    };
  }, [projectId, drawingId]);

  // Bring the chosen mark into view inside the frame; the page itself does not move.
  useEffect(() => {
    const box = frame.current;
    const mark = marks.find((m) => m.id === active);
    if (!box || !mark || !drawn) return;
    const left = (mark.x + mark.w / 2) * box.scrollWidth - box.clientWidth / 2;
    const top = (mark.y + mark.h / 2) * box.scrollHeight - box.clientHeight / 2;
    box.scrollTo?.({ left, top });
  }, [active, marks, drawn, zoom]);

  if (source.state === "failed") return <p className="note" role="status">The original drawing cannot be shown here. Compare with your own copy.</p>;
  const failed = () => setSource({ state: "failed" });
  const label = `Drawing ${name}, page 1`;
  return (
    <div className="source-sheet">
      <div className="sheet__frame" ref={frame} tabIndex={0} role="group" aria-label="Drawing, scroll to move">
        <div className="sheet__page" style={{ width: `${ZOOMS[zoom]! * 100}%` }}>
          {!drawn && <Skeleton width="100%" height={220} />}
          {source.state === "ready" && (source.url
            ? <img className="sheet__image" src={source.url} alt={label} onLoad={() => setDrawn(true)} onError={failed} />
            : <Suspense fallback={null}><PdfPage bytes={source.bytes} label={label} onShown={() => setDrawn(true)} onFailed={failed} /></Suspense>)}
          {drawn && marks.map((m) => (
            // The list beside it does the same for the keyboard, so the marks are not extra tab stops.
            <button key={m.id} type="button" tabIndex={-1} className={`mark ${m.waits ? "" : "mark--other"} ${m.id === active ? "mark--active" : ""}`} aria-label={`Value ${m.number} on the drawing: ${m.text}`} onClick={() => onPick?.(m.id)}
              style={{ left: `${(m.x - PAD) * 100}%`, top: `${(m.y - PAD) * 100}%`, width: `${(m.w + 2 * PAD) * 100}%`, height: `${(m.h + 2 * PAD) * 100}%` }}>
              {(m.waits || m.id === active) && <span className="mark__number" aria-hidden="true">{m.number}</span>}
            </button>
          ))}
        </div>
      </div>
      <div className="sheet__bar">
        <Button aria-label="Zoom out" disabled={zoom === 0} onClick={() => setZoom((z) => z - 1)}>−</Button>
        <span className="mono" aria-live="polite">{Math.round(ZOOMS[zoom]! * 100)}%</span>
        <Button aria-label="Zoom in" disabled={zoom === ZOOMS.length - 1} onClick={() => setZoom((z) => z + 1)}>+</Button>
        {pages > 1 && <span className="muted">Only page 1 was read.</span>}
      </div>
    </div>
  );
}
