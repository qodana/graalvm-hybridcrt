"""Tests for scripts/content_tag.py.

content_tag computes a stable 24-hex digest over the Dockerfile bytes plus the
IMAGE-RELEVANT version pins only:
    baseImage.digest, msvc.toolset, mx.ref, labsjdk.tag, labsjdk.sha256

It deliberately EXCLUDES graal.* and any patch field, so that changes to those
do not invalidate the image cache.
"""

import copy
import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "content_tag.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("content_tag", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# Synthetic fixtures =====

DOCKERFILE = b"# syntax=docker/dockerfile:1\nFROM scratch\nRUN echo hi\n"


def _versions():
    return {
        "graal": {
            "tag": "graal-25.0.2",
            "sha": "981ecb6e1be6bf4591a6dd24b48ea053221209f5",
            "version": "25.0.2",
        },
        "labsjdk": {
            "tag": "25.0.2+10-jvmci-b01",
            "url": "https://example.invalid/labsjdk.tar.gz",
            "sha256": "bd94ea14ca6429644205de9b28249456bd2f3077f81093e795f914907d6e8c58",
        },
        "mx": {"ref": "cf215dfd24f26a31cea19416599c041ce6d664ff"},
        "msvc": {"toolset": "14.44.35207"},
        "baseImage": {
            "repo": "mcr.microsoft.com/dotnet/framework/runtime",
            "tag": "4.8.1-windowsservercore-ltsc2022",
            "digest": "sha256:abc123",
        },
        "nativeBuildTools": {"version": "0.10.6"},
    }


# Pure-function tests =====


def test_tag_is_24_hex_chars():
    mod = _load_module()
    tag = mod.content_tag(DOCKERFILE, _versions())
    assert isinstance(tag, str)
    assert len(tag) == 24
    assert all(c in "0123456789abcdef" for c in tag)


def test_tag_is_deterministic():
    mod = _load_module()
    a = mod.content_tag(DOCKERFILE, _versions())
    b = mod.content_tag(DOCKERFILE, _versions())
    assert a == b


def test_changing_dockerfile_changes_tag():
    mod = _load_module()
    base = mod.content_tag(DOCKERFILE, _versions())
    changed = mod.content_tag(DOCKERFILE + b"RUN echo more\n", _versions())
    assert base != changed


def test_changing_baseimage_digest_changes_tag():
    mod = _load_module()
    base = mod.content_tag(DOCKERFILE, _versions())
    v = _versions()
    v["baseImage"]["digest"] = "sha256:DIFFERENT"
    assert mod.content_tag(DOCKERFILE, v) != base


def test_changing_msvc_toolset_changes_tag():
    mod = _load_module()
    base = mod.content_tag(DOCKERFILE, _versions())
    v = _versions()
    v["msvc"]["toolset"] = "14.44.99999"
    assert mod.content_tag(DOCKERFILE, v) != base


def test_changing_mx_ref_changes_tag():
    mod = _load_module()
    base = mod.content_tag(DOCKERFILE, _versions())
    v = _versions()
    v["mx"]["ref"] = "0000000000000000000000000000000000000000"
    assert mod.content_tag(DOCKERFILE, v) != base


def test_changing_labsjdk_tag_changes_tag():
    mod = _load_module()
    base = mod.content_tag(DOCKERFILE, _versions())
    v = _versions()
    v["labsjdk"]["tag"] = "25.0.2+11-jvmci-b01"
    assert mod.content_tag(DOCKERFILE, v) != base


def test_changing_labsjdk_sha256_changes_tag():
    mod = _load_module()
    base = mod.content_tag(DOCKERFILE, _versions())
    v = _versions()
    v["labsjdk"]["sha256"] = "f" * 64
    assert mod.content_tag(DOCKERFILE, v) != base


def test_changing_graal_sha_does_not_change_tag():
    mod = _load_module()
    base = mod.content_tag(DOCKERFILE, _versions())
    v = _versions()
    v["graal"]["sha"] = "0" * 40
    assert mod.content_tag(DOCKERFILE, v) == base


def test_changing_graal_version_does_not_change_tag():
    mod = _load_module()
    base = mod.content_tag(DOCKERFILE, _versions())
    v = _versions()
    v["graal"]["version"] = "25.0.3"
    v["graal"]["tag"] = "graal-25.0.3"
    assert mod.content_tag(DOCKERFILE, v) == base


def test_changing_labsjdk_url_does_not_change_tag():
    # url is derived from the tag; not an independent image input.
    mod = _load_module()
    base = mod.content_tag(DOCKERFILE, _versions())
    v = _versions()
    v["labsjdk"]["url"] = "https://example.invalid/other.tar.gz"
    assert mod.content_tag(DOCKERFILE, v) == base


def test_changing_native_build_tools_does_not_change_tag():
    mod = _load_module()
    base = mod.content_tag(DOCKERFILE, _versions())
    v = _versions()
    v["nativeBuildTools"]["version"] = "0.11.0"
    assert mod.content_tag(DOCKERFILE, v) == base


def test_pure_function_does_not_mutate_inputs():
    mod = _load_module()
    v = _versions()
    snapshot = copy.deepcopy(v)
    df = bytes(DOCKERFILE)
    mod.content_tag(df, v)
    assert v == snapshot
    assert df == DOCKERFILE


# CLI tests =====


def test_cli_prints_24_hex(tmp_path):
    import yaml

    df = tmp_path / "Dockerfile"
    df.write_bytes(DOCKERFILE)
    vy = tmp_path / "versions.yaml"
    vy.write_text(yaml.safe_dump(_versions()))

    out = subprocess.run(
        [sys.executable, str(SCRIPT), str(df), str(vy)],
        capture_output=True,
        text=True,
        check=True,
    )
    tag = out.stdout.strip()
    assert len(tag) == 24
    assert all(c in "0123456789abcdef" for c in tag)


def test_cli_matches_pure_function(tmp_path):
    import yaml

    mod = _load_module()
    df = tmp_path / "Dockerfile"
    df.write_bytes(DOCKERFILE)
    vy = tmp_path / "versions.yaml"
    vy.write_text(yaml.safe_dump(_versions()))

    out = subprocess.run(
        [sys.executable, str(SCRIPT), str(df), str(vy)],
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == mod.content_tag(DOCKERFILE, _versions())
