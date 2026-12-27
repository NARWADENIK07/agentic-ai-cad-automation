# Agentic CAD Studio

![status: beta](https://img.shields.io/badge/status-beta-orange)
![version: 0.1.0-beta.1](https://img.shields.io/badge/version-0.1.0--beta.1-blue)
![tested on: Linux only](https://img.shields.io/badge/tested%20on-Linux%20only-lightgrey)

Describe a part in plain words. The studio asks about what is missing, shows you a plan, and builds the part in FreeCAD
after you approve it.

1. **You write** what you need. A language model reads the text; it runs on your own computer by default.
2. **The studio asks** when a dimension is missing. It does not guess.
3. **You approve** the plan. Unless you change that setting, nothing is built before.
4. **FreeCAD builds** the part on a copy. If you like, you watch it in your own FreeCAD window.
5. **The result is measured** and saved as a new version. Older versions stay.

The model only proposes. Fixed, tested code does the CAD work, and nothing that the model writes is run as code.

## Demo

https://github.com/user-attachments/assets/79f4072f-b400-4e32-bdec-f9598e90c0a3

67 seconds, recorded on Linux with FreeCAD 1.1.4 and the local model `llama3.1:8b`. FreeCAD is on the left, the studio on the
right. The recording starts just after this request was sent:

> Make a mounting plate named demo_plate, 120 mm long and 80 mm wide, with four 8 mm holes 10 mm from the edges.

| What happens | What it shows |
|---|---|
| The studio asks for the thickness, and for another name because `demo_plate` already exists | It asks instead of guessing |
| The plan is approved, and FreeCAD draws the sketch, the plate and the holes | Nothing is built without approval |
| 16 of 16 checks pass | The saved part is measured |
| "make it 12 mm thick" gives version 2 in the same FreeCAD tab | A change is a new version |
| Version 1 opens beside it from the History tab | Nothing is overwritten |
| "Design an L-shaped bracket 100 mm long" is refused, in the last two seconds | It says what it cannot build |

## What you can build from chat

- **Rectangular plates with holes, boxes and plain cylinders**, in millimetres, centimetres, metres or inches.
- **Changes of size** on parts that the studio made, also several sizes in one request.

Every other shape is refused with a reason. A passing check says that the geometry is as requested. It says nothing about
strength, safety or whether the part can be manufactured. Plates and boxes are measured again from the saved file; for a cylinder
the studio relies on the report of the step that made it, and the result says so.

## How to run it

```bash
git clone https://github.com/NARWADENIK07/agentic-ai-cad-automation.git
cd agentic-ai-cad-automation
```

### With Docker (server and web app)

Needs Docker with the Compose plugin. FreeCAD is inside the image.

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as CADSTUDIO_AUTH_SECRET in .env
docker compose --profile ollama up -d --build
docker compose exec ollama ollama pull llama3.1:8b
```

Open <http://127.0.0.1:8000> and register the first account. The image has FreeCAD 1.0.0, so **drawings are refused** there, and
it cannot draw in a FreeCAD window on your screen. If Ollama already runs on your computer, its port 11434 is taken: stop it first.

### From source

Needs Python 3.11 or newer (tested on 3.14), FreeCAD 1.1 or newer (tested on 1.1.4), Node 22, and
[Ollama](https://ollama.com) with `llama3.1:8b`.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cd apps/web && npm ci && npm run build && cd ../..
export CADSTUDIO_WEB_DIST=apps/web/dist FREECAD_CMD=/path/to/freecadcmd
python -m uvicorn backend.app.api:app --ws-max-size 1048576
```

### Watch it in your FreeCAD window, as in the demo

From source only. Close FreeCAD, install the add-on, and start the server with one more setting:

```bash
python scripts/install_freecad_addon.py
export CADSTUDIO_LIVE_HOME=$HOME/CADStudioLive
```

Then start FreeCAD and turn on "Draw in my FreeCAD window" in the chat. The
[user guide](docs/user/USER_GUIDE.md#draw-in-your-freecad-window) says why this is off by default.

More: [quick start](docs/user/QUICK_START.md) · [user guide](docs/user/USER_GUIDE.md) ·
[troubleshooting](docs/user/TROUBLESHOOTING.md) · [examples that need no language model](examples/README.md)

## What else is in it

- **Web app:** projects, versions with comparison and rollback, 3D preview, saved workflows and batches, an audit log.
- **2D drawings** of a part, with dimensions, sections and details; export to PDF, SVG and DXF. Needs FreeCAD 1.1.
- **Files:** import of FCStd, STEP and IGES; export to FCStd, STEP, IGES and STL.
- **Claude and other MCP assistants** can propose a part. A person approves it in the web app; the assistant's tools and token
  cannot ([setup and limits](docs/user/USER_GUIDE.md#let-claude-or-another-assistant-propose-parts)).
- **API** with sign-in and roles.

**Partial:** assemblies (API and adapter only, no screen), reading a drawing back into CAD (mounting plates only, you confirm the
values), knowledge search with cited answers and rule packs (extra packages), a bridge to CAD on another machine. An Onshape adapter
exists but was only tested against a simulated server. There is no SOLIDWORKS adapter. Details:
[capability matrix](docs/CAPABILITY_MATRIX.md).

## What is verified, and what is not

**Verified on Linux** with FreeCAD 1.1.4, state of 2026-12-27:

| Check | Result |
|---|---|
| Python tests without FreeCAD | 3641 passed |
| Tests on real FreeCAD | 315 passed, 1 skipped (full run of 2026-12-26; the parts for chat and changes again on 2026-12-27) |
| Web tests, in a browser and with accessibility checks | 204 and 129 passed |
| Local model `llama3.1:8b`, three runs | 42 of 50 new test requests and 19 to 20 of 22 older ones handled as expected; no invented dimension ([report](docs/plan/reports/F36_model_eval.md)) |
| Installing from a clean container, without a language model | passed ([report](docs/release/CLEAN_INSTALL_REPORT.md)) |

Most of the model's misses are questions that were not needed. The test requests are our own, so other wordings can do better
or worse.

**Not verified:**

- **Windows and macOS.** Nothing has been run there.
- **Cloud models.** They can be configured, but none has been called.
- **Chat with a model inside Docker.** The real-model tests and the demo ran from source.
- **Onshape with a real account.**
- **Security by an outside tester.**
- **PostgreSQL** beyond its migrations. SQLite is the default.

CI runs the Python tests without FreeCAD, a dependency audit and a clean install. It does not run FreeCAD, a language model or the
web tests; those are run by hand before a merge when the change touches them.

All known limits: [for users](docs/user/KNOWN_LIMITATIONS.md) · [security](docs/plan/security/KNOWN_LIMITATIONS.md)

## Architecture

The web app and the desktop window talk only to a FastAPI backend. It runs a LangGraph agent and background jobs. CAD systems sit
behind adapters, and FreeCAD runs as a separate process that is never imported into the app.

- [Code map](docs/plan/CODEMAP.md): where everything lives
- [Master plan](docs/plan/00_MASTER_PLAN.md): goals and rules
- [Contracts](docs/plan/CONTRACTS.md) and [decisions](docs/plan/DECISIONS.md)
- [Changelog](CHANGELOG.md)

## Development

The project is built one feature at a time with Claude Code. Start with [CLAUDE.md](CLAUDE.md) (project rules) and
[WORKFLOW.md](docs/plan/WORKFLOW.md); the current state is in [PROGRESS.md](docs/plan/PROGRESS.md).

```bash
pip install -r requirements-dev.txt
python -m pytest -m "not freecad and not integration and not ollama and not onshape and not cloudllm"
python -m ruff check . && python -m ruff format --check .
```

With FreeCAD installed: `python -m pytest -m freecad`.

## License

**No license has been chosen yet.** The repository has no `LICENSE` file.

## Author

Nikhil Narwade ([NARWADENIK07](https://github.com/NARWADENIK07))
