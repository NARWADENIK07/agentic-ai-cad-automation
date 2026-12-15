"""Loaders: bytes -> ``LoadedDocument``. The type comes from the bytes, never from the file name alone."""

from knowledge_engine.loaders.detect import (
    ALLOWED_EXTENSIONS,
    MAX_BYTES,
    detect_kind,
    load_document,
)

__all__ = ["ALLOWED_EXTENSIONS", "MAX_BYTES", "detect_kind", "load_document"]
