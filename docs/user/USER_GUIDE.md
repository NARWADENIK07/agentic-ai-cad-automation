# User guide

Beta `0.1.0-beta.1`. Each section says what works and what does not. "API only" means the server can do it but the web
app has no screen yet.

## How a request is handled

You describe a part in the chat. The assistant extracts the requirements and **asks for every missing dimension**; it never
makes one up. It then shows a **plan**: the operations, the parameters, and what will be checked. Nothing runs until you
approve that exact plan (a changed plan needs a new approval). After running, an independent measurement of the saved
document checks the result against the plan (bounding box, hole count and centres, volume). Success means those checks
passed, not that a program exited. Your source documents are never overwritten: work happens on copies and each result is
a new revision.

Uploaded files, PDFs and drawings are treated as data. A value read from a drawing is shown to you to confirm before it can
reach a plan.

## Chat and approval

Needs a model server (Ollama by default). Say what you want; answer the questions it asks; read the plan card; **Approve**,
**Edit** or **Reject**. **Stop** cancels a running job and kills the CAD process. Values the assistant assumed are marked
and must be ticked before you can approve.

## Projects, documents and revisions

Projects hold documents; every approved run adds a revision with its validation report and a preview. You can compare two
revisions (checks and file facts; parameter values are not stored per revision) and roll back. Roles: viewer (read),
engineer (create, approve plans), reviewer, admin, owner. Sign-in uses e-mail and password; there is no password reset or
invite flow yet (an owner adds members through the organization screen).

## Changing a parameter

Ask for a change to one length of an existing document. The system runs a dry run and shows an **impact report** (what
moved, what is lost, the volume change) before anything is saved. One length per request; angles, counts and added or deleted
features are not supported.

## Import and export

Export a revision as STEP, IGES, STL or FreeCAD. Import STEP or IGES: the result is geometry only; holes and extrusions are
recognised as guesses and labelled as such. Assemblies, colours and PMI are not exported.

## Assemblies and drawings (API and adapter)

Two-part assemblies with fixed, revolute and slider joints on planar faces, degrees of freedom computed from the joints, and
an interference check. Drawings: ISO sheet, front and top views, overall and hole dimensions, SVG and PDF export. Reading a
drawing back (PDF with a text layer, or an image with OCR) always asks you to confirm values and to state the sheet unit once.
No web screens yet; see `examples/two_part_assembly` and `examples/drawing_roundtrip`. Assemblies need FreeCAD 1.0 or newer
and drawings 1.1 or newer; older versions are refused.

## Knowledge and rule packs (API only)

Upload standards or notes (needs the optional packages in `requirements-knowledge.txt`; not in the container image) to get
"closest passages, may not be relevant" hints, and activate rule packs that add checks. Hints are never a confidence.

## Workflows and batches

Save a finished plan as a workflow with named parameters and run it with new values (Workflows page). A **batch** runs a
table of values, one FreeCAD process per row; a reviewer, admin or owner confirms it by typing the item count. A failed row
does not stop the others. **Download macro** exports a workflow as a FreeCAD script that FreeCAD (not the app) runs.

## CAD bridge

A small program on your own computer that lets the server drive the FreeCAD installed there. Pair it with
`python -m cad_bridge pair` and start it with `python -m cad_bridge run` (command line only; no pairing screen). Only the owner of the device can use it.

## Adapters

`freecad` is the main one. `onshape` exists but has only been tested against a synthetic server, supports `add_pad` natively
and not holes, fillets or chamfers; do not rely on it. There is no SOLIDWORKS adapter.
