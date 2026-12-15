# CAD Studio web app (F15)

React 19 + TypeScript (strict) + Vite. Needs Node 22 (`~/.local/node/bin` on this machine, see PROGRESS Environment facts).

```bash
cd apps/web
npm ci
npm run dev            # http://localhost:5173, proxies /api to http://127.0.0.1:8000
npm run build          # typecheck + production build into dist/
npm test               # Vitest (primitives, stores)
npm run e2e            # Playwright (builds, serves dist/; starts tests/e2e/web_backend.py: real API, MockAdapter, scripted model. Needs the repo .venv or PYTHON=...)
npm run e2e:update     # refresh screenshot baselines on purpose
npm run gen:api        # regenerate src/services/api-schema.ts from ../../docs/openapi.json
```

Against a real API (from the repo root, in another terminal):

```bash
CADSTUDIO_AUTH_MODE=required CADSTUDIO_AUTH_SECRET=<32+ random chars> CADSTUDIO_REGISTRATION=open \
  python -m uvicorn backend.app.api:app --port 8000
```

Set `CADSTUDIO_API_URL` to point the dev or preview proxy elsewhere. The API has no CORS, so always go through the proxy.
