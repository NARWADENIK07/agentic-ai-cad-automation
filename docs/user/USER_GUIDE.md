# User guide

Beta `0.1.0-beta.1`. Each section says what works and what does not. "API only" means the server can do it but the web
app has no screen yet.

## How a request is handled

You describe a part in the chat. The assistant extracts the requirements and **asks for every missing dimension**; it never
makes one up. It then shows a **plan**: the values, the steps in plain words, and what will be checked. Codes and ids are behind "Show details". Nothing runs until you
approve that exact plan (a changed plan needs a new approval). After running, an independent measurement of the saved
document checks the result against the plan (bounding box, hole count and centres, volume). Success means those checks
passed, not that a program exited. Your source documents are never overwritten: work happens on copies and each result is
a new revision.

Uploaded files, PDFs and drawings are treated as data. A value read from a drawing is shown to you to confirm before it can
reach a plan.

## Chat and approval

The chat can build three things: a rectangular plate with holes, a box and a plain cylinder. Name the one you want, in English.
Anything else (an L-shaped bracket, a tube, a sphere, a box with a slot or rounded edges) is refused with the word that ruled it out.

**Name of the part.** Say "named cover_a", "called cover_a", "name it cover_a" or "with the name cover_a". A name has letters, digits, `_` or
`-`. If the name is taken, not allowed, not clear or said in another way, the chat asks. Without a name the part is called `box`, `box_2` and so on.

Needs a model server (Ollama by default). Say what you want; answer the questions it asks; read the plan card; **Approve**,
**Edit** or **Reject**. **Stop** cancels a running job and tries to end the FreeCAD process. Nothing that FreeCAD still
does after that is used. Values the assistant assumed are marked and must be ticked before you can approve.

