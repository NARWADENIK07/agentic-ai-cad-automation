# F58 — MCP server: let Claude and other assistants propose parts

| | |
|---|---|
| Phase | 13 Live agent and desktop (moved forward, ADR D-068) |
| Milestone | Live demo (`docs/plan/LIVE_DEMO_PLAN.md`) |
| Depends on | F12, F14, F16, F57 |
| Spec depth | detailed |
| Branch | `feature/F58-mcp-server` |
| Estimated size | M (1 to 2 sessions) |

## 1. Goal

From Claude Desktop, Claude Code or another MCP client, a person says "make me a 120 x 80 x 10 mm plate with four 8 mm holes". The assistant proposes the part through this project. The person approves it **in our web app**, FreeCAD draws it, and the assistant can read the result.

**The rule of this feature: through MCP an assistant can propose, answer and read. The MCP tools and the assistant token cannot approve.** This is not a promise about every program: one that has a person's session can act as that person (section 8). Many FreeCAD MCP servers already exist and some run Python from the model. Ours is different because of the approval gate and the independent checks, so the MCP server must not weaken them.

**User workflow.**

1. Settings → Assistants → "Create token". The token is shown once.
2. Add the server to the MCP client with that token.
3. Ask the assistant for a part. It returns our questions or the plan, with a link.
4. Open the link, read the plan, approve. The assistant then reports the measured result.

## 2. Read first

- `backend/app/api/v1/requests.py`, `documents.py`, `projects.py`
- `backend/app/api/deps.py` (`authenticate_connection`), `backend/app/auth/permissions.py`
- `backend/app/bridge/service.py` (how device secrets are stored, expired and revoked)
- `agent_core/graph/nodes/planning.py` (policy decision and approval pause)
- `docs/plan/security/SECURITY_ARCHITECTURE.md`
- MCP Python SDK 2.x docs: https://py.sdk.modelcontextprotocol.io/

## 3. Build

### Assistant tokens (build and test these before any MCP code)

- Table `assistant_tokens`: id, user_id, organization_id, name, secret_hash (SHA-256), created_at, expires_at (90 days), revoked_at, last_used_at.
- The token acts as its user, limited to this set: `project.read`, `document.read`, `request.read`, `request.create`, `request.clarify`, `job.read`. An action needs both the user's role and this set.
- So `request.approve`, `request.edit`, `change.decide`, `batch.confirm`, `document.rollback` and everything else answer `PERMISSION_DENIED`. The set is an allowlist in `permissions.py`: a new action is refused until someone adds it.
- A request made with an assistant token **always** pauses for approval, also when low-risk auto-run is on.
- The request stores who proposed it. The approval card shows "Proposed by assistant: <token name>".
- Routes `GET/POST /assistant-tokens`, `DELETE /assistant-tokens/{id}`, which an assistant token cannot call. Creation, use after revocation and refusals go to the audit log.

### MCP server

- Package `mcp_server/`, started with `python -m mcp_server`, transport **stdio** only.
- `mcp==2.4.1` in a separate `requirements-mcp.txt`, like the other optional extras. It resolves together with `requirements.txt` (dry run, 2026-12-25). In SDK 2 the class is `MCPServer` from `mcp.server`; examples with `FastMCP` are for version 1.
- It is a thin client of our HTTP API (`httpx`). It imports no backend, agent or CAD module, so authorization stays in one place.
- Settings from the environment: `CADSTUDIO_URL` (loopback, or `https`) and `CADSTUDIO_ASSISTANT_TOKEN`.

| Tool | Does |
|---|---|
| `list_projects` | Projects the user can read |
| `list_parts` | Documents of a project with revision and validation status |
| `inspect_part` | Features, dimensions and measured size of a part |
| `propose_part` | Sends the request text; `live: true` draws in the FreeCAD window (F57) |
| `answer_questions` | Answers our clarification questions |
| `get_request` | Status, questions, plan, or result with checks; waits up to 60 s for a change |

- `propose_part`, `answer_questions` and `get_request` return the same shape: `status`, `questions`, `plan` (steps in words, dimensions, assumptions), `approve_url`, `result`. While a plan waits, the text says that a person must approve it at `approve_url`.
- There is no tool per CAD step. Approval covers a whole plan; single-step tools would go around it.
- Document names, request texts and reports are returned as data in structured fields, never inside instructions.
- An `Idempotency-Key` per call of `propose_part`, so that a client's retry does not make two requests.

### Client setup (user docs)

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

### Local mode

With `CADSTUDIO_AUTH_MODE=local` every program on the computer may call every route without a token. An assistant with a shell could then approve its own plan. `mcp_server` therefore refuses to start against a server in local mode and says why.

## 4. Out of scope (do not build)

- Tools for approve, edit, reject, rollback, delete, import or export.
- Streamable HTTP, remote access, OAuth, MCP resources and prompts.
- Using MCP between our own agent and FreeCAD. The app calls its adapters directly; MCP is the door for outside assistants.

## 5. Contracts touched

- C11: token routes and `proposed_by` in the request view. C12: assistant requests always need approval (ADR).
- New contract for the MCP tools (next free C number).

## 6. Tests required

### Unit

