#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6"]
# ///
"""Enforce coupled-pin invariants in versions.yaml so Renovate PRs are buildable.

Pure logic (offline-testable) is separated from network ops. Network ops live
behind thin functions invoked only from the CLI entrypoint.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
VERSIONS_YAML = ROOT / "versions.yaml"

GRAAL_TAG_PREFIX = "graal-"
CE_EE_PREFIXES = ("ce-", "ee-")


# pure logic =====

def graal_version_from_tag(tag: str) -> str:
    """Strip the leading "graal-" from a GraalVM tag.

    >>> graal_version_from_tag("graal-25.0.2")
    '25.0.2'

    Raises ValueError if the tag does not start with "graal-".
    """
    if not tag.startswith(GRAAL_TAG_PREFIX):
        raise ValueError(f"not a graal tag (missing {GRAAL_TAG_PREFIX!r} prefix): {tag!r}")
    version = tag[len(GRAAL_TAG_PREFIX):]
    if not version:
        raise ValueError(f"empty graal version in tag: {tag!r}")
    return version


def strip_ce_ee_prefix(value: str) -> str:
    """Strip a single leading "ce-" or "ee-" prefix; return unchanged otherwise.

    >>> strip_ce_ee_prefix("ce-25.0.2+10-jvmci-b01")
    '25.0.2+10-jvmci-b01'
    >>> strip_ce_ee_prefix("ee-25.0.2+10-jvmci-b01")
    '25.0.2+10-jvmci-b01'
    >>> strip_ce_ee_prefix("25.0.2+10-jvmci-b01")
    '25.0.2+10-jvmci-b01'
    """
    for prefix in CE_EE_PREFIXES:
        if value.startswith(prefix):
            return value[len(prefix):]
    return value


def assert_labsjdk_match(common_json_value: str, labsjdk_tag: str) -> None:
    """Verify the labsjdk pin matches the GraalVM common.json value.

    Strips any ce-/ee- prefix from ``common_json_value`` then compares to
    ``labsjdk_tag``. Raises ValueError on mismatch.
    """
    stripped = strip_ce_ee_prefix(common_json_value)
    if stripped != labsjdk_tag:
        raise ValueError(
            "labsjdk pin mismatch: common.json gives "
            f"{stripped!r} (from {common_json_value!r}) but versions.yaml "
            f"labsjdk.tag is {labsjdk_tag!r}"
        )


# yaml io =====

def load_versions(path: Path = VERSIONS_YAML) -> dict:
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


# network ops (thin wrappers, not unit-tested) =====

def fetch_common_json_labsjdk(graal_sha: str) -> str:  # pragma: no cover - network
    """Fetch the labsjdk pin from GraalVM's common.json at ``graal_sha``.

    Network operation; intentionally thin so the pure comparison logic above
    stays offline-testable.
    """
    import json
    import urllib.request

    url = (
        f"https://raw.githubusercontent.com/oracle/graal/{graal_sha}/common.json"
    )
    with urllib.request.urlopen(url) as resp:  # noqa: S310 - fixed https host
        data = json.load(resp)
    # common.json stores the labsjdk version under jdks.labsjdk.version
    return data["jdks"]["labsjdk"]["version"]


# cli =====

def _cmd_check(args: argparse.Namespace) -> int:  # pragma: no cover - network/io
    versions = load_versions(Path(args.versions) if args.versions else VERSIONS_YAML)
    graal = versions.get("graal", {})
    labsjdk = versions.get("labsjdk", {})

    # graal.version must agree with graal.tag
    derived = graal_version_from_tag(graal["tag"])
    if derived != graal.get("version"):
        raise ValueError(
            f"graal.version {graal.get('version')!r} != derived {derived!r} "
            f"from tag {graal['tag']!r}"
        )

    common_value = fetch_common_json_labsjdk(graal["sha"])
    assert_labsjdk_match(common_value, labsjdk["tag"])
    print("versions.yaml coupled-pin invariants OK")
    return 0


def main(argv: list[str] | None = None) -> int:  # pragma: no cover - cli glue
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    check = sub.add_parser("check", help="verify coupled-pin invariants")
    check.add_argument("--versions", help="path to versions.yaml", default=None)
    check.set_defaults(func=_cmd_check)

    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
