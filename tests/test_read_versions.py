import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "read_versions.py"

SAMPLE = """\
graal:
  tag: "graal-25.0.2"
  sha: "981ecb6e1be6bf4591a6dd24b48ea053221209f5"
  version: "25.0.2"
labsjdk:
  tag: "25.0.2+10-jvmci-b01"
  url: "https://github.com/graalvm/labs-openjdk/releases/download/25.0.2%2B10-jvmci-b01/labsjdk-ce-25.0.2%2B10-jvmci-b01-windows-amd64.tar.gz"
  sha256: "bd94ea14ca6429644205de9b28249456bd2f3077f81093e795f914907d6e8c58"
mx:
  ref: "cf215dfd24f26a31cea19416599c041ce6d664ff"
msvc:
  toolset: ""
baseImage:
  repo: "mcr.microsoft.com/dotnet/framework/runtime"
  tag: "4.8.1-windowsservercore-ltsc2022"
  digest: ""
nativeBuildTools:
  version: "0.10.6"
"""


@pytest.fixture
def versions_file(tmp_path):
    f = tmp_path / "versions.yaml"
    f.write_text(SAMPLE)
    return f


def run(args):
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


def test_graal_version(versions_file):
    r = run(["--file", str(versions_file), "graal.version"])
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "25.0.2"


def test_labsjdk_tag(versions_file):
    r = run(["--file", str(versions_file), "labsjdk.tag"])
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "25.0.2+10-jvmci-b01"


def test_baseimage_repo(versions_file):
    r = run(["--file", str(versions_file), "baseImage.repo"])
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "mcr.microsoft.com/dotnet/framework/runtime"


def test_nested_sha256(versions_file):
    r = run(["--file", str(versions_file), "labsjdk.sha256"])
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "bd94ea14ca6429644205de9b28249456bd2f3077f81093e795f914907d6e8c58"


def test_empty_scalar_succeeds(versions_file):
    # An explicitly empty scalar (msvc.toolset: "") is a present key -> exit 0.
    r = run(["--file", str(versions_file), "msvc.toolset"])
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == ""


def test_missing_leaf_key(versions_file):
    r = run(["--file", str(versions_file), "graal.nope"])
    assert r.returncode != 0
    assert r.stderr.strip() != ""


def test_missing_top_level_key(versions_file):
    r = run(["--file", str(versions_file), "nope.version"])
    assert r.returncode != 0
    assert r.stderr.strip() != ""


def test_descend_into_scalar_fails(versions_file):
    # graal.version is a scalar; descending further must error, not crash.
    r = run(["--file", str(versions_file), "graal.version.extra"])
    assert r.returncode != 0
    assert r.stderr.strip() != ""


def test_key_resolving_to_mapping_fails(versions_file):
    # A dotted key that lands on a mapping (not a scalar) is not printable.
    r = run(["--file", str(versions_file), "graal"])
    assert r.returncode != 0
    assert r.stderr.strip() != ""


def test_default_file_is_repo_versions_yaml():
    # With no --file, the script reads the committed versions.yaml at repo root.
    r = run(["graal.version"])
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip() == "25.0.2"


def test_missing_file_errors(tmp_path):
    r = run(["--file", str(tmp_path / "does_not_exist.yaml"), "graal.version"])
    assert r.returncode != 0
    assert r.stderr.strip() != ""
