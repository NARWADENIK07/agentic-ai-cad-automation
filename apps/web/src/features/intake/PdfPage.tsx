/**
 * Page 1 of a PDF, drawn on a canvas by pdf.js (F34). Loaded only when a PDF is shown, because the library is large.
 * An uploaded PDF is untrusted: only pixels come out of it. There is no annotation layer, so no link can be followed and
 * no form can be sent; the scripting sandbox of pdf.js is not part of the build; nothing is loaded from another address.
 */
import { AnnotationMode, getDocument, GlobalWorkerOptions } from "pdfjs-dist";
import jbig2 from "pdfjs-dist/wasm/jbig2.wasm?url";
import openjpeg from "pdfjs-dist/wasm/openjpeg.wasm?url";
import qcms from "pdfjs-dist/wasm/qcms_bg.wasm?url";
import dingbats from "pdfjs-dist/standard_fonts/FoxitDingbats.pfb?url";
import symbol from "pdfjs-dist/standard_fonts/FoxitSymbol.pfb?url";
import PdfWorker from "pdfjs-dist/build/pdf.worker.min.mjs?worker";
import { useEffect, useRef } from "react";

const LONG_SIDE_PX = 2400; // sharp enough to read a dimension at three times the size on screen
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

export default function PdfPage({ bytes, label, onShown, onFailed }: { bytes: ArrayBuffer; label: string; onShown: (ratio: number) => void; onFailed: () => void }) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const done = useRef({ onShown, onFailed });
  done.current = { onShown, onFailed };

  useEffect(() => {
    let live = true;
    GlobalWorkerOptions.workerPort ??= new PdfWorker();
    // pdf.js takes the buffer over, so it gets a copy
    const task = getDocument({ data: new Uint8Array(bytes.slice(0)), enableXfa: false, useWorkerFetch: false, maxImageSize: MAX_IMAGE_PIXELS, BinaryDataFactory: OwnFiles });
    void (async () => {
      try {
        const page = await (await task.promise).getPage(1);
        const natural = page.getViewport({ scale: 1 });
        const viewport = page.getViewport({ scale: LONG_SIDE_PX / Math.max(natural.width, natural.height) });
        const target = canvas.current;
        if (!live || !target) return;
        target.width = Math.round(viewport.width);
        target.height = Math.round(viewport.height);
        await page.render({ canvas: target, viewport, annotationMode: AnnotationMode.DISABLE }).promise;
        if (live) done.current.onShown(viewport.width / viewport.height);
      } catch {
        if (live) done.current.onFailed();
      }
    })();
    return () => {
      live = false;
      void task.destroy();
    };
  }, [bytes]);

  return <canvas ref={canvas} role="img" aria-label={label} className="sheet__image" />;
}
