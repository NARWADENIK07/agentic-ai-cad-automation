import { useCallback, useEffect, useRef, useState } from "react";
import {
  AmbientLight, Box3, Box3Helper, Color, DirectionalLight, EdgesGeometry, Group, LineBasicMaterial, LineSegments, Mesh,
  MeshStandardMaterial, OrthographicCamera, PerspectiveCamera, Scene, Vector3, WebGLRenderer, type BufferGeometry,
} from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { requestBytes } from "../../services/api";
import { IconButton } from "../../components/ui/Button";
import { mm } from "./model";
import "./viewer.css";

import { PREVIEW_LABEL } from "./viewer-label";
const KEYS = "3D preview. Arrow keys pan, Shift and arrow keys orbit, plus and minus zoom, F fits the model, W toggles wireframe.";

type State = "loading" | "ready" | "error" | "unsupported";

export interface ViewerProps {
  /** `/api/v1/.../preview` address of the GLB (millimetres, Z up). */
  url: string;
  /** Checksum recorded with the artifact; the mesh is shown only when the bytes match (skipped without Web Crypto). */
  sha256?: string;
  /** Called with the bounding-box size of the loaded mesh in mm, so the page can print it as text. */
  onMeasured?: (size: [number, number, number]) => void;
}

/** Reads a design token as a three.js color, so the scene follows the light and dark themes. */
function token(name: string, fallback: string): Color {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  try {
    return new Color(value || fallback);
  } catch {
    return new Color(fallback);
  }
}

async function digest(bytes: ArrayBuffer): Promise<string | null> {
  if (!globalThis.crypto?.subtle) return null;
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), (b) => b.toString(16).padStart(2, "0")).join("");
}

function webglAvailable(): boolean {
  try {
    const c = document.createElement("canvas");
    return Boolean(c.getContext("webgl2") ?? c.getContext("webgl"));
  } catch {
    return false;
  }
}

interface Rig {
  scene: Scene;
  renderer: WebGLRenderer;
  persp: PerspectiveCamera;
  ortho: OrthographicCamera;
  camera: PerspectiveCamera | OrthographicCamera;
  controls: OrbitControls;
  model: Group | null;
  box: Box3;
  bounds: Box3Helper | null;
  render: () => void;
  recolor: () => void;
}

/**
 * Orbit, pan, zoom, fit, wireframe, perspective/orthographic and a bounding-box dimension overlay (DESIGN_SYSTEM section 5).
 * All assets are bundled; nothing is fetched from a CDN. The viewer shows a display mesh and never edits geometry.
 */
