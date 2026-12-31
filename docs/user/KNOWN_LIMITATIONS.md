# Known limitations (beta 0.1.0-beta.1)

What does not work yet or has not been checked, in plain words. The security register with reasons is
[`docs/plan/security/KNOWN_LIMITATIONS.md`](../plan/security/KNOWN_LIMITATIONS.md) (L-01 to L-26).

## Not tested at all

- **Windows and macOS.** Everything was run on Linux. The desktop shell was run on a virtual (offscreen) display only.
- **Cloud models.** They are built and tested against scripted servers, but none has been called. Only local models are measured
  (`docs/plan/reports/F36_model_eval.md`): with `llama3.1:8b`, about one request in seven gets a question that was not needed,
  and a real model might follow instructions quoted in an upload (L-06).
- **Live Onshape.** The adapter was tested against a synthetic server. **SOLIDWORKS:** no adapter.
- **CI covers only part of the tests.** It passes (since 2026-12-16), but runs no FreeCAD, `ollama` or Onshape tests, no
  web (Vitest, Playwright) or desktop screenshot tests, and skips tests that need `pypdf`, OpenCV, Pillow, `python-docx` or
  `chromadb`. **No external penetration test.**
- **PostgreSQL** beyond migrations; **Ollama** beyond one embedding test.

## Behaves differently from what you might expect

- **Names of parts** are read only from a few English phrases (user guide, "Name of the part"). With another naming word (name, title,
  label, call), for example "name the part cover_a", the chat asks for the name. Without any such word, or in another language, the part
  is numbered and nothing is said about a name. "A box named bracket" is refused, because the word "bracket" asks for another shape.
- **Numbers written directly against a letter or symbol** are not read from your text: of "30x50x20 mm" only the 30 is read, and nothing of
  "Ø50 mm". The chat asks for the missing values instead of guessing them. Write "30 x 50 x 20 mm", with spaces, or "diameter 50 mm".
- **FreeCAD version.** Tested on 1.1.4. The container image has Debian's 1.0.0: assemblies work there (checked with fixed,
  revolute and slider joints on box parts, and the assembly test suite), drawings gave wrong results and are **refused**
  (`CAPABILITY_UNSUPPORTED`). Plates, brackets, holes, fillets, import and export passed on 1.0.0 in the examples. Other
  1.0.x and 1.1.x builds were not run.
- **Joint validation** checks that the two selected faces meet and face each other. It does not check the rotation about
  the face normal.
- **Slider joints** keep one free axis along the face normal and do not hold a part on a face; place parts explicitly.
- **Degrees of freedom** are computed from joint types, not reported by FreeCAD.
- **Drawings:** one sheet per drawing, no tolerances or GD&T, at most 32 holes are dimensioned (16 in drawings made before that was raised; the rest are listed),
  holes on side faces have no dimensions (they are listed as skipped), the projection is stated as text and not as a symbol. Hole position dimensions exist in the drawing file only as text and are missing in the DXF, like the title block, center marks, view labels, section hatch, cutting-plane lines and detail circles. The DXF shows hidden edges as solid lines. A
  drawing does not follow its part: it is marked `stale` and you make a new one. Drawing read-back accuracy is measured on
  one synthetic drawing. The page that FreeCAD itself shows of an exported FCStd is not a readable drawing; use the PDF or SVG.
  **ASME drawings** use the sheets A4 to A0; the US sheets A to D are not offered. All dimensions are in millimetres, not inches.
  ASME was tested on real FreeCAD on A4 and A3 only.
  Drawings are **not verified on Windows**; they were tested on Linux with FreeCAD 1.1.4 only.
- **A round disc gets two sizes in a drawing, not one diameter.** Seen from above it shows a width and a height, for example 60 and 60 mm,
  instead of Ø60. The sizes are right. Drawings of round outlines are tested on Linux with FreeCAD 1.1.4 only; none was opened in the FreeCAD window.
- **STL export:** the check of the outer size cannot find a wrong size, because it compares the mesh with itself; the volume is checked. A mesh is a
  little smaller than a round part: 59.981 mm for a disc of 60 mm, 299.907 mm for one of 300 mm.
- **Drawings of parts with many rounded edges take longer:** measured on one Linux computer, a plate with 16 holes took 13.8 s with rounded outer
  edges and 6.0 s with sharp ones (section, detail and three files).
- **Collisions in assemblies are reported by shared volume.** An overlap counts when the parts share more than one ten-thousandth of the smaller
  part's volume, and more than 1 mm³. Two parts that overlap by only 0.01 mm can therefore be reported or not. Blocks of 60 x 40 x 20 mm share
  8 mm³ side by side or 24 mm³ one on the other; that is above their limit of 4.8 mm³ and is reported. A block of 10 x 10 x 10 mm on one of
  20 x 20 x 10 mm shares about 1 mm³ and is not reported. Before this version such small overlaps were never calculated, so an assembly can
  show a collision that it did not show before. Parts that only touch are not a collision.
