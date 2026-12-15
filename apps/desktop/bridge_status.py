"""Reads the local bridge's loopback status port (F19) and maps it to the shell's four states (F20).

Never raises: an unreachable port is ``offline``; a refused token or an unreadable answer is ``unknown``.
The token is sent as a bearer header and is never logged. Only loopback addresses are accepted.
"""

from __future__ import annotations

from datetime import UTC, datetime
from urllib.parse import urlsplit

import httpx

from apps.desktop.channel import BridgeStatus

LOOPBACK = frozenset({"127.0.0.1", "::1", "localhost"})
_STATE_MAP = {
    "connected": "online",
    "connecting": "connecting",
    "starting": "connecting",
    "offline": "offline",
    "stopped": "offline",
}


def read_bridge_status(
    url: str | None,
    token: str | None,
    *,
    transport: httpx.BaseTransport | None = None,
    timeout: float = 1.5,
) -> BridgeStatus:
    now = datetime.now(UTC).isoformat()
    if not url or not token or urlsplit(url).hostname not in LOOPBACK:
        return BridgeStatus(state="unknown", checked_at=now)
    try:
        with httpx.Client(
            timeout=timeout, transport=transport, follow_redirects=False
        ) as http:
            reply = http.get(url, headers={"Authorization": f"Bearer {token}"})
    except httpx.HTTPError:
        return BridgeStatus(state="offline", checked_at=now)
    if reply.status_code != 200:
        return BridgeStatus(state="unknown", checked_at=now)
    try:
        body = reply.json()
        state = _STATE_MAP.get(str(body.get("state")), "unknown")
        return BridgeStatus(
            state=state,
            adapter_id=_text(body.get("adapter_id")),
            cad_version=_text(body.get("cad_version")),
            device=_text(body.get("device_name") or body.get("device_id")),
            checked_at=now,
        )
    except (ValueError, AttributeError):
        return BridgeStatus(state="unknown", checked_at=now)


def _text(value: object) -> str | None:
    return str(value)[:80] if isinstance(value, str) and value else None
