import { useEffect, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { Button } from "../../components/ui/Button";
import { ApiError } from "../../services/api";
import { drawingsApi } from "../../services/drawings-api";
import { ErrorNote, Loading, useLoad } from "../workspace/ui";
import { FIT, checkBytes, onKey, panBy, svgDataUrl, zoomBy, type ViewBox } from "./model";

/** The bytes of a stored preview as a `data:` address for an `<img>`, checked against the server's checksum. */
export const useSheetImage = (url: string) => useLoad(async () => {
  const { bytes, sha256 } = await drawingsApi.preview(url);
  const integrity = await checkBytes(bytes, sha256);
  if (integrity === "mismatch") throw new ApiError(0, "INTERNAL_ERROR", "The preview was damaged on the way and is not shown.", true);
  return { src: svgDataUrl(bytes), integrity };
}, `preview:${url}`);

/**
 * The stored preview of a drawing. Security rule of the owner (ADR D-058): the SVG is shown only in an `<img>` from a
 * `data:` address, never as inline SVG, `<object>` or `<iframe>`. A browser runs nothing and loads nothing inside it.
 */
export function DrawingPreview({ url, alt }: { url: string; alt: string }) {
  const image = useSheetImage(url);
  const [view, setView] = useState<ViewBox>(FIT);
  const frame = useRef<HTMLDivElement>(null);
  const drag = useRef<{ x: number; y: number } | null>(null);
  useEffect(() => setView(FIT), [url]);

  const size = () => ({ width: frame.current?.clientWidth ?? 0, height: frame.current?.clientHeight ?? 0 });
  const key = (e: KeyboardEvent) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    const next = onKey(view, e.key, size());
    if (!next) return;
    e.preventDefault();
    setView(next);
  };
  const down = (e: PointerEvent<HTMLDivElement>) => {
    if (view.zoom === 1) return; // nothing to move, and a finger must still scroll the page
    drag.current = { x: e.clientX, y: e.clientY };
    e.currentTarget.setPointerCapture?.(e.pointerId);
  };
  const move = (e: PointerEvent) => {
    const from = drag.current;
    if (!from) return;
    drag.current = { x: e.clientX, y: e.clientY };
    setView((v) => panBy(v, e.clientX - from.x, e.clientY - from.y, size()));
  };
  const up = () => { drag.current = null; };

  if (image.error) return <ErrorNote error={image.error} onRetry={image.reload} />;
  if (!image.data) return <Loading rows={2} />;
  return (
    <div className="sheet-preview">
      <div className="toolbar">
        <Button onClick={() => setView((v) => zoomBy(v, 1.25))}>Zoom in</Button>
        <Button onClick={() => setView((v) => zoomBy(v, 0.8))} disabled={view.zoom === 1}>Zoom out</Button>
        <Button onClick={() => setView(FIT)} disabled={view.zoom === 1}>Fit</Button>
        <span className="muted sheet-preview__zoom" role="status">Zoom {Math.round(view.zoom * 100)} %</span>
      </div>
      <div
        ref={frame} className="sheet-preview__frame" data-zoomed={view.zoom > 1} tabIndex={0} role="group"
        aria-label="Drawing preview. Plus and minus zoom, arrow keys move, F fits the sheet."
        onKeyDown={key} onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up}
      >
        <img src={image.data.src} alt={alt} draggable={false} style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.zoom})` }} />
      </div>
      {image.data.integrity === "unchecked" && <p className="muted">This browser could not check the preview for transfer errors, because the page is not served over HTTPS.</p>}
    </div>
  );
}