- **Live view in the FreeCAD window:** parts made by the studio and changes of their sizes only, on the computer that runs the server, not from the container. Checked on Linux with
  the Snap build of FreeCAD 1.1.4 only; not on Windows. Off until the server has `CADSTUDIO_LIVE_HOME` set, because everyone
  who may create requests can then draw in that window. One plan at a time; others wait up to 30 s.
  The FreeCAD window can very rarely crash while the studio is drawing in it; the studio then reports the step as failed; restart FreeCAD and try again.
- **Holes behind each other:** a hole drilled through two flanges counts as two holes. A drawing gives the dimensions once and lists the other hole as skipped.
  A drawing made before this was corrected can be refused at export if it groups such a hole with others; make the drawing again.
- **Sketches on a face that the studio finds by a rule** (for example "the top face"): the rule must fit exactly one face. When a change makes it fit
  none or two, the change is refused and nothing is saved. A top face cut in two by a slot counts as two faces, so a rule for that face is refused. The chat does not make such parts,
  revolved parts or grooves yet; they come from CAD-IR 0.3 and the operations.
- **Threaded holes are tapping-drill holes.** A hole for a thread (M2 to M24, coarse) is a plain bore with the diameter of the tapping drill.
  The thread is only noted in the model; it is not modeled and has no helix. The drill values agree with
  FreeCAD's table, a Hartner drill poster naming DIN 336 and AMESweb, and **have not been checked against the ISO or DIN text**. Check the drill size yourself before you make the part.
- **Patterns and mirrored features** are strict: every copy must change the part exactly as the original does. A copy that misses the part, overlaps,
  hangs loose or would go through a thicker place is refused, and nothing is saved. Fillets, chamfers and patterns cannot be repeated. The number of
  copies and the angle cannot be changed afterwards. The chat does not make patterns, bosses, counterbores, countersinks or threads yet; they
  come from CAD-IR 0.3 and the operations. Drawings show no thread and no dimensions for counterbores and countersinks.
- **The checks at edges are tolerance checks, not a manufacturing check.** The studio refuses a hole with a counterbore, countersink or thread
  when it touches or crosses the edge of the part or the next hole. Any wall of more than 0.01 mm passes. A wall of 0.02 mm is
  therefore accepted, and it is **not safe to make**. Check the wall thickness for your material and process yourself.
- **Rounded and chamfered edges are chosen again after every change of a size**, by the rule that was used for them, for example "all upright
  edges". The studio refuses the change and saves nothing in these cases:
  - The rule now finds another number of edges, or none.
  - The rule finds the same number of edges, but in another place. Example: the top edges of a tower are chamfered, and the block beside it
    becomes higher than the tower. The chamfer would move to the block. The studio notices this only while FreeCAD still
    knows at least one of the old edges. If FreeCAD lost them all, the change **is accepted**, and the rounding or chamfer can then be in the
    wrong place. Look at the part after a change.
  - You chose other edges for the rounding or chamfer yourself in FreeCAD. The studio would undo your work.
  - The part was rounded before the studio saved the rule, and the change needs the edges to be chosen again.

  The way out is always the same: go back to the revision before the rounding, change the size there, and round again.
- **Edges by face or by loop** must be clear. You can round or chamfer all edges of one face, only its outline, or the rim of a round opening of a given
  diameter. If the rule fits no face or opening, or more than one, the studio refuses it and picks nothing. For several equal holes, give the
  number of rims in the request. If you later change the diameter of a hole whose rim was chosen by its diameter, the change is refused, because
  the rule no longer fits: go back to the revision before the rounding. The chat does not use these rules yet; they come from CAD-IR and
  the operations.
- **"Top edges" and "all edges of the top face" are two different rules.** The older rule (`face_normal`) takes all faces at the greatest height
  together and does not ask. It stays as it is, because saved plans use it. The new face rule (`face`) is the strict one: it must fit
  exactly one face. It is the better choice for new plans.
- **A shell as thick as the part: FreeCAD reports success and leaves a broken body.** Example: a block 60 x 40 x 20 mm, open at the top, with
  a wall of 20 mm. The studio does not rely on that report. It calculates the walls itself, measures the wall, the cavity and the outer size on the
  finished part, and refuses such a shell. Nothing is saved. If you make a shell directly in FreeCAD, check it yourself.
- **Shells** always need a direction. Inward keeps the outer size; outward makes the part bigger by the wall. Walls that would meet or overlap
  anywhere are refused, also when a hole is closer to a side than two walls. Room of more than about 0.01 mm passes; that is a tolerance check,
  **not a manufacturing check**. **Inner and outer corners stay sharp**;
  add roundings afterwards.
