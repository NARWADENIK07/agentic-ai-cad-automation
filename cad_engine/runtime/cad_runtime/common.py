"""Shared by every module: protocol constants, the answer file, failures, paths inside the workspace, hashes."""

import json
import os


PROTOCOL_VERSION = 1

DEFAULT_LINEAR_TOL_MM = 0.01

DEFAULT_VOLUME_REL_TOL = 1e-4


def _write_response(path, payload):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as handle:
        json.dump(payload, handle)
    os.replace(tmp, path)


def _failure(code, message, details=None):
    return {
        "protocol_version": PROTOCOL_VERSION,
        "ok": False,
        "data": None,
        "error": {"code": code, "message": message, "details": details or {}},
        "warnings": [],
        "diagnostics": {},
    }


# ---------------------------------------------------- modeling (F03)
# Sketch, Pad, Pocket and inspection inside one PartDesign Body named "Body".
# A modeling run loads ``source_document_path`` (never modified), applies one
# operation and saves a NEW document at ``document_path``. Request parameters
# arrive already validated and converted to mm / degrees by the app.

BODY_NAME = "Body"

ASSEMBLY_NAME = "Assembly"


class _Failure(Exception):
    """A reportable failure with a CONTRACTS C2 code."""

    def __init__(self, code, message, details=None):
        Exception.__init__(self, message)
        self.code = code
        self.message = message
        self.details = details or {}


def _sha256_file(path):
    import hashlib

    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _part_path(ctx, name):
    path = os.path.join(ctx["workspace"], "documents", name + ".FCStd")
    if not (_within(ctx["workspace"], path) and os.path.isfile(path)):
        raise _Failure(
            "DOCUMENT_NOT_FOUND",
            "The part document %r does not exist in the workspace." % name,
        )
    return path


def _within(root, path):
    root = os.path.realpath(root)
    path = os.path.realpath(path)
    return os.path.commonpath([root, path]) == root
