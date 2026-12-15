# Clean install report

Run on 2026-12-16 by `python scripts/clean_install_test.py` (F31). Result: **PASS**.

A throwaway Compose project (generated secret, free port, no repository mount) was built from the Dockerfile and removed afterwards.
This is a Linux container test. **Not run:** Windows, macOS, a machine without Docker, the desktop package, PostgreSQL and Ollama profiles, a model server (the chat flagship needs one).

## Facts

- FreeCAD package in the image: `FreeCAD package version: 1.0.0+dfsg-8+deb13u3`
- Image id and size (bytes): `sha256:752c6b7b1966420c67695d0f16b3b480c115041e29ca2d0a3a53973327f6eb06 2835365905`
- VERSION: `0.1.0-beta.1`
- Docker: `Docker version 29.10.2, build 57d3ebd`
- FreeCAD reported by the running container: `1.0.0`

## Checks

| Check | Result |
|---|---|
| Compose refuses to start without CADSTUDIO_AUTH_SECRET | pass |
| docker compose up -d --build | pass |
| API answers /api/v1/health | pass |
| web app is served at / | pass |
| a deep link returns the app shell | pass |
| container runs as a non-root user | pass |
| no host folder is mounted except the provider file | pass |
| flagship plate runs through the API in the container (examples/mounting_plate) | pass |
| /diagnostics reports the VERSION file | pass |
| example bracket passes on the image's FreeCAD 1.0.0 | pass |
| example two_part_assembly is refused cleanly on FreeCAD 1.0.0 (CAPABILITY_UNSUPPORTED) | pass |
| example drawing_roundtrip is refused cleanly on FreeCAD 1.0.0 (CAPABILITY_UNSUPPORTED) | pass |

## Commands

```text
docker compose -p cadci8ee294 config
docker compose -p cadci8ee294 --env-file /tmp/tmpwsv_fhnw/ci.env up -d --build
docker compose -p cadci8ee294 --env-file /tmp/tmpwsv_fhnw/ci.env exec -T api id -u
docker inspect cadci8ee294-api-1 --format {{json .Mounts}}
docker compose -p cadci8ee294 --env-file /tmp/tmpwsv_fhnw/ci.env exec -T api cat /etc/freecad-package-version
docker image inspect cadstudio-api:ci --format {{.Id}} {{.Size}}
docker --version
/home/dark-nik/Desktop/agentic-ai-cad-automation/.venv/bin/python examples/mounting_plate/run.py --base-url http://127.0.0.1:57747
/home/dark-nik/Desktop/agentic-ai-cad-automation/.venv/bin/python -c import httpx,sys;c=httpx.Client(base_url=sys.argv[1]);b={'email':'example@cadstudio.invalid','password':'example-password-change-me'};t=c.post('/api/v1/auth/login',json=b).json()['access_token'];print(c.get('/api/v1/diagnostics',headers={'Authorization':'Bearer '+t}).json()['version']) http://127.0.0.1:57747
docker compose -p cadci8ee294 --env-file /tmp/tmpwsv_fhnw/ci.env exec -T api python -c from scripts.doctor import check_freecad; print(check_freecad().get('version', ''))
docker compose -p cadci8ee294 --env-file /tmp/tmpwsv_fhnw/ci.env exec -T api python examples/bracket/run.py --workspace /data/workspace/examples_bracket
docker compose -p cadci8ee294 --env-file /tmp/tmpwsv_fhnw/ci.env exec -T api python examples/two_part_assembly/run.py --workspace /data/workspace/examples_two_part_assembly
docker compose -p cadci8ee294 --env-file /tmp/tmpwsv_fhnw/ci.env exec -T api python examples/drawing_roundtrip/run.py --workspace /data/workspace/examples_drawing_roundtrip
docker compose -p cadci8ee294 --env-file /tmp/tmpwsv_fhnw/ci.env down -v --remove-orphans
docker image rm -f cadstudio-api:ci
```
