/** Request views for the chat screenshots and states. Shapes follow the API (`docs/plan/CODEMAP.md`, "Agent graph"). */
import type { MockRequest } from "./support";

const param = (id: string, name: string, value: number, unit: string, source = "user", confirmed = true) => ({ id, name, value, unit, source, confirmed });
const step = (n: number, feature: string, operation: string, description: string, params: Record<string, unknown>) => ({
  step: n, feature_id: feature, operation, operation_id: `op_${n}`, description, translation: n === 0 ? "native" : "translated", params,
});

export const PLAN = {
  plan_id: "plan_1", request_id: "req_plan", intent: "create_mounting_plate", document_name: "mounting_plate", risk: "low",
  summary: "Create new part 'mounting_plate' in 3 steps.",
  parameters: [
    param("plate_length", "Plate length", 120, "mm"), param("plate_width", "Plate width", 80, "mm"), param("plate_thickness", "Plate thickness", 10, "mm", "extracted"),
    param("hole_diameter", "Hole diameter", 8, "mm"), param("hole_edge_offset", "Hole offset from the edges", 10, "mm", "derived"),
  ],
  steps: [
    step(0, "base_sketch", "create_sketch", "Sketch a 120 × 80 mm rectangle on the XY plane.", { sketch_id: "base_sketch", plane: "XY", plane_offset: { value: 0, unit: "mm" } }),
    step(1, "base_pad", "add_pad", "Pad sketch 'base_sketch' by 10 mm.", { feature_id: "base_pad", sketch_id: "base_sketch", length: { value: 10, unit: "mm" } }),
    step(2, "mount_holes", "add_hole", "Drill 4 holes of diameter 8 mm at (10, 10), (110, 10), (10, 70), (110, 70) mm.", { feature_id: "mount_holes", diameter: { value: 8, unit: "mm" }, positions: [1, 2, 3, 4] }),
  ],
  expectations: [
    { id: "exp_bbox_x", type: "bbox_x", expected: 120, unit: "mm", tolerance: 0.01 }, { id: "exp_bbox_y", type: "bbox_y", expected: 80, unit: "mm", tolerance: 0.01 },
    { id: "exp_hole_count", type: "hole_count", expected: 4, unit: null, tolerance: null },
  ],
  expected_outputs: ["A solid 120 × 80 × 10 mm with 4 holes."], assumptions: [] as string[], limitations: [] as string[],
};

const approval = (plan: typeof PLAN) => ({ plan, plan_hash: "hash_1", policy: { risk: plan.risk, approval_required: true, explicit_confirmation: false, reasons: [] } });
const T = "Create a mounting plate 120 × 80 × 10 mm with four 8 mm holes, equally spaced from the edges.";
const at = (n: number) => `2026-12-15T10:0${n}:00Z`;

export const ASKING: MockRequest = {
  id: "req_ask", conversation_id: "conv_ask", text: T, created_at: at(1),
  view: {
    status: "needs_clarification", awaiting: "clarification", job_status: "needs_clarification",
    questions: [
      { field: "hole_reference", question: "Hole positions are measured from what: the plate edges, the plate center or a plate corner?", choices: ["plate_edges", "plate_center", "plate_corner"] },
      { field: "hole_edge_offset", question: "How far from the plate edges should the hole centers be (a distance with a unit, e.g. 10 mm)?", choices: [] },
    ],
  },
};

export const PLANNED: MockRequest = {
  id: "req_plan", conversation_id: "conv_plan", text: T, created_at: at(2),
  view: { status: "awaiting_approval", awaiting: "approval", job_status: "approval_required", plan: PLAN, approval: approval(PLAN) },
};

const ASSUMED_PLAN = { ...PLAN, parameters: PLAN.parameters.map((p) => (p.id === "hole_edge_offset" ? { ...p, source: "default", confirmed: false } : p)), assumptions: ["Hole offset assumed to be 10 mm because you did not give one."] };
export const ASSUMED: MockRequest = {
  id: "req_assumed", conversation_id: "conv_assumed", text: T, created_at: at(3),
  view: { status: "awaiting_approval", awaiting: "approval", job_status: "approval_required", plan: ASSUMED_PLAN, approval: approval(ASSUMED_PLAN) },
};

