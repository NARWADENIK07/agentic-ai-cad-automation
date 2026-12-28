# Quick start

CAD Studio turns a request into a CAD model you approve first. Three ways to run it, easiest first. Beta `0.1.0-beta.1`:
read [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) before relying on it.

## 1. Docker Compose (server and web app)

You need Docker with the Compose plugin. FreeCAD is inside the image (Debian's package, version printed at build time).

<!-- no-run: needs Docker and builds an image; executed by scripts/clean_install_test.py -->
```bash
cp .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(48))"   # paste the output as CADSTUDIO_AUTH_SECRET in .env
docker compose up -d --build
```

Open <http://127.0.0.1:8000>, choose **Register**, create the first account, sign in. Expected: the chat screen. The
server listens on your own computer only; to reach it from elsewhere put TLS in front first and change `CADSTUDIO_BIND`.
If Compose says `CADSTUDIO_AUTH_SECRET` is missing, you skipped the second line.

Check it is healthy:

<!-- no-run: needs the running stack from the step above -->
```bash
docker compose ps                       # api: Up (healthy)
docker compose exec api python scripts/doctor.py
```

`doctor` shows `[FAIL] Git` inside the container. That is expected there (git is not installed); everything else should pass.

**Chat needs a language model.** The default is a local Ollama server. Start one with `docker compose --profile ollama up -d`,
then `docker compose exec ollama ollama pull llama3.1:8b`. Without a model the chat answers "model unavailable"; workflows,
imports and the examples below do not need one.

**Drawings need FreeCAD 1.1 or newer.** The image carries Debian's FreeCAD 1.0.0, so on the Compose image drawing
operations are refused (`CAPABILITY_UNSUPPORTED`, with the reason). Use the from-source path with FreeCAD 1.1 for them.
Assemblies work on the image.

## 2. Desktop app

The desktop shell (`apps/desktop`) is the same web interface in a window, with a tray icon and a CAD bridge status strip.
No installer is built in this beta: run it from source (path 3) with `python -m apps.desktop.main`. See
`apps/desktop/README.md`. Windows and a real display have not been tested.

## 3. From source (developer machine)

Needs Python 3.11+ (tested on 3.14), FreeCAD 1.1 or newer (tested on 1.1.4), and Node 22 for the web app.

<!-- no-run: installs packages and builds the web app -->
```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
cd apps/web && npm ci && npm run build && cd ../..
export CADSTUDIO_WEB_DIST=apps/web/dist FREECAD_CMD=/path/to/freecadcmd
python -m uvicorn backend.app.api:app --ws-max-size 1048576
```

Use a normal terminal for this, not the one inside VS Code. With the Snap build of FreeCAD, our test that ran from VS Code was not
allowed to end FreeCAD, and the studio may not be either ([known limitations](KNOWN_LIMITATIONS.md#stopping-freecad-and-speed)).

Then check the environment and run an example:

<!-- run: freecad -->
```bash
python scripts/doctor.py
python examples/bracket/run.py
```

Expected: `doctor` ends with every required check passing; the example prints `bracket: ok`.

## Your first model without a language model

The flagship mounting plate runs from a saved workflow, through the same approval and independent validation as the chat:

<!-- no-run: needs a running server (path 1 or 3) -->
```bash
python examples/mounting_plate/run.py --base-url http://127.0.0.1:8000
```

Expected: `mounting_plate: ok`. More in [`examples/`](../../examples/README.md). Next: [USER_GUIDE.md](USER_GUIDE.md).
