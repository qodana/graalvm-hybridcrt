#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6"]
# ///
"""Read a scalar value at a dotted key from versions.yaml.

Usage:
    read_versions.py [--file F] <dotted.key>

Prints the scalar at the dotted key to stdout and exits 0. If the key is
missing, descends into a scalar, or resolves to a non-scalar (mapping/list),
a message is written to stderr and the process exits non-zero.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

DEFAULT_FILE = Path(__file__).resolve().parents[1] / "versions.yaml"


def lookup(data, dotted_key: str):
    """Resolve a dotted key against parsed YAML data.

    Returns the scalar value. Raises KeyError with a human-readable message
    on any failure (missing key, descending into a scalar, or a non-scalar
    result).
    """
    parts = dotted_key.split(".")
    node = data
    traversed: list[str] = []
    for part in parts:
        if not isinstance(node, dict):
            location = ".".join(traversed) or "<root>"
            raise KeyError(
                f"cannot descend into non-mapping at '{location}' "
                f"while resolving '{dotted_key}'"
            )
        if part not in node:
            raise KeyError(f"key not found: '{dotted_key}' (no '{part}')")
        node = node[part]
        traversed.append(part)

    if isinstance(node, (dict, list)):
        raise KeyError(
            f"key '{dotted_key}' resolves to a {type(node).__name__}, "
            "not a scalar"
        )
    return node


def format_scalar(value) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Print the scalar at a dotted key in versions.yaml."
    )
    parser.add_argument(
        "--file",
        type=Path,
        default=DEFAULT_FILE,
        help="Path to the versions.yaml file (default: repo-root versions.yaml).",
    )
    parser.add_argument("key", help="Dotted key, e.g. graal.version.")
    args = parser.parse_args(argv)

    try:
        text = args.file.read_text()
    except OSError as exc:
        print(f"error: cannot read {args.file}: {exc}", file=sys.stderr)
        return 2

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        print(f"error: cannot parse {args.file}: {exc}", file=sys.stderr)
        return 2

    try:
        value = lookup(data, args.key)
    except KeyError as exc:
        print(f"error: {exc.args[0]}", file=sys.stderr)
        return 1

    print(format_scalar(value))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
