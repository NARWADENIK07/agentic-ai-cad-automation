import { useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import type { Sheet } from "../../services/drawings-api";
import { ErrorNote, Loading } from "../workspace/ui";
import { SHEET_MM, centerOf, isShown, mm, nudge, snap, type Edits, type ViewRow } from "./edit-model";
import { previewAlt } from "./model";
import { useSheetImage } from "./DrawingPreview";

type Point = [number, number];

/**
 * The stored picture with a frame on every view. The frames are the app's own elements on top of the `<img>`; the
 * drawing itself is never inline. `still` (narrow screens): the frames are only shown, the number fields move them.
 */
export function SheetFrames({ sheet, rows, edits, marks, still, locked, onMove }: { sheet: Sheet; rows: ViewRow[]; edits: Edits; marks: Record<string, string[]>; still: boolean; locked: boolean; onMove: (id: string, to: Point | null) => void }) {
  const image = useSheetImage(sheet.preview_url);
  const paper = useRef<HTMLDivElement>(null);
  const drag = useRef<{ id: string; x: number; y: number; from: Point; moving: boolean } | null>(null);
  const [active, setActive] = useState<string | null>(null);
  const [said, setSaid] = useState("");
  const [w, h] = SHEET_MM[sheet.sheet] ?? [420, 297];

  const down = (e: PointerEvent, id: string, from: Point) => {
    if (e.button !== 0) return;
    drag.current = { id, x: e.clientX, y: e.clientY, from, moving: false };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const move = (e: PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const [dx, dy] = [e.clientX - d.x, e.clientY - d.y];
    if (!d.moving && Math.hypot(dx, dy) < 4) return; // a click does not move a view
    d.moving = true;
    const perPx = w / (paper.current?.getBoundingClientRect().width || w);
    const within = (n: number, max: number) => Math.min(max, Math.max(0, n));
    onMove(d.id, [within(snap(d.from[0] + dx * perPx), w), within(snap(d.from[1] - dy * perPx), h)]);
  };
  const up = () => { drag.current = null; };
  const key = (e: KeyboardEvent, row: ViewRow, center: Point) => {
    if (e.key === "Escape") {
      drag.current = null;
      onMove(row.id, null);
      setSaid(`${row.name}: back to where it was`);
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const to = nudge(center, e.key, e.shiftKey);
    if (!to) return;
    e.preventDefault();
    onMove(row.id, to);
    setSaid(`${row.name}: x ${mm(to[0])}, y ${mm(to[1])}`);
  };

  if (image.error) return <ErrorNote error={image.error} onRetry={image.reload} />;
  if (!image.data) return <Loading rows={2} />;
  return (
    <div className="sheet-frames" ref={paper}>
      <img src={image.data.src} alt={previewAlt(sheet)} draggable={false} />
      {rows.map((row, i) => {
        const center = isShown(row, edits) ? centerOf(row, edits) : null;
        if (!center || !row.size) return null;
        const [vw, vh] = row.size;
        const wrong = marks[row.id];
        const style = { left: `${((center[0] - vw / 2) / w) * 100}%`, top: `${((h - center[1] - vh / 2) / h) * 100}%`, width: `${(vw / w) * 100}%`, height: `${(vh / h) * 100}%` };
        const r = row.room!;
        const inner = (
          <>
            {(active === row.id || wrong) && <span className="sheet-frame__room" style={{ left: `${(-r.left / vw) * 100}%`, right: `${(-r.right / vw) * 100}%`, top: `${(-r.top / vh) * 100}%`, bottom: `${(-r.bottom / vh) * 100}%` }} />}
            <span className="sheet-frame__number">{i + 1}{wrong ? " !" : ""}</span>
          </>
        );
        if (still) return <span key={row.id} aria-hidden="true" className="sheet-frame" data-wrong={!!wrong} style={style}>{inner}</span>;
        return (
          <button
            key={row.id} type="button" className="sheet-frame" data-wrong={!!wrong} style={style} disabled={locked} aria-describedby="frames-help"
            aria-label={`Move ${row.name}: x ${mm(center[0])}, y ${mm(center[1])} mm${wrong ? `. ${wrong.join(". ")}` : ""}`}
            onPointerDown={(e) => down(e, row.id, center)} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
            onKeyDown={(e) => key(e, row, center)} onFocus={() => setActive(row.id)} onBlur={() => setActive(null)}
          >{inner}</button>
        );
      })}
      <span className="sr-only" aria-live="polite">{said}</span>
    </div>
  );
}
