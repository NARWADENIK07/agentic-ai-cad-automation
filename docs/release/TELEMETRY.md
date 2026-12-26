# Telemetry policy

**Default: off, and there is nothing to turn on.** CAD Studio sends no usage data, crash reports or analytics anywhere. The
only network calls it makes are the ones you configure: your model server (Ollama by default, local), cloud model providers
you enable yourself (`allow_external_data_transfer: false` in `configs/model_providers.yaml` refuses them until you change it, and each project must then allow it too),
Onshape if you add keys, and your own database.

If telemetry is ever added it must be: opt-in (off until a person enables it), documented here before it ships, free of
engineering content (no geometry, dimensions, file names, document names or prompts) and free of user text and personal data,
and removable without breaking anything. A test (`tests/unit/test_release_policy.py`) fails if a known analytics or error-
reporting package appears in any requirements file or in `apps/web/package.json`; adding one needs this file and that test
changed in the same commit, which makes it a visible decision.