export const DONE: MockRequest = {
  id: "req_done", conversation_id: "conv_done", text: T, created_at: at(4),
  view: {
    status: "completed", job_status: "completed", plan: PLAN,
    report: {
      outcome: "Completed and validated.", status: "completed", requested: T, plan: { plan_id: "plan_1", summary: PLAN.summary, steps: PLAN.steps.map((s) => s.description) },
      executed: PLAN.steps.map((s) => ({ step: s.step, operation: s.operation, operation_id: s.operation_id, attempt: 1 })), attempts: 3,
      validated: [{ source: "plan_expectations", status: "warn", checks: [
        { id: "exp_bbox_x", expected: 120, measured: 120, status: "pass" }, { id: "exp_bbox_y", expected: 80, measured: 80.004, status: "pass" },
        { id: "exp_hole_count", expected: 4, measured: 3, status: "fail" }, { id: "hole_1_center", expected: null, measured: null, status: "unmeasured" },
      ] }],
      revision: { revision_id: "rev_1", number: 3 }, limitations: ["STEP was not exported: this adapter does not report STEP export."], error: null, disclaimer: "",
    },
  },
};

export const FAILED: MockRequest = {
  id: "req_fail", conversation_id: "conv_fail", text: T, created_at: at(5),
  view: { status: "failed", job_status: "failed", error: { code: "EXECUTION_TIMEOUT", message: "FreeCAD did not respond within 60 s.", retryable: true, correlation_id: "cor_test0001" } },
};

const HIGH_PLAN = { ...PLAN, risk: "high", summary: "Overwrite part 'mounting_plate' with a new revision.", parameters: PLAN.parameters.slice(0, 3) };
export const HIGH: MockRequest = {
  id: "req_high", conversation_id: "conv_high", text: "Replace the mounting plate.", created_at: at(6),
  view: {
    status: "awaiting_approval", awaiting: "approval", job_status: "approval_required", plan: HIGH_PLAN,
    approval: { plan: HIGH_PLAN, plan_hash: "hash_h", policy: { risk: "high", approval_required: true, explicit_confirmation: true, reasons: ["The plan overwrites an existing document."] } },
  },
};

// F17: a finished request with a preview mesh, a native revision, a STEP file and the re-inspected feature tree.
const base = "/api/v1/projects/proj_1/requests/req_art/artifacts";
const art = (id: string, kind: string, format: string, extra: Record<string, unknown> = {}) => ({
  id, kind, format, sha256: `${id}0123456789abcdef`.padEnd(64, "0"), size_bytes: 2048, revision_id: "rev_3", download_url: `${base}/${id}/download`,
  preview_url: null, source_artifact_id: null, triangle_count: null, bounds_mm: null, units: null, up_axis: null, ...extra,
});
export const withPreview = (sha: string) => [
  art("art_native", "native_revision", "FCStd", { preview_url: `${base}/art_native/preview` }),
  art("art_step", "step", "STEP"),
  art("art_mesh", "preview_mesh", "GLB", { sha256: sha, size_bytes: 1516, preview_url: `${base}/art_mesh/preview`, source_artifact_id: "art_native", triangle_count: 12, bounds_mm: { min: [0, 0, 0], max: [120, 80, 10] }, units: "mm", up_axis: "Z" }),
];
export const ARTIFACTS: MockRequest = {
  id: "req_art", conversation_id: "conv_art", text: T, created_at: at(7),
  view: {
    ...DONE.view,
    report: {
      ...(DONE.view.report as Record<string, unknown>),
      validated: [{ source: "plan_expectations", status: "pass", checks: [
        { id: "exp_bbox_x", expected: 120, measured: 120, status: "pass" }, { id: "exp_bbox_y", expected: 80, measured: 80.004, status: "pass" },
        { id: "exp_bbox_z", expected: 10, measured: 10, status: "pass" }, { id: "exp_hole_count", expected: 4, measured: 4, status: "pass" },
      ] }],
      revision: { revision_id: "rev_3", number: 3 }, limitations: [],
      inspection: {
        body: { id: "Body", tip: "mount_holes", solid_count: 1, volume_mm3: 95000, bounding_box_mm: { min: [0, 0, 0], max: [120, 80, 10], size: [120, 80, 10] }, holes: [{ diameter_mm: 8, center_mm: [10, 10, 0], depth_mm: 10 }, { diameter_mm: 8, center_mm: [110, 10, 0], depth_mm: 10 }, { diameter_mm: 8, center_mm: [10, 70, 0], depth_mm: 10 }, { diameter_mm: 8, center_mm: [110, 70, 0], depth_mm: 10 }] },
        features: [
          { id: "base_sketch", type: "sketch", state: "valid", upstream: [], parameters: { plane: "XY" } },
          { id: "base_pad", type: "pad", state: "valid", upstream: ["base_sketch"], parameters: { length_mm: 10 } },
          { id: "mount_holes", type: "pocket", state: "valid", upstream: ["mount_holes_sketch", "base_pad"], parameters: { depth_mm: 10 } },
        ],
      },
    },
    artifacts: [],
  },
};