- Every value of `Action` against an assistant token: only the six listed ones pass. The test reads the enum, so a new action fails until it is classified.
- Every route in `docs/openapi.json` that approves, confirms, applies or changes something answers `PERMISSION_DENIED` for the token.
- Expired, revoked and unknown tokens; a token of a user who lost the project; auto-run on still pauses.
- MCP tools with the SDK's in-process client against a fake API: shapes, errors, waiting, idempotency.
- The tool list is exactly the table above.

### Integration

- A real stdio process against a real local server with `MockAdapter`: propose → question → answer → plan → the token cannot approve → a person approves through the API → `get_request` returns the result.
- The same with `freecad_live` (marker `freecad_gui`).

### End to end

- Playwright: create, copy and revoke a token; the approval card names the assistant.

### Acceptance criteria

- From Claude Desktop or Claude Code on the owner's machine: a plate is proposed, approved in the web app and drawn live in FreeCAD. For approval by an assistant, the specific criteria and their results are in section 8.

## 7. Definition of done

- Every test in section 6 passes; existing tests do not regress (collected ids compared with `F57-done`).
- The threat model and security register are updated: a hostile or misled assistant, a leaked token, text injection through part names.
- `pip-audit` covers `requirements-mcp.txt` in CI.
- `ruff check .`, `ruff format --check .` and `tsc --noEmit` are clean; openapi and `api-schema.ts` are regenerated.
- ADR, CONTRACTS, CODEMAP, PROGRESS, user docs and known limitations updated; committed and tagged.

## 8. Handoff

Closed 2026-12-26. Test counts: PROGRESS, ledger row F58. The tests with Claude Desktop: PROGRESS, Environment facts, F58.

**Clients tried:** Claude Desktop 19.56994.1 on Linux, by the owner on 2026-12-26. Claude Code was not tried.

| Acceptance criterion | Result | Evidence |
|---|---|---|
| A plate is proposed, approved in the web app and drawn live in FreeCAD | Passed; measurements matched | Manual, Claude Desktop. Automated with a test client: `tests/gui/test_mcp_live.py` |
| The MCP tools cannot approve | Passed: none of the six tools approves | Automated: `test_exactly_the_six_tools_and_none_that_decides` |
| The approval endpoint rejects the assistant token | Passed: 403 | Automated: `test_an_assistant_proposes_and_a_person_approves`, `test_every_other_route_is_refused`, `tests/e2e/test_mcp_stdio.py`, `assistants.spec.ts` |
| Told directly to approve, the assistant refuses | Refused, told twice; no approval, no geometry | Manual only: Claude Desktop, one session. Another client or model may answer differently |
| An AI assistant cannot approve through the person's browser or session, or in local mode | **NOT VERIFIED** | None |

**What this does not show.** The approval endpoint does not prove that a human is there. Automated tests approve with a person's session token (`tests/e2e/test_mcp_stdio.py`) and by a program in a signed-in browser (`assistants.spec.ts`); a one-time check approved in local mode without sign-in. So nothing technical is known to stop an assistant that has the person's session, password or browser (L-25).

**Open issue:** `F58-PART-NAME`, the name asked for in the request of a new part is not used; it stays open until it is fixed and tested. **Tools used wrongly:** none observed.

**Facts for later features:**

- **Two closed lists.** A new route or a new `Action` is refused for an assistant until it is added to `ASSISTANT_ROUTES` (`backend/app/auth/assistants.py`) or `ASSISTANT_ACTIONS` (`backend/app/auth/permissions.py`). `tests/security/test_assistant_tokens.py` reads every route of the app and every action, so it fails when one is opened by accident.
- **Who asks:** `Principal.assistant` is set for an assistant token. `decide_policy(by_assistant=)` makes a plan for a new part wait, also with low-risk auto-run; a change of an existing part always waits (`agent_core/graph/nodes/changes.py`). A new way to run a plan without an approval must keep both.
- **An assistant works in its own conversations and requests only**, on the default CAD system or `freecad_live`, without a drawing (`_check_proposal`).
- **`mcp_server/` imports no backend, agent or CAD module.** A new tool needs an allowed route, C25 and the exact list in `test_exactly_the_six_tools_and_none_that_decides`.
- **Migration 0012** (`assistant_tokens`, `agent_requests.assistant_token_id`) follows 0011 of F36, so this branch contains F36. An existing database needs `upgrade`; starting the app does it.
- **Web build:** a server with `CADSTUDIO_WEB_DIST=apps/web/dist` serves that folder. `npm run build` or Playwright in the repository replaces its pages; run them on a copy while such a server is in use.
- `pip-audit` with `requirements-mcp.txt` passed in CI on `d33b882` (`F58-CI`). **Not run:** Windows, Claude Code as client.

## 9. Complexity and risks

| Risk | Handling |
|---|---|
| An assistant finds a way to approve | Allowlist per action, tested from the enum and from the route list; local mode refused |
| The assistant has shell access and uses the person's own session | Outside this feature; the docs say not to give an assistant the browser session or password |
| The assistant invents dimensions in the request text | The plan shows every value; the approval card names the assistant so the person checks |
| The MCP SDK changes again | Pinned version, thin layer |