- **Not every shape can get a shell.** The studio can check flat faces, cylinders, cones without a tip and balls that are cut flat at both ends.
  **A ball with a round closed end cannot be shelled**, FreeCAD fails on it too. The studio refuses other shapes, for example a part whose top edges are already rounded. Add roundings after the shell. The chat does not make
  shells yet; they come from CAD-IR 0.3 and the operations.
- **A shell after a change:** the openings are found again by their rule. If the rule fits no face, more than one, or another face than before, the
  change is refused. Go back to the revision before the shell, change the size there, and add the shell again. The direction cannot be
  changed afterwards. If you changed the wall or the direction yourself in FreeCAD, the studio refuses further changes of sizes, because it would
  build on a part that it did not make.
- **Very small roundings and chamfers are refused.** One that removes less than 0.01 % of the volume of the part is refused with "removed no
  material". Example: 1 mm on the upright edges of a small pad on a large disc.
- **The inside corners of a pocket cannot be rounded.** That adds material, and the studio expects a rounding to remove some, so it is refused with
  the same words. Draw the pocket with rounded corners instead (a rounded rectangle; from CAD-IR 0.3 and the operations).
- **Sizes that you linked yourself in FreeCAD** (with an expression): when a change would also move a linked size, the studio refuses it and names
  the size. Change such a part in FreeCAD, or remove the link.
- **A later feature can cover an earlier one.** Example: a part has a round boss, and a step was added after it. If you make the step
  bigger, it can grow over the boss and swallow a part of it. The studio does not notice this and does not refuse the change.
  The same can happen to a hole. Look at the part after such a change.
- **A cut can become a closed cavity.** A sketch at a fixed distance, or on a datum plane at a fixed distance, does not follow when the part
  grows. Example: a shaft gets a larger radius, the keyway stays at the old one and ends up inside the shaft, with no opening. Every
  geometric check still passes, so the change is not refused. You get a warning in the plan and again on the result card. Look at the
  part, and change the distance of the plane too.
- **Imported geometry:** recognised holes and extrusions are guesses. Multi-solid STEP is one shape; IGES must close one shell.
- **Change requests:** several lengths fit in one request ("length 120 mm, width 80 mm, height 40 mm"): one plan, one approval,
  one revision, and nothing is saved when one of them fails. Plain size words work on boxes and plates the studio made; for other
  parts use the parameter's full name. Give the new value, not a difference ("by 20 mm"). Check the document and the old and new
  values in the plan before you approve. When every size is already there, the app says so and saves nothing; for
  sizes it cannot measure on the part (a fillet radius, a hole position) it still makes a plan. The result is measured: a part that does not have the size you asked for is refused. When
  a plate gets thicker or thinner, the holes and cuts on its top face follow and keep their depth; the plan warns when a hole goes
  through after the change and did not before, or the other way round. Cuts that start at another height do not follow; the plan
  warns about them. A change shows in the FreeCAD window only when the switch was on for that request.
- **Reading a drawing:** only page 1 is read. Roles are guessed for the length and one hole diameter; you say what the other
  values are. A lost diameter sign can turn `Ø6.00` into a plain `6.00`, so compare every value with the sheet. A reading that has
  started cannot be interrupted; it ends first and is then thrown away. Not verified on Windows.
- **An answer from your documents can be true and still not answer your question.** The app finds a sentence on the same subject and shows it. Two examples
  from our last test: asked "what is done with plates that fail the incoming inspection", it said that thin plates are rejected, not what happens to them
  afterwards. Asked "who empties the cabinet filter", it said that the filter is emptied every Monday, not who does it (with one of the two search methods).
  In that test the app wrongly answered 2 of 10 such questions with offline search and 1 of 10 with the default search; the goal was at most 1 of 10 with
  each, so **the goal was not met**. Read the passage under the sentence.
- **Answers from documents:** written only by a model on this computer; with a cloud model you see the closest passages. The app checks that every sentence
  cites a passage and that its numbers stand there, not that the passage really says the sentence. The same model then looks once more whether the answer gives what you asked; it can be wrong, and it can hold back a good answer. A question with "how many" or "in millimetres" gets "not found" when the answer states no number. Open the passage before you use a value. Search can miss
  the right passage. A question about a CAD part, for example "what is the size of the bracket?", is looked up in the documents too and gets "not found". So does an everyday question, for example about the weather, when the project has documents.
  Every question stands alone; earlier ones are not remembered.
- **Knowledge search, drawing OCR:** need optional packages that the container image does not include; knowledge search
  against the Compose Ollama service is not wired (the embedder address is fixed to localhost).

