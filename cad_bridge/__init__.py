"""The local CAD bridge process (F19, ADR D-030, CONTRACTS C16).

Runs on the user's own computer, dials the backend outward over WSS and executes allowlisted, granted
commands through the normal adapter layer (C7). It opens no listener unless ``--status-port`` is given,
and then only on loopback with a token. Nothing in ``backend``, ``agent_core`` or ``llm_gateway`` imports this package.
"""

__version__ = "0.1.0"
