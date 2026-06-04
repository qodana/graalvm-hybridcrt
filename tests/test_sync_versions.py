import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "sync_versions.py"


def load_module():
    spec = importlib.util.spec_from_file_location("sync_versions", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def mod():
    assert SCRIPT.exists(), f"script missing: {SCRIPT}"
    return load_module()


# graal_version_from_tag =====

def test_graal_version_from_tag_basic(mod):
    assert mod.graal_version_from_tag("graal-25.0.2") == "25.0.2"


def test_graal_version_from_tag_other_version(mod):
    assert mod.graal_version_from_tag("graal-24.1.0") == "24.1.0"


def test_graal_version_from_tag_no_prefix_raises(mod):
    with pytest.raises(ValueError):
        mod.graal_version_from_tag("25.0.2")


def test_graal_version_from_tag_empty_raises(mod):
    with pytest.raises(ValueError):
        mod.graal_version_from_tag("")


# strip_ce_ee_prefix =====

def test_strip_ce_prefix(mod):
    assert mod.strip_ce_ee_prefix("ce-25.0.2+10-jvmci-b01") == "25.0.2+10-jvmci-b01"


def test_strip_ee_prefix(mod):
    assert mod.strip_ce_ee_prefix("ee-25.0.2+10-jvmci-b01") == "25.0.2+10-jvmci-b01"


def test_strip_no_prefix_unchanged(mod):
    assert mod.strip_ce_ee_prefix("25.0.2+10-jvmci-b01") == "25.0.2+10-jvmci-b01"


def test_strip_only_leading_prefix(mod):
    # "ce-" only stripped once at the front
    assert mod.strip_ce_ee_prefix("ce-ce-1.0") == "ce-1.0"


# assert_labsjdk_match =====

def test_assert_labsjdk_match_ce_passes(mod):
    # should not raise
    mod.assert_labsjdk_match("ce-25.0.2+10-jvmci-b01", "25.0.2+10-jvmci-b01")


def test_assert_labsjdk_match_ee_passes(mod):
    mod.assert_labsjdk_match("ee-25.0.2+10-jvmci-b01", "25.0.2+10-jvmci-b01")


def test_assert_labsjdk_match_bare_passes(mod):
    mod.assert_labsjdk_match("25.0.2+10-jvmci-b01", "25.0.2+10-jvmci-b01")


def test_assert_labsjdk_match_mismatch_raises(mod):
    with pytest.raises((SystemExit, ValueError)):
        mod.assert_labsjdk_match("ee-25.0.3+9-jvmci-b01", "25.0.2+10-jvmci-b01")