## Stopping FreeCAD, and speed

- **Stopping may not end FreeCAD.** When you choose **Stop**, or a step takes too long, the app tries to end the FreeCAD process it started.
  On Linux with the Snap build of FreeCAD 1.1.4 this depends on where the studio was started. From a normal terminal it worked in the
  one measurement we made. When our test ran from VS Code, AppArmor (a security part of Linux) refused it. So **start the studio, and the tests of a
  release, from a normal terminal, not from VS Code.** One measurement does not show that it always works. Ending FreeCAD after a
  time limit was not measured this way, and nothing was tested on Windows.
- **What you see when FreeCAD could not be ended** is one of these two messages:

  > Stopped, but FreeCAD could not be closed and may still be running in the background. Nothing it still does will be used.

  > FreeCAD did not finish in time and could not be closed. It may still be running in the background. Nothing it still does will be used.

  Check whether FreeCAD is still running before you start again ([how](TROUBLESHOOTING.md#freecad-may-still-be-running)). The message only
  tells you; it does not end FreeCAD.
- **The message does not appear every time.** When a step takes too long and then succeeds on the second try, you are not told, even if the first
  FreeCAD process is still running. With FreeCAD behind the CAD bridge you will rarely see it: after a stop the server waits 5 seconds for the
  bridge, and a refused attempt to end FreeCAD takes about that long.
- **Only some steps share one FreeCAD process.** These are steps in a row that build a part (sketch, pad, pocket, hole, fillet, chamfer, change of a size)
  or a drawing, and write a document. Exports, inspections, primitives (a box or a cylinder made in one step, for example) and assemblies still
  start FreeCAD for each call. Onshape and the CAD bridge do not share a process at all, so they are not faster.
- **How much faster, measured on one Linux computer only,** against one FreeCAD start for each step: our test drawing 5.55 times, and a plate in three steps
  2.82 times. Other parts and computers will differ; Windows was not measured. The app keeps the document open between
  steps. That matters: when a changed copy of the program opened the document again for each step, the same drawing was only 2.64 times
  faster. The app does not work that way. Numbers and method: [`F37_runtime.md`](../plan/reports/F37_runtime.md).
- **Not built:** a second way to stop FreeCAD, through a file that it looks for between steps. It is deferred.

## Missing screens and flows

No web screen for CAD bridge pairing. No password reset, invitations, MFA or SSO. No
installer or auto-update; no code signing.

## Safety notes for a shared deployment

Registration is open by default (`CADSTUDIO_REGISTRATION=closed` to stop it). The server speaks plain HTTP: keep it on
loopback or put TLS in front. Rate limits and sessions are per process. Audit logs are append-only by convention, not
tamper-evident. Nothing is purged automatically: scratch documents, exports and uploads stay until you delete the volume.

## Assistants (MCP)

- The server checks that a signed-in account with the right role approves, not that a human is there. In our tests a script with a
  user's session and a program that controls a signed-in browser could approve. We did not test an AI assistant doing this. Do not give
  one your password, session or signed-in browser.
- In local mode a program on the same computer can approve without signing in. Assistant tokens are refused there.
- A token reads every project of its organization that you can read, until it is revoked or 90 days old. The number of its proposals is
  not limited, and they use the project's model budget.
- It proposes from text only: no drawings, no files, no follow-up in a conversation of yours. To change a part, it names the part.
- The MCP server runs on the assistant's computer from the source folder; there is no remote (HTTP) version and no installer.
- A name that you ask for is not used yet, in the chat either: a new part is called `box`, `cylinder` or `mounting_plate`, with a number
  when that name is taken. The plan shows the name.
- Tested on Linux with Claude Desktop 19.56994.1 (one plate drawn live; told to approve a design itself, it refused) and with the MCP
  Python SDK's own client. Other clients, Claude Code included, were not tried. Not verified on Windows.

## Cloud models: where the three switches do not apply

In the app, text goes to a cloud model only when the server allows it, the project has agreed and named the model, and a daily
budget is set. Three things are outside of this rule:

- **The command-line agent** (`python -m agent_core.cli`) checks the server setting only. It knows no project, so it asks for no
  consent and keeps no budget. **With `--drawing FILE --vision` it sends the image of the drawing and the text read from it** to the chosen
  model, also to a cloud model when the server file allows cloud models and images (`vision: true`). From the web app, the server
  and connected assistants no way to reach it was found; this was a one-time check, not a kept test.
- **The measuring tool** (`python -m agent_core.eval`) has its own switch, `--allow-external`. It sends only its made-up test texts.
- **A local Ollama that forwards to a cloud model counts as local.** The app sees an address on this computer and cannot see
  where the text goes next. Do not choose Ollama's cloud models if the text must stay here.
