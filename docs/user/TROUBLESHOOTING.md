# Troubleshooting

Start with the health check. It names the problem in most cases.

<!-- run: freecad -->
```bash
python scripts/doctor.py
```

Inside the Compose image: `docker compose exec api python scripts/doctor.py` (the `Git` line fails there by design).
Also available in the app, for admins and owners: Settings → Advanced, Server status.

## What to send when you ask for help

The `doctor` output, the version (`python -c "from common.version import app_version; print(app_version())"`), the error
`code` and `correlation_id` from the message, and the last lines of `docker compose logs api`. Do **not** send `.env`,
tokens, or your documents unless asked. Logs redact known secret shapes, not every possible one: look before you paste.

## doctor checks

| Check | If it fails |
|---|---|
| Application Python | Use Python 3.11 or newer (3.14 tested). |
| Git | Needed only for development. Ignore it in the container. |
| FreeCAD | Install FreeCAD 1.1+ and set `FREECAD_CMD` to `freecadcmd` (full path). The Snap build cannot read `/tmp`; keep workspaces under your home folder. |
| Output directory | The `output/` folder is not writable: fix permissions. |
| Package ... | `pip install -r requirements.txt` in the active environment. |
| Optional package ... | Only needed for knowledge search, drawing OCR or the vision path; `requirements-knowledge.txt`, `requirements-vision.txt`. |
| Optional service Ollama / PostgreSQL | Only needed for chat with a local model / a PostgreSQL database. |

## Errors you may see

| Code | Meaning and what to do |
|---|---|
| `AUTHENTICATION_REQUIRED` (401) | Sign in again; your session expired. |
| `PERMISSION_DENIED` (403) | Your role cannot do this. Ask an admin or owner. |
| `RATE_LIMITED` (429) | Too many sign-in attempts. Wait and retry. |
| `CLARIFICATION_REQUIRED` (422) | A dimension is missing. Answer the question; the system will not guess. |
| `PLAN_INVALID` / `CAD_IR_INVALID` (422) | The plan is inconsistent; edit it or ask again with the missing facts. |
| `APPROVAL_REQUIRED` (409) | Approve the plan first. A changed plan needs a new approval. |
| `CAPABILITY_UNSUPPORTED` (422) | This CAD adapter cannot do the operation. Read the reason: it usually says FreeCAD is too old (assemblies need 1.0, drawings 1.1). |
| `CAD_NOT_INSTALLED` (503) | FreeCAD was not found: set `FREECAD_CMD`, then `doctor`. |
| `CAD_VERSION_UNSUPPORTED` (503) | Install a supported FreeCAD. |
| `SESSION_UNAVAILABLE` (503) | The CAD session could not start; check `doctor` and the logs. |
| `CAD_PROCESS_FAILED` (500) | FreeCAD stopped or printed too much. Retry; if it repeats send the correlation id. |
| `EXECUTION_TIMEOUT` (504) | The step took too long and its result is not used. Try a simpler model or a smaller change. If the message says that FreeCAD may still be running, see [below](#freecad-may-still-be-running) first. |
| `GEOMETRY_VALIDATION_FAILED` / `VALIDATION_FAILED` (422) | The result did not match the plan. The report lists each check; nothing was saved as a revision. Common cause: a hole too close to an edge. |
| `DOCUMENT_NOT_FOUND` / `NOT_FOUND` (404) | Wrong id or no access. |
| `DOCUMENT_LOCKED` (423) | Another run is using it. Wait or cancel the job. |
| `CONFLICT` (409) | The name exists (documents are never overwritten) or the account exists. Choose another name. |
| `IMPORT_FAILED` (422) | The file could not be read as one closed solid. IGES with loose surfaces is not supported. |
| `EXPORT_FAILED` / `EXPORT_UNSUPPORTED` | The format is not possible for this document. |
| `LLM_UNAVAILABLE` (503) | The model server is not running or has no model. Start Ollama and pull the model named in `configs/model_providers.yaml`. |
| `LLM_OUTPUT_INVALID` (502) | The model answered in an unusable form after a repair attempt. Retry or use a larger model. |
| `INVALID_PARAMETERS` (422) | A value is missing, of the wrong type, or too large (uploads are limited to 50 MiB). |
| `INTERNAL_ERROR` (500) | A bug. Send the correlation id. |

## FreeCAD may still be running

After a stop or a step that took too long, you may see one of these messages:

> Stopped, but FreeCAD could not be closed and may still be running in the background. Nothing it still does will be used.

> FreeCAD did not finish in time and could not be closed. It may still be running in the background. Nothing it still does will be used.

The app tried to end FreeCAD and could not. What to do:

1. **Check whether FreeCAD is still running before you start again.** On Linux, `pgrep -af freecad_runtime.py` lists the FreeCAD processes
   that the app started; no output means that none is left. A FreeCAD window that you opened yourself is not in this list.
2. If one is listed, wait until it is gone.
3. **Start the studio from a normal terminal, not from VS Code.** With the Snap build of FreeCAD on Linux, AppArmor refused to let our test
   end FreeCAD when it ran from VS Code. From a normal terminal it worked in the one measurement we made; Windows is not tested.

The messages do not appear in every case, so make the same check when a step took very long
([known limitations](KNOWN_LIMITATIONS.md#stopping-freecad-and-speed)).

## Common problems

- **"The studio cannot build this shape yet"** or **"does not name a shape"** (`CAPABILITY_UNSUPPORTED`): the chat builds a rectangular plate with holes, a box or a plain cylinder. If your part is one of them, name it and leave out the quoted word, for example what the part is for.
- **Compose will not start, says a variable is missing:** set `CADSTUDIO_AUTH_SECRET` in `.env`.
- **Blank page at `http://127.0.0.1:8000`:** the image has no web build, or `CADSTUDIO_WEB_DIST` points at an empty folder. The server prints a message naming the variable at start.
- **Port in use:** set `CADSTUDIO_PORT` in `.env`.
- **Upgrade:** back up the `cadstudio_data` volume, then `docker compose up -d --build`. Migrations run at start and only go forward.
- **Chat says the model is unavailable:** see `LLM_UNAVAILABLE`. Workflows and examples work without a model.
- **The switch "Draw in my FreeCAD window" is missing:** the live view is off for this server. Set `CADSTUDIO_LIVE_HOME` (see the user guide, which says why it is off) and restart the server.
- **The switch is off and says "Start FreeCAD with the CAD Studio Live add-on":** start FreeCAD on the computer that runs the server and wait for "Ready" in the panel "CAD Studio Live". No panel: install the add-on. "Ready" but still off: `CADSTUDIO_LIVE_HOME` names another folder than the add-on uses (`~/CADStudioLive`).
- **The live view says that the add-on "is from another version of this app and must be reinstalled"** (`CAD_VERSION_UNSUPPORTED`): the app was
  updated and the add-on was not. Close FreeCAD, run `python scripts/install_freecad_addon.py`, and start FreeCAD again. Your parts are not affected.
- **"The document was changed during the run"** (`CONFLICT`): the part was edited in FreeCAD while it was being drawn. Nothing was saved as a revision. Send the request again.
- **A drawing or assembly is refused** (`CAPABILITY_UNSUPPORTED`): drawings need FreeCAD 1.1 or newer, assemblies 1.0.
