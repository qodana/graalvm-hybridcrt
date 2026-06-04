"""Unit tests for scripts/msvc_env.py pure parsers (OS-independent)."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "msvc_env.py"


def load_module():
    spec = importlib.util.spec_from_file_location("msvc_env", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def mod():
    return load_module()


# parse_set_output =====

def test_parse_set_output_basic_keys(mod):
    text = (
        "INCLUDE=C:\\inc\r\n"
        "LIB=C:\\lib\r\n"
        "PATH=a;b\r\n"
        "CommonProgramFiles(x86)=C:\\x\r\n"
    )
    result = mod.parse_set_output(text)
    assert result["INCLUDE"] == "C:\\inc"
    assert result["LIB"] == "C:\\lib"
    assert result["PATH"] == "a;b"
    assert result["CommonProgramFiles(x86)"] == "C:\\x"


def test_parse_set_output_keys_exactly(mod):
    text = (
        "INCLUDE=C:\\inc\r\n"
        "LIB=C:\\lib\r\n"
        "PATH=a;b\r\n"
        "CommonProgramFiles(x86)=C:\\x\r\n"
    )
    result = mod.parse_set_output(text)
    assert set(result.keys()) == {"INCLUDE", "LIB", "PATH", "CommonProgramFiles(x86)"}


def test_parse_set_output_lf_only(mod):
    text = "INCLUDE=C:\\inc\nLIB=C:\\lib\n"
    result = mod.parse_set_output(text)
    assert result == {"INCLUDE": "C:\\inc", "LIB": "C:\\lib"}


def test_parse_set_output_value_with_equals(mod):
    # Only the first '=' splits key/value; value may contain '='.
    text = "FOO=a=b=c\r\n"
    result = mod.parse_set_output(text)
    assert result["FOO"] == "a=b=c"


def test_parse_set_output_empty_value(mod):
    text = "EMPTY=\r\nNEXT=val\r\n"
    result = mod.parse_set_output(text)
    assert result["EMPTY"] == ""
    assert result["NEXT"] == "val"


def test_parse_set_output_skips_invalid_keys(mod):
    # Lines without '=', banner noise, and keys with invalid chars are dropped.
    text = (
        "Microsoft (R) Compiler\r\n"
        "INCLUDE=C:\\inc\r\n"
        "123BAD=nope\r\n"
        "has space=nope\r\n"
        "\r\n"
        "LIB=C:\\lib\r\n"
    )
    result = mod.parse_set_output(text)
    assert result == {"INCLUDE": "C:\\inc", "LIB": "C:\\lib"}


def test_parse_set_output_underscore_leading_key(mod):
    text = "_UNDER=ok\r\nA1=ok2\r\n"
    result = mod.parse_set_output(text)
    assert result["_UNDER"] == "ok"
    assert result["A1"] == "ok2"


# cl_banner_to_toolset =====

def test_cl_banner_to_toolset_x64(mod):
    banner = (
        "Microsoft (R) C/C++ Optimizing Compiler Version 19.51.36246 for x64"
    )
    assert mod.cl_banner_to_toolset(banner) == "14.51.36246"


def test_cl_banner_to_toolset_another(mod):
    banner = "...Version 19.44.35207 for x86"
    assert mod.cl_banner_to_toolset(banner) == "14.44.35207"


def test_cl_banner_to_toolset_unparseable_raises(mod):
    with pytest.raises(ValueError):
        mod.cl_banner_to_toolset("no version here")


def test_cl_banner_to_toolset_non_19_major_raises(mod):
    # Only major 19 maps to 14; anything else is unexpected/unparseable.
    with pytest.raises(ValueError):
        mod.cl_banner_to_toolset("Version 18.00.40629 for x64")


# toolset_matches =====

def test_toolset_matches_true(mod):
    assert mod.toolset_matches("14.44.35207", "Version 19.44.35207 for x64") is True


def test_toolset_matches_false(mod):
    assert mod.toolset_matches("14.51.0", "Version 19.44.35207 for x64") is False


def test_toolset_matches_unparseable_banner_false(mod):
    assert mod.toolset_matches("14.44.35207", "garbage banner") is False
