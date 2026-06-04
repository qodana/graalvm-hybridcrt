#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6"]
# ///
"""Compute a stable content tag for the HybridCRT GraalVM build image.

The tag is a 24-hex-char sha256 prefix over the Dockerfile bytes plus the
IMAGE-RELEVANT version pins only:

    baseImage.digest, msvc.toolset, mx.ref, labsjdk.tag, labsjdk.sha256

It deliberately EXCLUDES graal.* and the patch, because those affect the
*GraalVM build product* but not the *builder image* — so changing them must
not invalidate the cached image identified by this tag.

Usage:
    content_tag.py <Dockerfile> <versions.yaml>
"""

from __future__ import annotations

import hashlib
import sys
from pathlib import Path

import yaml

# Length of the emitted hex digest. 24 hex chars = 96 bits of sha256 prefix:
# enough to be collision-safe for image tagging, short enough to read.
_TAG_LEN = 24

# Image-relevant pins, in a fixed (key_path, ...) order. The path is a tuple of
# nested keys into the versions dict. Order is part of the hash contract: do not
# reorder without intentionally rotating the tag.
_IMAGE_PINS: tuple[tuple[str, ...], ...] = (
    ("baseImage", "digest"),
    ("msvc", "toolset"),
    ("mx", "ref"),
    ("labsjdk", "tag"),
    ("labsjdk", "sha256"),
)


def _lookup(versions: dict, path: tuple[str, ...]) -> str:
    node = versions
    for key in path:
        node = node.get(key, {}) if isinstance(node, dict) else {}
    if isinstance(node, (dict, list)):
        # A pin should resolve to a scalar; treat structural/missing as empty.
        return ""
    return "" if node is None else str(node)


def content_tag(dockerfile_bytes: bytes, versions: dict) -> str:
    """Return a 24-hex content tag over the Dockerfile + image-relevant pins.

    Pure function: does not mutate its arguments.
    """
    h = hashlib.sha256()
    h.update(dockerfile_bytes)
    for path in _IMAGE_PINS:
        # Length-prefixed, NUL-delimited framing makes the concatenation
        # unambiguous (no two distinct pin sets collide via boundary shifting).
        value = _lookup(versions, path).encode("utf-8")
        h.update(b"\x00")
        h.update(".".join(path).encode("utf-8"))
        h.update(b"\x00")
        h.update(str(len(value)).encode("ascii"))
        h.update(b"\x00")
        h.update(value)
    return h.hexdigest()[:_TAG_LEN]


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        sys.stderr.write(f"usage: {Path(argv[0]).name} <Dockerfile> <versions.yaml>\n")
        return 2
    dockerfile_bytes = Path(argv[1]).read_bytes()
    versions = yaml.safe_load(Path(argv[2]).read_text()) or {}
    print(content_tag(dockerfile_bytes, versions))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
