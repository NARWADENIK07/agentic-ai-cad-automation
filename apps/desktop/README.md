# CAD Studio desktop shell (F20)

A PySide6 window that hosts the built web app (`apps/web/dist`) in QtWebEngine and adds a tray icon, a status strip
(CAD bridge of this computer, and where the default model of the server runs), File > Open CAD file and "Reveal in folder". The interface is the web app; see ADR D-031.

## Run in development

```bash
pip install -r requirements.txt                    # includes PySide6 6.12.1
cd apps/web && npm ci && npm run build && cd ../..  # the shell serves apps/web/dist
python -m uvicorn backend.app.api:app --ws-max-size 1048576   # the API (separate process)
python -m apps.desktop.main [--server http://127.0.0.1:8000] [--devtools]
```

Settings: `~/.config/cadstudio-desktop/settings.json` (folder overridable with `CADSTUDIO_DESKTOP_HOME`):
`server_url`, `gateway_port` (default 47800), `bridge_status_url` + `bridge_status_token` (from
`python -m cad_bridge run --status-port N`), `downloads_dir`, `workspace_dir`. The file is written owner-only.

If port 47800 is busy the shell uses another port and says so: a different port is a different origin, so you sign in again.

## Tests

`python -m pytest tests/desktop` (offscreen; one test needs FreeCAD, marker `freecad`). `test_parity.py` compares the window with the
pictures in `apps/web/e2e/__desktop_parity__`. A normal run of `npx playwright test desktop-parity` does not change them. New
references are made on purpose, after the pictures were approved: `cd apps/web && CADSTUDIO_UPDATE_PARITY=1 npx playwright test desktop-parity`.

## What the status strip says

- **The bridge of this computer:** "CAD: FreeCAD 1.1.4 via bridge Office PC", or that it is connecting, not running, not set up, or not known.
  It says nothing about the CAD system of the server.
- **The default model of the server:** "request text goes to a model program on the server's computer" for an address on that computer
  (`is_loopback_url` in `llm_gateway/providers/ollama.py`), or "request text goes to a cloud model provider". A project can use another
  model; Settings, Model says which. Without an answer of the server the strip says that the chat shows the model after sign-in.
