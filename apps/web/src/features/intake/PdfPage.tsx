/**
 * Page 1 of a PDF, drawn on a canvas by pdf.js (F34). Loaded only when a PDF is shown, because the library is large.
 * An uploaded PDF is untrusted: only pixels come out of it. There is no annotation layer, so no link can be followed and
 * no form can be sent; the scripting sandbox of pdf.js is not part of the build; nothing is loaded from another address.
 * The `legacy` build brings the newest JavaScript functions along: the engine of the desktop app does not have them all.
 */
import { AnnotationMode, getDocument, GlobalWorkerOptions, RenderingCancelledException, type PDFPageProxy, type RenderTask } from "pdfjs-dist/legacy/build/pdf.mjs";
import jbig2 from "pdfjs-dist/wasm/jbig2.wasm?url";
import openjpeg from "pdfjs-dist/wasm/openjpeg.wasm?url";
import qcms from "pdfjs-dist/wasm/qcms_bg.wasm?url";
import dingbats from "pdfjs-dist/standard_fonts/FoxitDingbats.pfb?url";
import symbol from "pdfjs-dist/standard_fonts/FoxitSymbol.pfb?url";
import PdfWorker from "pdfjs-dist/legacy/build/pdf.worker.min.mjs?worker";
import { useEffect, useRef } from "react";

const MAX_SIDE_PX = 5000; // of the canvas, whatever the zoom and the screen
const MAX_IMAGE_PIXELS = 40_000_000; // the limit of the upload (F25)
/** Our own copies of what pdf.js may ask for: scan decoders, and the fonts that hold signs such as Ø. */
const FILES: Record<string, string> = {
  "jbig2.wasm": jbig2,
  "openjpeg.wasm": openjpeg,
  "qcms_bg.wasm": qcms,
  "FoxitDingbats.pfb": dingbats,
  "FoxitSymbol.pfb": symbol,
};

class OwnFiles {
  async fetch({ filename }: { filename: string }): Promise<Uint8Array> {
    const url = FILES[filename];
    if (!url) throw new Error("not available");
    const answer = await fetch(url);
    if (!answer.ok) throw new Error("not available");
    return new Uint8Array(await answer.arrayBuffer());
  }
}

export default function PdfPage({ bytes, label, onShown, onFailed }: { bytes: ArrayBuffer; label: string; onShown: () => void; onFailed: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const done = useRef({ onShown, onFailed });
  done.current = { onShown, onFailed };

  useEffect(() => {
    let live = true;
    GlobalWorkerOptions.workerPort ??= new PdfWorker();
    // pdf.js takes the buffer over, so it gets a copy
    const task = getDocument({ data: new Uint8Array(bytes.slice(0)), enableXfa: false, useWorkerFetch: false, maxImageSize: MAX_IMAGE_PIXELS, BinaryDataFactory: OwnFiles });
    let page: PDFPageProxy | null = null;
    let drawing: RenderTask | null = null;
    let drawnWidth = 0;
    /** Drawn at the size it is shown: a larger picture made smaller by the browser loses the thin lines of a drawing. */
    const draw = async () => {
      const target = canvas.current;
      const shown = target?.parentElement?.clientWidth ?? 0;
      if (!live || !page || !target || shown === 0 || shown === drawnWidth) return;
      drawnWidth = shown;
      drawing?.cancel();
      const natural = page.getViewport({ scale: 1 });
      const scale = Math.min((shown * window.devicePixelRatio) / natural.width, MAX_SIDE_PX / Math.max(natural.width, natural.height));
      const viewport = page.getViewport({ scale });
      // Drawn aside and copied when complete, so the sheet does not flash empty and two drawings never share a canvas.
      const aside = document.createElement("canvas");
      aside.width = Math.round(viewport.width);
      aside.height = Math.round(viewport.height);
      const mine = page.render({ canvas: aside, viewport, annotationMode: AnnotationMode.DISABLE });
      drawing = mine;
      try {
        await mine.promise;
      } catch (e) {
        if (e instanceof RenderingCancelledException) return;
        throw e;
      }
      if (!live || drawing !== mine) return;
      target.width = aside.width;
      target.height = aside.height;
      target.getContext("2d")?.drawImage(aside, 0, 0);
      done.current.onShown();
    };
    const failed = () => live && done.current.onFailed();
    const watch = new ResizeObserver(() => void draw().catch(failed));
    void task.promise
      .then((pdf) => pdf.getPage(1))
      .then((first) => {
        page = first;
        if (live && canvas.current?.parentElement) watch.observe(canvas.current.parentElement); // draws once now, and after each zoom
      })
      .catch(failed);
    return () => {
      live = false;
      watch.disconnect();
      drawing?.cancel();
      void task.destroy();
    };
  }, [bytes]);

  return <canvas ref={canvas} role="img" aria-label={label} className="sheet__image" />;
}