export function Viewer({ url, sha256, onMeasured }: ViewerProps) {
  const host = useRef<HTMLDivElement>(null);
  const rig = useRef<Rig | null>(null);
  const labels = useRef<Record<"x" | "y" | "z", HTMLSpanElement | null>>({ x: null, y: null, z: null });
  const [state, setState] = useState<State>("loading");
  const [problem, setProblem] = useState("");
  const [wire, setWire] = useState(false);
  const [ortho, setOrtho] = useState(false);
  const [dims, setDims] = useState(true);
  const [triangles, setTriangles] = useState(0);
  const [azimuth, setAzimuth] = useState(0);
  const measured = useRef(onMeasured);
  measured.current = onMeasured;

  // ---- scene setup and mesh loading (once per url) ----
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    setState("loading");
    setProblem("");
    if (!webglAvailable()) {
      setState("unsupported");
      return;
    }
    let disposed = false;
    const renderer = new WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    const canvas = renderer.domElement;
    canvas.className = "viewer__canvas";
    canvas.dataset.testid = "viewer-canvas";
    canvas.setAttribute("aria-hidden", "true");
    el.prepend(canvas);

    const scene = new Scene();
    const persp = new PerspectiveCamera(35, 1, 0.1, 100000);
    const ortho = new OrthographicCamera(-1, 1, 1, -1, -100000, 100000);
    for (const cam of [persp, ortho]) cam.up.set(0, 0, 1); // CAD frame: Z is up
    const ambient = new AmbientLight(0xffffff, 1.1);
    const key = new DirectionalLight(0xffffff, 2.2);
    key.position.set(0.6, -1, 1.4);
    scene.add(ambient, key);
    const controls = new OrbitControls(persp, canvas);
    controls.enableDamping = false;
    controls.screenSpacePanning = true;
    controls.listenToKeyEvents(el);
    controls.keyPanSpeed = 20;

    const r: Rig = {
      scene, renderer, persp, ortho, camera: persp, controls, model: null, box: new Box3(), bounds: null,
      render: () => undefined, recolor: () => undefined,
    };
    rig.current = r;

    const project = (point: Vector3, span: HTMLSpanElement | null) => {
      if (!span) return;
      const p = point.clone().project(r.camera);
      const visible = p.z > -1 && p.z < 1;
      span.style.transform = `translate(-50%, -50%) translate(${((p.x + 1) / 2) * el.clientWidth}px, ${((1 - p.y) / 2) * el.clientHeight}px)`;
      span.style.visibility = visible ? "visible" : "hidden";
    };
    r.render = () => {
      r.camera.updateMatrixWorld();
      renderer.render(scene, r.camera);
      if (r.model) {
        const { min, max } = r.box;
        const mid = (a: number, b: number) => (a + b) / 2;
        project(new Vector3(mid(min.x, max.x), min.y, min.z), labels.current.x);
        project(new Vector3(max.x, mid(min.y, max.y), min.z), labels.current.y);
        project(new Vector3(min.x, min.y, mid(min.z, max.z)), labels.current.z);
      }
    };
    controls.addEventListener("change", () => {
      r.render();
      const o = r.camera.position.clone().sub(controls.target);
      setAzimuth(Math.round((Math.atan2(o.y, o.x) * 180) / Math.PI));
    });

    r.recolor = () => {
      const body = token("--text-faint", "#87867F");
      const line = token("--text", "#141413");
      const accent = token("--accent", "#D97757");
      r.model?.traverse((o) => {
        if (o instanceof Mesh) (o.material as MeshStandardMaterial).color.copy(body);
        if (o instanceof LineSegments) (o.material as LineBasicMaterial).color.copy(line);
      });
      if (r.bounds) (r.bounds.material as LineBasicMaterial).color.copy(accent);
      r.render();
    };

    const size = () => {
      const w = Math.max(el.clientWidth, 1);
      const h = Math.max(el.clientHeight, 1);
      renderer.setSize(w, h, false);
      persp.aspect = w / h;
      persp.updateProjectionMatrix();
      fitOrtho();
      r.render();
    };
    const fitOrtho = () => {
      const w = Math.max(el.clientWidth, 1);
      const h = Math.max(el.clientHeight, 1);
      const half = Math.max(r.box.getSize(new Vector3()).length() * 0.6, 1);
      ortho.left = (-half * w) / h;
      ortho.right = (half * w) / h;
      ortho.top = half;
      ortho.bottom = -half;
      ortho.updateProjectionMatrix();
    };
    const observer = new ResizeObserver(size);
    observer.observe(el);
    const theme = new MutationObserver(() => r.recolor());
    theme.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    const scheme = window.matchMedia?.("(prefers-color-scheme: dark)");
    const onScheme = () => r.recolor();
    scheme?.addEventListener?.("change", onScheme);

    void (async () => {
      try {
        const { bytes, headers } = await requestBytes(url);
        const expected = sha256 ?? headers.get("X-Preview-Sha256") ?? undefined;
        const actual = expected ? await digest(bytes) : null;
        if (expected && actual && actual !== expected) throw new Error("The preview failed its checksum and was not shown.");
        const gltf = await new GLTFLoader().parseAsync(bytes, "");
        if (disposed) return;
        const group = new Group();
        let count = 0;
        gltf.scene.traverse((o) => {
          if (!(o instanceof Mesh)) return;
          const geometry = o.geometry as BufferGeometry;
          count += geometry.getAttribute("position").count / 3;
          group.add(new Mesh(geometry, new MeshStandardMaterial({ roughness: 0.75, metalness: 0.05, polygonOffset: true, polygonOffsetFactor: 1, polygonOffsetUnits: 1 })));
          group.add(new LineSegments(new EdgesGeometry(geometry, 30), new LineBasicMaterial()));
        });
        if (count === 0) throw new Error("The preview file holds no triangles.");
        r.model = group;
        scene.add(group);
        r.box.setFromObject(group);
        r.bounds = new Box3Helper(r.box);
        scene.add(r.bounds);
        const s = r.box.getSize(new Vector3());
        measured.current?.([s.x, s.y, s.z]);
        setTriangles(Math.round(count));
        fit();
        r.recolor();
        setState("ready");
      } catch (e) {
        if (disposed) return;
        setProblem(e instanceof Error ? e.message : "The preview could not be loaded.");
        setState("error");
      }
    })();

    function fit() {
      const size3 = r.box.getSize(new Vector3());
      const centre = r.box.getCenter(new Vector3());
      const radius = Math.max(size3.length() / 2, 1);
      const distance = radius / Math.sin((persp.fov * Math.PI) / 360);
      const dir = new Vector3(1, -1.15, 0.85).normalize();
      for (const cam of [persp, ortho]) {
        cam.position.copy(centre).addScaledVector(dir, distance);
        cam.zoom = 1;
        cam.lookAt(centre);
        cam.updateProjectionMatrix();
      }
      persp.near = distance / 100;
      persp.far = distance * 100;
      persp.updateProjectionMatrix();
      fitOrtho();
      controls.target.copy(centre);
      controls.update();
      r.render();
    }
    (r as Rig & { fit: () => void }).fit = fit;
    size();

    return () => {
      disposed = true;
      observer.disconnect();
      theme.disconnect();
      scheme?.removeEventListener?.("change", onScheme);
      controls.dispose();
      scene.traverse((o) => {
        if (o instanceof Mesh || o instanceof LineSegments) {
          o.geometry.dispose();
          (o.material as MeshStandardMaterial).dispose();
        }
      });
      renderer.dispose();
      canvas.remove();
      rig.current = null;
    };
  }, [url, sha256]);

  // ---- toggles ----
  useEffect(() => {
    const r = rig.current;
    if (!r) return;
    r.model?.traverse((o) => {
      if (o instanceof Mesh) (o.material as MeshStandardMaterial).wireframe = wire;
    });
    r.render();
  }, [wire, state]);
  useEffect(() => {
    const r = rig.current;
    if (!r) return;
    const next = ortho ? r.ortho : r.persp;
    if (next === r.camera) return;
    // keep the view direction and distance when the projection changes
    next.position.copy(r.camera.position);
    next.quaternion.copy(r.camera.quaternion);
    next.zoom = 1;
    next.updateProjectionMatrix();
    r.camera = next;
    r.controls.object = next;
    r.controls.update();
    r.render();
  }, [ortho, state]);
  useEffect(() => {
    const r = rig.current;
    if (r?.bounds) r.bounds.visible = dims;
    r?.render();
  }, [dims, state]);

  const fit = useCallback(() => (rig.current as (Rig & { fit?: () => void }) | null)?.fit?.(), []);
  const zoomBy = useCallback((factor: number) => {
    const r = rig.current;
    if (!r) return;
    if (r.camera === r.ortho) r.ortho.zoom = Math.min(Math.max(r.ortho.zoom / factor, 0.05), 200);
    else r.camera.position.sub(r.controls.target).multiplyScalar(factor).add(r.controls.target);
    r.camera.updateProjectionMatrix();
    r.controls.update();
    r.render();
  }, []);

  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "+" || e.key === "=") zoomBy(0.85);
    else if (e.key === "-" || e.key === "_") zoomBy(1 / 0.85);
    else if (e.key.toLowerCase() === "f") fit();
    else if (e.key.toLowerCase() === "w") setWire((v) => !v);
    else return;
    e.preventDefault();
  };

  const size = rig.current?.box.getSize(new Vector3());
  const dimText = (v: number | undefined) => (v === undefined ? "" : mm(v));
  return (
    <figure className="viewer" data-testid="viewer" data-state={state} data-camera={ortho ? "orthographic" : "perspective"} data-wireframe={String(wire)} data-dimensions={String(dims)} data-triangles={triangles} data-azimuth={azimuth}>
      <div className="viewer__toolbar" role="toolbar" aria-label="Viewer controls">
        <IconButton aria-label="Fit model to view" title="Fit (F)" onClick={fit} disabled={state !== "ready"}>
          <span aria-hidden="true">⤢</span>
        </IconButton>
        <button type="button" className="viewer__toggle" aria-pressed={wire} onClick={() => setWire((v) => !v)} disabled={state !== "ready"}>Wireframe</button>
        <button type="button" className="viewer__toggle" aria-pressed={ortho} onClick={() => setOrtho((v) => !v)} disabled={state !== "ready"}>
          {ortho ? "Orthographic" : "Perspective"}
        </button>
        <button type="button" className="viewer__toggle" aria-pressed={dims} onClick={() => setDims((v) => !v)} disabled={state !== "ready"}>Dimensions</button>
      </div>
      <div ref={host} className="viewer__stage" tabIndex={state === "ready" ? 0 : -1} role="group" aria-label={KEYS} onKeyDown={onKey}>
        {(["x", "y", "z"] as const).map((axis) => (
          <span key={axis} ref={(n) => { labels.current[axis] = n; }} className="viewer__dim mono" aria-hidden="true" data-axis={axis} hidden={!dims || state !== "ready"}>
            {dimText(size?.[axis])}
          </span>
        ))}
        {state === "loading" && <p className="viewer__note muted" role="status">Loading the preview…</p>}
        {state === "unsupported" && <p className="viewer__note muted" role="status">This browser cannot draw 3D here. The dimensions and checks below hold the same facts as text.</p>}
        {state === "error" && <p className="viewer__note viewer__note--bad" role="alert">{problem} The native file and the text results are unaffected.</p>}
      </div>
      <figcaption className="viewer__caption muted">{PREVIEW_LABEL}</figcaption>
    </figure>
  );
}

export default Viewer;
