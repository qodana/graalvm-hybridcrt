"""Tests for scripts/check_imports.py.

Verifies the pure forbidden-import detector and the two CLI modes:
  * PE parse mode      : check_imports.py <file.exe>
  * text scan mode     : check_imports.py --from-text <dumpbin.txt>
"""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "check_imports.py"
FIXTURES = ROOT / "tests" / "fixtures"
VANILLA = FIXTURES / "imports-vanilla.txt"
PATCHED = FIXTURES / "imports-patched.txt"


def _load_module():
    """Import check_imports.py as a module for unit-testing its pure functions."""
    spec = importlib.util.spec_from_file_location("check_imports", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


# find_forbidden (pure) =====

# The canonical mixed input from the task brief.
_MIXED = [
    "KERNEL32.dll",
    "ucrtbase.dll",
    "api-ms-win-crt-runtime-l1-1-0.dll",
    "VCRUNTIME140.dll",
    "vcruntime140_1.dll",
    "MSVCP140.dll",
    "atl140.dll",
    "statlib.dll",
]


def test_find_forbidden_rejects_known_runtime_dlls():
    module = _load_module()
    found = {name.lower() for name in module.find_forbidden(_MIXED)}
    assert "vcruntime140.dll" in found
    assert "vcruntime140_1.dll" in found
    assert "msvcp140.dll" in found
    assert "atl140.dll" in found


def test_find_forbidden_does_not_reject_safe_dlls():
    module = _load_module()
    found = {name.lower() for name in module.find_forbidden(_MIXED)}
    # System / CRT-forwarder DLLs that must pass.
    assert "kernel32.dll" not in found
    assert "ucrtbase.dll" not in found
    # 'statlib.dll' is a near-miss: 'atl' appears mid-word, must NOT match.
    assert "statlib.dll" not in found
    # No api-ms-win-crt-* umbrella DLL may be flagged.
    assert not any("api-ms-win-crt" in name.lower() for name in found)


def test_find_forbidden_exact_set():
    module = _load_module()
    found = {name.lower() for name in module.find_forbidden(_MIXED)}
    assert found == {
        "vcruntime140.dll",
        "vcruntime140_1.dll",
        "msvcp140.dll",
        "atl140.dll",
    }


def test_find_forbidden_empty_input():
    module = _load_module()
    assert module.find_forbidden([]) == []


def test_find_forbidden_covers_all_prefixes():
    module = _load_module()
    samples = [
        "concrt140.dll",
        "msvcr120.dll",
        "vcomp140.dll",
        "mfc140.dll",
        "mfcm140u.dll",
        "vcamp140.dll",
        "vccorlib140.dll",
    ]
    found = {name.lower() for name in module.find_forbidden(samples)}
    assert found == {s.lower() for s in samples}


def test_find_forbidden_case_insensitive():
    module = _load_module()
    found = module.find_forbidden(["VcRuNtImE140.DLL"])
    assert len(found) == 1


# CLI: --from-text mode =====


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        capture_output=True,
        text=True,
    )


def test_cli_from_text_vanilla_fails():
    proc = _run("--from-text", str(VANILLA))
    assert proc.returncode == 1
    assert "vcruntime" in proc.stdout.lower()


def test_cli_from_text_patched_passes():
    proc = _run("--from-text", str(PATCHED))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "OK" in proc.stdout


def test_cli_missing_arg_errors():
    proc = _run()
    assert proc.returncode != 0


def test_cli_from_text_missing_file_errors():
    proc = _run("--from-text", str(FIXTURES / "does-not-exist.txt"))
    assert proc.returncode != 0


# CLI: PE parse mode (round-trips imports_from_pe) =====


def _build_minimal_pe_with_imports(dll_names: list[str]) -> bytes:
    """Construct a minimal but well-formed PE32+ exe whose import directory
    references the given DLLs. Built with pefile so imports_from_pe can read it
    back without depending on a Windows toolchain."""
    pytest.importorskip("pefile")
    # Building a PE by hand is brittle; instead exercise imports_from_pe against
    # a PE we synthesize via the struct layout pefile expects. To keep this
    # robust we generate the bytes with a tiny hand-rolled layout.
    return _synthesize_pe(dll_names)


