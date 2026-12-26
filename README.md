# Agentic CAD Studio

![status: beta](https://img.shields.io/badge/status-beta-orange)
![version: 0.1.0-beta.1](https://img.shields.io/badge/version-0.1.0--beta.1-blue)
![tested on: Linux only](https://img.shields.io/badge/tested%20on-Linux%20only-lightgrey)

Describe a part in plain language and get a CAD model you approved first. The system extracts the requirements, asks
about missing values instead of guessing them, builds a CAD-neutral design description (CAD-IR), shows a plan, waits for
your approval, runs it in FreeCAD on a copy, checks the resulting geometry independently and saves a new revision. The
language model proposes; deterministic code executes and validates. No model output is run as code.

In this beta, new models from a chat request are limited to **mounting plates, boxes and cylinders**, plus changing one
length of an existing plan-built part. A passing geometry check is not a statement about engineering safety or
manufacturability.

**Status:** beta `0.1.0-beta.1` (milestone M7, reached with caveats). Read the
[known limitations](docs/user/KNOWN_LIMITATIONS.md) before relying on it.

## Quick start

```bash
git clone https://github.com/NARWADENIK07/agentic-ai-cad-automation.git
cd agentic-ai-cad-automation
```

### Docker Compose (server and web app)

Needs Docker with the Compose plugin. FreeCAD is inside the image.

```bash
cp .env.example .env
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # paste as CADSTUDIO_AUTH_SECRET in .env
docker compose up -d --build
```

Open <http://127.0.0.1:8000> and register the first account. The image ships FreeCAD 1.0.0, so **drawings are refused**
there.

### From source

Needs Python 3.11+ (tested on 3.14), FreeCAD 1.1 or newer (tested on 1.1.4) and Node 22.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cd apps/web && npm ci && npm run build && cd ../..
export CADSTUDIO_WEB_DIST=apps/web/dist FREECAD_CMD=/path/to/freecadcmd
python -m uvicorn backend.app.api:app --ws-max-size 1048576
```

### Desktop window

There is no installer. The desktop shell is a window around the web app and needs a running server. After the
from-source steps, with the server running, in a second terminal:

```bash
. .venv/bin/activate
python -m apps.desktop.main --server http://127.0.0.1:8000
```

It has only been run on an offscreen display on Linux.

### Language model

Chat needs one; the default is a local [Ollama](https://ollama.com) server (`configs/model_providers.yaml`, or
`docker compose --profile ollama up -d` and then `docker compose exec ollama ollama pull llama3.1:8b`). Saved workflows
and the [examples](examples/README.md) run without a model. Full steps: [Quick start guide](docs/user/QUICK_START.md).

## What works today

**FreeCAD (main CAD engine, tested on 1.1.4)**

- Sketches, pad, pocket, holes, fillets, chamfers, primitives, and changing a parameter.
- Independent validation and saved revisions; export to FCStd, STEP, IGES and STL; import from FCStd, STEP and IGES.
- Assemblies (fixed, revolute and slider joints) (FreeCAD 1.0 or newer) and 2D drawings (**1.1 or newer only**). Both are reachable
  through the CAD adapter, not from chat, the API or the web app.

**Application**

- Web app: chat with clarification and plan approval, 3D preview, projects, revisions with diff and rollback, jobs,
  audit log, saved workflows and batches.
- API with authentication and roles; SQLite by default.
- MCP server for Claude and other assistants: they propose parts, a person approves in the web app
  ([setup](docs/user/USER_GUIDE.md#let-claude-or-another-assistant-propose-parts)).

**Partial:** drawing-to-CAD (mounting plates only, with confirmation), engineering knowledge search and rule packs (API
only, extra packages), CAD bridge to another machine.

**Other CAD systems**

| System | State |
|---|---|
| Onshape | Adapter written, **tested only against a synthetic server**, never a live account. Limited operations; no holes, fillets or chamfers; STEP export only. |
| SOLIDWORKS | **Not built** (skipped: no licensed machine). |

Per-operation detail: [capability matrix](docs/CAPABILITY_MATRIX.md).

## Known limitations

The big ones:

- **No Windows or macOS verification.** Everything was run on Linux.
- **No run with a real language model on real prompts.** Tests use scripted answers; extraction quality is unmeasured.
- **No live Onshape account** has been used.
- **No external penetration test.**
- **CI covers only part of this.** It passes, but runs no FreeCAD, model, Onshape, web (Vitest, Playwright) or desktop
  screenshot tests, and drawing-intake and knowledge tests that need optional packages are skipped there.
- Joint validation checks that the selected faces meet, not the part's rotation about the face normal.

Full list: [user-facing limitations](docs/user/KNOWN_LIMITATIONS.md) ·
[security register](docs/plan/security/KNOWN_LIMITATIONS.md).

A [clean-container install test](docs/release/CLEAN_INSTALL_REPORT.md) of the Compose path passed on Linux.

## Architecture

A modular monolith: the web app and desktop shell talk only to a FastAPI backend; services run a LangGraph agent and
jobs; CAD systems sit behind adapters, and FreeCAD runs as a separate process that is never imported into the app.

- [Code map](docs/plan/CODEMAP.md): where everything lives
- [Master plan](docs/plan/00_MASTER_PLAN.md): goals and architecture rules
- [Contracts](docs/plan/CONTRACTS.md) and [decisions](docs/plan/DECISIONS.md)
- User docs: [user guide](docs/user/USER_GUIDE.md) · [troubleshooting](docs/user/TROUBLESHOOTING.md) ·
  [changelog](CHANGELOG.md)

## Development

The project is built one feature at a time with Claude Code. Start with [CLAUDE.md](CLAUDE.md) (project rules) and
[WORKFLOW.md](docs/plan/WORKFLOW.md); current state is in [PROGRESS.md](docs/plan/PROGRESS.md).

```bash
pip install -r requirements-dev.txt
python -m pytest -m "not integration and not ollama and not onshape"   # needs FreeCAD
python -m ruff check . && python -m ruff format --check .
```

## License

**No license has been chosen yet.** The repository has no `LICENSE` file.

## Author

Nikhil Narwade ([NARWADENIK07](https://github.com/NARWADENIK07))