If FreeCAD could not be ended, the app may tell you so, but not in every case. Check that before you start again: see
[FreeCAD may still be running](TROUBLESHOOTING.md#freecad-may-still-be-running).

## Start from a drawing

You need a drawing with dimensions as a PDF, PNG or JPEG, up to 20 MiB. Reading needs the optional packages in
`requirements-vision.txt`. In the chat:

1. Choose **Attach**, then **Drawing (PDF, PNG or JPEG)**. The file is read while you wait; Send works when it is done.
2. Send the message. The drawing appears beside the values that were read from it.
3. If the sheet does not say its unit, choose millimetres or inches first.
4. Decide every value that waits: **Confirm**, **Edit** or **Reject**. There is no way to confirm all at once. Choose a value
   to see its place on the sheet; zoom in to read it.
5. Open **Other values read** to say what another value is, for example the plate width. A value you leave there is not used.
6. Choose **Continue**. What is still missing is asked, then you get the plan. Values from the sheet are labeled "Confirmed by
   you from the drawing".

The chat can build what it builds from text: a plate with holes, a box or a cylinder. Uploaded drawings are listed on the project page, where
an engineer or above can delete them. Parts that were made from a deleted drawing stay.

## Choose the model of a project

**Settings → Model** (admin and owner). Without a change, a project uses the server's default model, and only if it is local.

A cloud model needs all of this: you choose it by name; the person who runs the server allows cloud models in `configs/model_providers.yaml` and sets
the key there; you tick that the request text may be sent to the provider; you set a daily budget. The text of every request in
the project is sent, also from other members and connected assistants, with every name and value in it. The web app and the server do not send
answers to clarifying questions, earlier messages, CAD files, drawings, images, text read from drawings or passages from reference documents.
The command-line tool is different: see [known limitations](KNOWN_LIMITATIONS.md#cloud-models-where-the-three-switches-do-not-apply).

When the budget does not cover another call, requests stop with a message until 00:00 UTC. The app does not change to another
model by itself. Reviewers, admins and owners see calls, tokens and estimated cost under **Usage**. The provider's invoice counts.

## Let Claude or another assistant propose parts

An assistant that speaks MCP (Claude Desktop, Claude Code and others) can propose a part, answer questions and read the result.
**Its tools and its token cannot approve.** You read the plan in the web app and approve it there; the card says which assistant proposed it.

You need the project's source folder on the computer where the assistant runs, and a server where you sign in
(not `CADSTUDIO_AUTH_MODE=local`).

1. Install the extra packages: `.venv/bin/python -m pip install -r requirements-mcp.txt`
2. In the web app, **Settings → Assistants → Create token**. Copy it; it is shown once and works for 90 days.
3. Add the server to your assistant.

   Claude Desktop, in `claude_desktop_config.json`:

   ```json
   {
     "mcpServers": {
       "cad-studio": {
         "command": "/path/to/agentic-ai-cad-automation/.venv/bin/python",
         "args": ["-m", "mcp_server"],
         "env": {
           "PYTHONPATH": "/path/to/agentic-ai-cad-automation",
           "CADSTUDIO_URL": "http://127.0.0.1:8000",
           "CADSTUDIO_ASSISTANT_TOKEN": "paste the token here"
         }
       }
     }
   }
   ```

   Claude Code:

<!-- no-run: needs Claude Code and a token -->
```bash
claude mcp add cad-studio -e PYTHONPATH=/path/to/agentic-ai-cad-automation -e CADSTUDIO_URL=http://127.0.0.1:8000 \
  -e CADSTUDIO_ASSISTANT_TOKEN=paste-the-token-here -- /path/to/agentic-ai-cad-automation/.venv/bin/python -m mcp_server
```

   When the web app has another address than the API (for example `http://127.0.0.1:5173` during development), set
   `CADSTUDIO_WEB_URL` too, so that the links open the right page.
4. Ask: "Make me a 120 x 80 x 10 mm plate with four 8 mm holes, 10 mm from the edges." Open the link you get, read the plan and approve.
   "Draw it live" uses your FreeCAD window (next section).

**Check the dimensions in the plan.** The assistant writes the request text, so a wrong number there looks like your own.

**Do not give an assistant your password, your session or your signed-in browser.** The server checks the account, not that a human is
there. In our tests a script with a user's session and a program that controls a signed-in browser could approve. We did not test an AI
assistant doing this.

A token can be revoked at any time under Settings → Assistants. A plan that it proposed stays and still waits for an approval from a
signed-in account.

## Draw in your FreeCAD window

Watch an approved plan being drawn, step by step, in a FreeCAD window that is open on the computer that runs the server:
the sketch with its dimensions, then the solid, then the holes. FreeCAD on your screen only draws. The saved copy is measured by a
separate FreeCAD process and becomes a revision only when the checks pass, as always.

**Set it up once**

1. Close FreeCAD. Run `python scripts/install_freecad_addon.py`. It copies the add-on `CADStudioLive` into FreeCAD's `Mod` folder
   and changes nothing else there. Run it again after every update of the app: an add-on from
   another version is refused, and the switch in the chat says that it must be reinstalled.
2. Set `CADSTUDIO_LIVE_HOME` for the server to the add-on's folder, as a full path: normally `/home/<you>/CADStudioLive`. Then
   restart the server.

**Why it is off until you set this.** Everyone who may create requests on the server can then draw in the FreeCAD window of the person
at that computer. Also, another program that runs under your user account can read the file with the add-on's password and draw there. So
a running add-on alone is not enough: the person who runs the server has to decide it. Leave it off on a server that you share with people who should not do that.

**Use it**

1. Start FreeCAD. The panel "CAD Studio Live" says "Ready".
2. In the chat, turn on "Draw in my FreeCAD window" and send your request. When FreeCAD is closed the switch is off and says why.
3. Approve the plan. Nothing is drawn before that. Do not edit or close the new document until the panel says "Done": the run
   stops when you do, your edit stays, and nothing is saved as a revision.

Ctrl+Z in FreeCAD undoes one step at a time. That changes only your window, not the saved revision. "Pause between steps" in the panel sets
the speed (0 to 5000 ms). Assemblies and drawings run in the
background.

**Changes.** With the switch on, a change such as "Make the plate 12 mm thick" is checked and saved first and then shows on the same part
in the same tab. The tab says which version you see, for example "mounting_plate r0002". When you changed the part by hand (Ctrl+Z
counts too), are editing it or closed its tab, the app leaves your tab alone and opens the new version in a tab of its own. Your work by
hand is not read back into the project. Uploaded parts are never opened in the window.

**Earlier versions.** With the switch on, open the History tab of a result and choose "Open in FreeCAD" beside a version. It opens as a
copy in a tab of its own, for example "mounting_plate r0001", beside the present one. Nothing in the project changes, and what you
change in the copy is not read back.

 The last copy of each run stays in `CADStudioLive/documents`; delete old ones when you like.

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
an interference check. Drawings are described in the next section. Reading a
drawing back (PDF with a text layer, or an image with OCR) always asks you to confirm values and to state the sheet unit once.
No web screens for assemblies; for reading a drawing in the web app see "Start from a drawing". Examples: `examples/two_part_assembly` and `examples/drawing_roundtrip`. Assemblies need FreeCAD 1.0 or newer
and drawings 1.1 or newer; older versions are refused.

## Make a drawing

All paths start with `/api/v1/projects/{project}/documents`. Making and changing a drawing needs the engineer role or above.

1. `GET /{part}/drawing-options` measures the part and lists standards, sheets, scales and the views, sections and details
   the app proposes, each with its reason.
2. `POST /{part}/drawing-sheets` starts a job that saves a new document, by default `{part}_drw`. State the projection; there
   is no default. Nothing is saved when a check fails.
3. `GET /{drawing}/sheet` shows the views, the dimensions with their sources and the checks; `GET /{drawing}/sheet/preview.svg`
   is the picture. `stale` means that the part has changed since the drawing was made.
   On the web: open the part and choose "Create drawing" (engineer and above). Six steps; sections and details are proposed with their
   reason and are never added by themselves. A detail needs the radius of the enlarged area from you.
4. `PUT /{drawing}/layout` moves, hides or shows views and changes the scale, title fields or notes. It saves a new revision
   of the same part revision. A view you placed stays where you put it, also at a new scale; if it does not fit there, the
   change is refused and names the view. Send `null` as its position to let the app place it.
   On the web: open the drawing and choose "Edit drawing" (engineer and above). Drag a frame, use the arrow keys (5 mm, with Shift
   1 mm) or type x and y; on a narrow screen only the numbers. Your changes are listed before you apply them. If someone else
   saved first, your changes are kept and you can load the new revision.
   A frame with a dashed red line and `!` overlaps another view or is too close to the edge; such a position may be refused, and
   the message says which views to move. Nothing is moved for you. "Let the app place it" gives the view back to the app. A
   hidden view can be shown again. Positions are kept to 0.001 mm.
   Equal holes share one callout, such as `4× Ø8` (`4X Ø8` in ASME). A drawing made before this existed keeps its single
   dimensions until you change its layout; the answer then says so with `DIMENSIONS_REGROUPED`.
   Holes on side faces (drilled from the front, back, left or right) get no dimensions. They are listed as skipped, with the
   reason; on the web under "Not dimensioned". Dimension them yourself.
5. `POST /{drawing}/export` gives PDF, SVG, DXF or FCStd. Read the `warnings`: the DXF has no hole position dimensions, title
   block, center marks, view labels, section hatch, cutting-plane lines or detail circles. The PDF and SVG have them all. The FCStd is for further work in FreeCAD: the page that
   FreeCAD shows is not a readable drawing (dimensions cover each other, notes overlap). Use the PDF or SVG as the drawing.
   On the web: open the drawing, choose a format under "Export this drawing", read the warnings, then Download. Every role can export.

## Knowledge and rule packs

Open a project and choose **Knowledge**. Everyone can read there; an engineer or above can change it.

1. **Add documents:** PDF, Word, Markdown or text files, up to 20 MB each. A file is listed as "Indexing" until it can be searched. When it cannot be
   read, the page says why and keeps nothing. PDF and Word files need the optional packages in `requirements-knowledge.txt` (not in the container image).
2. **Show passages** shows the text as the app read it. **Search the documents** finds the closest passages; they may not be relevant.
3. **Ask in a chat,** for example "What do our shop rules say about burrs?". The passage behind each sentence is shown under it. **An answer can look relevant and still not answer your question, so read the passage.**
   When the documents do not answer the question, the chat says so. An answer never sets a dimension: type the value in your next request.

Answers are written only by a model on this computer. With a cloud model, your documents are not sent and you see the closest passages. Assistants
cannot ask about your documents.

**Rule packs** are YAML files with your own limits ([format](../rule_packs.md)). The measured result of a new part is checked against the active packs. A
pass means only that this check passed. Deactivate a pack to stop using it; to use it again, upload it with a higher version number.

## Workflows and batches

A step can also be a shell (the part is hollowed out; you always say whether the wall goes inward or outward), a pattern, a mirror, a boss, or a hole with a counterbore, a countersink or a thread. A hole for a thread is a
**tapping-drill hole, not a modeled thread**, see Known limitations. The drill values agree with FreeCAD's table, a Hartner
drill poster naming DIN 336 and AMESweb, and have not been checked against the ISO or DIN text. The checks at edges are
tolerance checks, not a manufacturing check: a wall of 0.02 mm passes and is not safe to make (see Known limitations).

Save a finished plan as a workflow with named parameters and run it with new values (Workflows page). A **batch** runs a
table of values, one FreeCAD process per row; a reviewer, admin or owner confirms it by typing the item count. A failed row
does not stop the others. **Download macro** exports a workflow as a FreeCAD script that FreeCAD (not the app) runs.

## CAD bridge

A small program on your own computer that lets the server drive the FreeCAD installed there. Pair it with
`python -m cad_bridge pair` and start it with `python -m cad_bridge run` (command line only; no pairing screen). Only the owner of the device can use it.

## Adapters

`freecad` is the main one. `freecad_live` draws in an open FreeCAD window (see "Draw in your FreeCAD window"). `onshape` exists but has only been tested against a synthetic server, supports `add_pad` natively
and not holes, fillets or chamfers; do not rely on it. There is no SOLIDWORKS adapter.