def _synthesize_pe(dll_names: list[str]) -> bytes:
    import struct

    # --- Layout constants ---
    file_align = 0x200
    sect_align = 0x1000
    image_base = 0x140000000

    # Headers
    dos = bytearray(64)
    dos[0:2] = b"MZ"
    struct.pack_into("<I", dos, 0x3C, 0x40)  # e_lfanew -> right after DOS header

    pe_sig = b"PE\x00\x00"

    # COFF header (machine=AMD64, 1 section)
    num_sections = 1
    coff = struct.pack(
        "<HHIIIHH",
        0x8664,  # Machine = AMD64
        num_sections,
        0,  # TimeDateStamp
        0,  # PointerToSymbolTable
        0,  # NumberOfSymbols
        0xF0,  # SizeOfOptionalHeader (PE32+)
        0x22,  # Characteristics (EXECUTABLE | LARGE_ADDRESS_AWARE)
    )

    # We'll place a single ".idata" section.
    sect_rva = sect_align  # 0x1000
    sect_raw = file_align  # 0x200

    # --- Build the import section payload at sect_rva ---
    # Structure within the section:
    #   [N+1] IMAGE_IMPORT_DESCRIPTOR (20 bytes each; last is zeroed terminator)
    #   per-DLL: ILT (one thunk -> IMAGE_THUNK ordinal) + name string
    n = len(dll_names)
    desc_size = 20
    desc_table_size = (n + 1) * desc_size

    body = bytearray()
    # placeholder for descriptors; fill later
    body += b"\x00" * desc_table_size

    descriptors = []
    for name in dll_names:
        # ILT: a single thunk that imports by ordinal (high bit set), then null terminator
        ilt_offset = len(body)
        ilt_rva = sect_rva + ilt_offset
        body += struct.pack("<Q", 0x8000000000000001)  # import by ordinal 1
        body += struct.pack("<Q", 0)  # null terminator

        name_offset = len(body)
        name_rva = sect_rva + name_offset
        encoded = name.encode("ascii") + b"\x00"
        if len(encoded) % 2:
            encoded += b"\x00"
        body += encoded

        descriptors.append((ilt_rva, name_rva))

    # Fill descriptor table
    for i, (ilt_rva, name_rva) in enumerate(descriptors):
        struct.pack_into(
            "<IIIII",
            body,
            i * desc_size,
            ilt_rva,  # OriginalFirstThunk (ILT)
            0,  # TimeDateStamp
            0,  # ForwarderChain
            name_rva,  # Name RVA
            ilt_rva,  # FirstThunk (point at ILT too)
        )
    # last descriptor already zeroed (terminator)

    sect_virtual_size = len(body)
    sect_raw_size = (len(body) + file_align - 1) // file_align * file_align

    import_dir_rva = sect_rva
    import_dir_size = desc_table_size

    size_of_image = sect_rva + (
        (sect_virtual_size + sect_align - 1) // sect_align * sect_align
    )
    size_of_headers = sect_raw

    # --- Optional header (PE32+) ---
    opt = bytearray()
    opt += struct.pack("<H", 0x20B)  # Magic = PE32+
    opt += struct.pack("<BB", 14, 0)  # linker version
    opt += struct.pack("<I", sect_raw_size)  # SizeOfCode
    opt += struct.pack("<I", 0)  # SizeOfInitializedData
    opt += struct.pack("<I", 0)  # SizeOfUninitializedData
    opt += struct.pack("<I", sect_rva)  # AddressOfEntryPoint
    opt += struct.pack("<I", sect_rva)  # BaseOfCode
    opt += struct.pack("<Q", image_base)  # ImageBase
    opt += struct.pack("<I", sect_align)  # SectionAlignment
    opt += struct.pack("<I", file_align)  # FileAlignment
    opt += struct.pack("<HH", 6, 0)  # OS version
    opt += struct.pack("<HH", 0, 0)  # Image version
    opt += struct.pack("<HH", 6, 0)  # Subsystem version
    opt += struct.pack("<I", 0)  # Win32VersionValue
    opt += struct.pack("<I", size_of_image)  # SizeOfImage
    opt += struct.pack("<I", size_of_headers)  # SizeOfHeaders
    opt += struct.pack("<I", 0)  # CheckSum
    opt += struct.pack("<H", 3)  # Subsystem = CONSOLE
    opt += struct.pack("<H", 0)  # DllCharacteristics
    opt += struct.pack("<Q", 0x100000)  # SizeOfStackReserve
    opt += struct.pack("<Q", 0x1000)  # SizeOfStackCommit
    opt += struct.pack("<Q", 0x100000)  # SizeOfHeapReserve
    opt += struct.pack("<Q", 0x1000)  # SizeOfHeapCommit
    opt += struct.pack("<I", 0)  # LoaderFlags
    opt += struct.pack("<I", 16)  # NumberOfRvaAndSizes

    # 16 data directories
    data_dirs = [(0, 0)] * 16
    data_dirs[1] = (import_dir_rva, import_dir_size)  # IMAGE_DIRECTORY_ENTRY_IMPORT
    for rva, size in data_dirs:
        opt += struct.pack("<II", rva, size)

    assert len(opt) == 0xF0, f"optional header size {len(opt):#x} != 0xF0"

    # --- Section header ---
    sect_name = b".idata\x00\x00"
    section = struct.pack(
        "<8sIIIIIIHHI",
        sect_name,
        sect_virtual_size,
        sect_rva,
        sect_raw_size,
        sect_raw,  # PointerToRawData
        0,
        0,
        0,
        0,
        0xC0000040,  # INITIALIZED_DATA | READ | WRITE
    )

    headers = bytes(dos) + pe_sig + coff + bytes(opt) + section
    assert len(headers) <= size_of_headers, "headers overflow SizeOfHeaders"
    headers = headers.ljust(size_of_headers, b"\x00")

    section_data = bytes(body).ljust(sect_raw_size, b"\x00")

    return headers + section_data


def test_imports_from_pe_round_trip(tmp_path):
    module = _load_module()
    names = ["KERNEL32.dll", "VCRUNTIME140.dll", "api-ms-win-crt-heap-l1-1-0.dll"]
    exe = tmp_path / "fake.exe"
    exe.write_bytes(_build_minimal_pe_with_imports(names))

    imports = {n.lower() for n in module.imports_from_pe(str(exe))}
    assert "kernel32.dll" in imports
    assert "vcruntime140.dll" in imports
    assert "api-ms-win-crt-heap-l1-1-0.dll" in imports


def test_cli_pe_mode_fails_on_forbidden(tmp_path):
    exe = tmp_path / "bad.exe"
    exe.write_bytes(_build_minimal_pe_with_imports(["KERNEL32.dll", "VCRUNTIME140.dll"]))
    proc = _run(str(exe))
    assert proc.returncode == 1
    assert "vcruntime" in proc.stdout.lower()


def test_cli_pe_mode_passes_on_clean(tmp_path):
    exe = tmp_path / "good.exe"
    exe.write_bytes(
        _build_minimal_pe_with_imports(
            ["KERNEL32.dll", "api-ms-win-crt-runtime-l1-1-0.dll", "ucrtbase.dll"]
        )
    )
    proc = _run(str(exe))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "OK" in proc.stdout
