#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6"]
# ///
"""Derive the release tag for a HybridCRT GraalVM build.

The tag format is:

    v<graal.version>-msvc.<msvc.toolset>.<rev>

e.g. ``v25.0.2-msvc.14.44.35207.2``.

``graal.version`` must be exactly three numeric, dot-separated components;
otherwise the script exits non-zero.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import yaml

VERSION_RE = re.compile(r"\d+\.\d+\.\d+")


def max_rev(existing_tags: list[str], prefix: str) -> int:
    """Return the highest ``<rev>`` among tags shaped like ``f"{prefix}.{rev}"``.

    The match uses a LITERAL split on ``prefix`` (not a regex) because the
    prefix itself contains dots. Tags whose suffix after ``f"{prefix}."`` is
    not a non-negative integer are ignored. Returns 0 if no tag matches.
    """
    needle = prefix + "."
    best = 0
    for tag in existing_tags:
        if not tag.startswith(needle):
            continue
        suffix = tag[len(needle):]
        if not suffix.isdigit():
            continue
        rev = int(suffix)
        if rev > best:
            best = rev
    return best


def derive(graal_version: str, msvc_toolset: str, rev: int) -> str:
    """Build the release tag, validating the graal version shape."""
    if VERSION_RE.fullmatch(graal_version) is None:
        raise ValueError(
            f"graal.version must be 3-component numeric (X.Y.Z); got {graal_version!r}"
        )
    return f"v{graal_version}-msvc.{msvc_toolset}.{rev}"


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--versions",
        required=True,
        type=Path,
        help="Path to versions.yaml",
    )
    parser.add_argument(
        "--rev",
        required=True,
        type=int,
        help="Revision number (the trailing component of the tag)",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    data = yaml.safe_load(args.versions.read_text(encoding="utf-8"))
    graal_version = str(data["graal"]["version"])
    msvc_toolset = str(data["msvc"]["toolset"])
    try:
        tag = derive(graal_version, msvc_toolset, args.rev)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(tag)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
