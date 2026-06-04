"""Tests for scripts/derive_version.py.

Covers the CLI (format + validation) and the pure max_rev() function.
"""

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "derive_version.py"


def _load_module():
    """Import derive_version.py as a module for unit-testing pure functions."""
    spec = importlib.util.spec_from_file_location("derive_version", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write_versions(tmp_path: Path, graal_version: str, msvc_toolset: str) -> Path:
    content = f"""\
graal:
  tag: "graal-{graal_version}"
  sha: "981ecb6e1be6bf4591a6dd24b48ea053221209f5"
  version: "{graal_version}"
labsjdk:
  tag: "25.0.2+10-jvmci-b01"
  url: "https://example.invalid/labsjdk.tar.gz"
  sha256: "bd94ea14ca6429644205de9b28249456bd2f3077f81093e795f914907d6e8c58"
mx:
  ref: "cf215dfd24f26a31cea19416599c041ce6d664ff"
msvc:
  toolset: "{msvc_toolset}"
baseImage:
  repo: "mcr.microsoft.com/dotnet/framework/runtime"
  tag: "4.8.1-windowsservercore-ltsc2022"
  digest: ""
nativeBuildTools:
  version: "0.10.6"
"""
    path = tmp_path / "versions.yaml"
    path.write_text(content, encoding="utf-8")
    return path


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


# CLI: formatting =====


def test_cli_formats_tag(tmp_path):
    versions = _write_versions(tmp_path, "25.0.2", "14.44.35207")
    result = _run("--versions", str(versions), "--rev", "2")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "v25.0.2-msvc.14.44.35207.2"


def test_cli_rev_zero(tmp_path):
    versions = _write_versions(tmp_path, "25.0.2", "14.44.35207")
    result = _run("--versions", str(versions), "--rev", "0")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "v25.0.2-msvc.14.44.35207.0"


# CLI: validation -----


def test_cli_rejects_two_component_version(tmp_path):
    versions = _write_versions(tmp_path, "25.0", "14.44.35207")
    result = _run("--versions", str(versions), "--rev", "2")
    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "3-component" in combined


def test_cli_rejects_four_component_version(tmp_path):
    versions = _write_versions(tmp_path, "25.0.2.1", "14.44.35207")
    result = _run("--versions", str(versions), "--rev", "2")
    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "3-component" in combined


def test_cli_rejects_non_numeric_version(tmp_path):
    versions = _write_versions(tmp_path, "25.0.x", "14.44.35207")
    result = _run("--versions", str(versions), "--rev", "2")
    assert result.returncode != 0
    combined = result.stdout + result.stderr
    assert "3-component" in combined


# Pure function: max_rev =====


def test_max_rev_picks_highest_numeric():
    module = _load_module()
    tags = [
        "v25.0.2-msvc.14.44.35207.1",
        "v25.0.2-msvc.14.44.35207.10",
        "v25.0.3-msvc.x.2",
    ]
    assert module.max_rev(tags, "v25.0.2-msvc.14.44.35207") == 10


def test_max_rev_empty_is_zero():
    module = _load_module()
    assert module.max_rev([], "v25.0.2-msvc.x") == 0


def test_max_rev_no_matching_prefix_is_zero():
    module = _load_module()
    tags = ["v25.0.3-msvc.x.2", "v26.0.0-msvc.y.5"]
    assert module.max_rev(tags, "v25.0.2-msvc.14.44.35207") == 0


def test_max_rev_literal_split_not_regex():
    module = _load_module()
    # The prefix contains dots; a regex interpretation would over-match.
    # Only an exact literal "{prefix}." boundary should count.
    tags = [
        "v25.0.2-msvc.14X44X35207.99",  # would match if dots were regex wildcards
        "v25.0.2-msvc.14.44.35207.3",
    ]
    assert module.max_rev(tags, "v25.0.2-msvc.14.44.35207") == 3


def test_max_rev_ignores_non_integer_suffix():
    module = _load_module()
    tags = [
        "v25.0.2-msvc.14.44.35207.5",
        "v25.0.2-msvc.14.44.35207.beta",  # non-integer suffix, must be ignored
        "v25.0.2-msvc.14.44.35207.",  # empty suffix, must be ignored
    ]
    assert module.max_rev(tags, "v25.0.2-msvc.14.44.35207") == 5


def test_max_rev_prefix_must_be_followed_by_dot():
    module = _load_module()
    # A tag that equals the prefix with no ".{rev}" must not count,
    # nor should a longer prefix that merely starts with it.
    tags = [
        "v25.0.2-msvc.14.44.35207",  # no trailing ".rev"
        "v25.0.2-msvc.14.44.352070.7",  # different toolset, longer
    ]
    assert module.max_rev(tags, "v25.0.2-msvc.14.44.35207") == 0
