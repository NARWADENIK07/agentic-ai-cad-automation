"""A synthetic Onshape server for tests (F28). NOT a recording of the real service.

It is written from the public Onshape API documentation (checked 2026-12-15) and answers with the
documented response shapes. Where the docs show nothing (element listing, mass-properties units,
the failed ``featureStatus`` value, rectangle entities) it answers with the shape the adapter
assumes, so a passing test proves the adapter's own logic and request building, never that real
Onshape accepts the requests. Only a live run (``-m onshape``) can show that.

It checks every request is signed with the documented scheme and keeps requests in ``.requests``.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
from typing import Any
from urllib.parse import urlsplit

import httpx

ACCESS = "test-access-key"
SECRET = "test-secret-key-never-real"
STEP_TEXT = b"ISO-10303-21;\nHEADER;\nFILE_DESCRIPTION(('synthetic'),'2;1');\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"


class FakeOnshape:
    def __init__(self) -> None:
        self.requests: list[tuple[str, str]] = []  # (method, path)
        self.bodies: list[Any] = []
        self.documents: dict[str, dict[str, Any]] = {}
        self.rate_limit_next = 0  # answer 429 this many times
        self.retry_after = "0"
        self.status_for_next: int | None = None
        self.fail_feature: str | None = (
            None  # a feature name that regenerates with ERROR
        )
        self.translation_polls_before_done = 1
        self.step_bytes = STEP_TEXT
        self.timeout_next = False
        self._n = 0
        self._translations: dict[str, int] = {}

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def _id(self) -> str:
        self._n += 1
        return f"{self._n:024x}"

    # --------------------------------------------------------------- auth
    @staticmethod
    def _check_signature(request: httpx.Request) -> None:
        h = request.headers
        auth = h["authorization"]
        assert auth.startswith(f"On {ACCESS}:HmacSHA256:"), "signature scheme"
        assert len(h["on-nonce"]) >= 16 and h["on-nonce"].isalnum()
        parts = urlsplit(str(request.url))
        text = f"{request.method}\n{h['on-nonce']}\n{h['date']}\n{h['content-type']}\n{parts.path}\n{parts.query}\n".lower()
        expect = base64.b64encode(
            hmac.new(SECRET.encode(), text.encode(), hashlib.sha256).digest()
        ).decode()
        assert auth.rsplit(":", 1)[1] == expect, "signature mismatch"

    # ------------------------------------------------------------ routing
    def handle(self, request: httpx.Request) -> httpx.Response:
        if self.timeout_next:
            self.timeout_next = False
            raise httpx.ReadTimeout("synthetic timeout", request=request)
        self._check_signature(request)
        path = request.url.path
        self.requests.append((request.method, path))
        self.bodies.append(json.loads(request.content) if request.content else None)
        if self.rate_limit_next > 0:
            self.rate_limit_next -= 1
            return httpx.Response(429, headers={"Retry-After": self.retry_after})
        if self.status_for_next is not None:
            status, self.status_for_next = self.status_for_next, None
            return httpx.Response(status, json={"message": "synthetic failure"})
        body = self.bodies[-1]
        m: re.Match[str] | None
        if request.method == "POST" and path == "/api/v10/documents":
            did, wid, eid = self._id(), self._id(), self._id()
            self.documents[did] = {
                "name": body["name"],
                "wid": wid,
                "eid": eid,
                "features": [],
            }
            return httpx.Response(
                200,
                json={"id": did, "name": body["name"], "defaultWorkspace": {"id": wid}},
            )
        if request.method == "DELETE" and (
            m := re.fullmatch(r"/api/v10/documents/(\w+)", path)
        ):
            self.documents.pop(m[1], None)
            return httpx.Response(204)
        if request.method == "GET" and (
            m := re.fullmatch(r"/api/v10/documents/d/(\w+)/w/(\w+)/elements", path)
        ):
            doc = self._doc(m[1])
            if doc is None:
                return httpx.Response(404)
            return httpx.Response(
                200,
                json=[
                    {
                        "id": doc["eid"],
                        "name": "Part Studio 1",
                        "elementType": "PARTSTUDIO",
                    }
                ],
            )
        if m := re.fullmatch(
            r"/api/v9/partstudios/d/(\w+)/w/(\w+)/e/(\w+)/(features|massproperties)",
            path,
        ):
            return self._partstudio(request.method, self._doc(m[1]), m[4], body)
        if request.method == "POST" and (
            m := re.fullmatch(
                r"/api/v11/partstudios/d/(\w+)/w/\w+/e/\w+/export/step", path
            )
        ):
            tid = self._id()
            self._translations[tid] = 0
            return httpx.Response(200, json={"id": tid, "requestState": "ACTIVE"})
        if request.method == "GET" and (
            m := re.fullmatch(r"/api/v9/translations/(\w+)", path)
        ):
            self._translations[m[1]] += 1
            if self._translations[m[1]] <= self.translation_polls_before_done:
                return httpx.Response(200, json={"id": m[1], "requestState": "ACTIVE"})
            return httpx.Response(
                200,
                json={
                    "id": m[1],
                    "requestState": "DONE",
                    "resultElementIds": [self._id()],
                },
            )
        if request.method == "GET" and re.fullmatch(
            r"/api/v6/blobelements/d/\w+/w/\w+/e/\w+", path
        ):
            return httpx.Response(200, content=self.step_bytes)
        return httpx.Response(
            404,
            json={"message": f"synthetic server has no route {request.method} {path}"},
        )

    def _doc(self, did: str) -> dict[str, Any] | None:
        return self.documents.get(did)

    def _partstudio(
        self, method: str, doc: dict[str, Any] | None, what: str, body: Any
    ) -> httpx.Response:
        if doc is None:
            return httpx.Response(404)
        if what == "features" and method == "POST":
            feature = body["feature"]
            fid = self._id()
            status = "ERROR" if feature["name"] == self.fail_feature else "OK"
            doc["features"].append({**feature, "featureId": fid, "_status": status})
            return httpx.Response(
                200,
                json={
                    "btType": "BTFeatureDefinitionResponse-1617",
                    "featureState": {
                        "btType": "BTFeatureState-1688",
                        "featureStatus": status,
                    },
                    "feature": {**feature, "featureId": fid},
                },
            )
        if what == "features":
            return httpx.Response(
                200,
                json={
                    "btType": "BTFeatureListResponse-2457",
                    "features": [
                        {k: v for k, v in f.items() if k != "_status"}
                        for f in doc["features"]
                    ],
                    "featureStates": {
                        f["featureId"]: {
                            "btType": "BTFeatureState-1688",
                            "featureStatus": f["_status"],
                        }
                        for f in doc["features"]
                    },
                },
            )
        volume = self._volume_m3(doc)  # massproperties: SI units assumed
        return httpx.Response(
            200,
            json={
                "bodies": {
                    "-all-": {
                        "hasMass": volume > 0,
                        "volume": [volume, volume, volume],
                        "mass": [0, 0, 0],
                    }
                }
            },
        )

    @staticmethod
    def _volume_m3(doc: dict[str, Any]) -> float:
        """Area of the last sketch's rectangles and circles times the depth of the extrudes (adds, minus cuts)."""
        areas: dict[str, float] = {}
        total = 0.0
        for f in doc["features"]:
            if f.get("featureType") == "newSketch":
                area = 0.0
                for e in f["entities"]:
                    g = e["geometry"]
                    if g["btType"] == "BTCurveGeometryCircle-115":
                        area += 3.141592653589793 * g["radius"] ** 2
                lines = [
                    e
                    for e in f["entities"]
                    if e["geometry"]["btType"] == "BTCurveGeometryLine-117"
                ]
                for i in range(0, len(lines), 4):
                    a, b = lines[i]["endParam"], lines[i + 1]["endParam"]
                    area += a * b
                areas[f["featureId"]] = area
            elif f.get("featureType") is None and "feature" in f:
                pass
            if f.get("featureType") == "extrude":
                params = {p["parameterId"]: p for p in f["parameters"]}
                sketch = params["entities"]["queries"][0]["featureId"]
                depth_m = float(params["depth"]["expression"].split()[0]) / 1000.0
                sign = -1.0 if params["operationType"]["value"] == "REMOVE" else 1.0
                total += sign * areas.get(sketch, 0.0) * depth_m
        return max(total, 0.0)
