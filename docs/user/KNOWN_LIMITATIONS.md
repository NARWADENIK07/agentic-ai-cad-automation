# Known limitations (beta 0.1.0-beta.1)

What does not work yet or has not been checked, in plain words. The security register with reasons is
[`docs/plan/security/KNOWN_LIMITATIONS.md`](../plan/security/KNOWN_LIMITATIONS.md) (L-01 to L-22).

## Not tested at all

- **Windows and macOS.** Everything was run on Linux. The desktop shell was run on a virtual (offscreen) display only.
- **A real language model against real prompts.** Tests use scripted model answers. The quality of extraction and planning with
  a real model is unmeasured, and a real model might follow instructions quoted in an upload (L-06).
- **Live Onshape.** The adapter was tested against a synthetic server. **SOLIDWORKS:** no adapter.
- **CI is not green.** Its first run (2026-12-16) passed the dependency audit and the clean install; the Python test job failed,
  and the cause is not yet known. **No external penetration test.**
- **PostgreSQL** beyond migrations; **Ollama** beyond one embedding test.

## Behaves differently from what you might expect

- **FreeCAD version.** Tested on 1.1.4. The container image has Debian's 1.0.0, where assemblies and drawings gave wrong results
  and are therefore **refused** (`CAPABILITY_UNSUPPORTED`). Other operations (plates, brackets, holes, fillets, import and
  export) passed on 1.0.0 in the examples.
- **Slider joints** keep one free axis along the face normal and do not hold a part on a face; place parts explicitly.
- **Degrees of freedom** are computed from joint types, not reported by FreeCAD.
- **Drawings:** fixed layout, no tolerances or GD&T, position dimensions exist in the drawing file only as text. Drawing
  read-back accuracy is measured on one synthetic drawing.
- **Imported geometry:** recognised holes and extrusions are guesses. Multi-solid STEP is one shape; IGES must close one shell.
- **Change requests:** one length per request.
- **Knowledge search, drawing OCR:** need optional packages that the container image does not include; knowledge search
  against the Compose Ollama service is not wired (the embedder address is fixed to localhost).

## Missing screens and flows

No web screen for drawings, knowledge, rule packs or CAD bridge pairing. No password reset, invitations, MFA or SSO. No
installer or auto-update; no code signing.

## Safety notes for a shared deployment

Registration is open by default (`CADSTUDIO_REGISTRATION=closed` to stop it). The server speaks plain HTTP: keep it on
loopback or put TLS in front. Rate limits and sessions are per process. Audit logs are append-only by convention, not
tamper-evident. Nothing is purged automatically: scratch documents, exports and uploads stay until you delete the volume.
