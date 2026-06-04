#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pefile>=2024.8.26"]
# ///
"""Assert that a produced .exe imports NO forbidden VC++ runtime DLL.

The GraalVM/HybridCRT goal is a binary that depends only on the OS-provided
Universal CRT (ucrtbase.dll, api-ms-win-crt-*) and system DLLs, never on the
redistributable VC++ runtime (VCRUNTIME140.dll, MSVCP140.dll, ...).

Usage:
    check_imports.py <file.exe>            # parse the PE import tables
    check_imports.py --from-text <dump.txt> # regex-scan a dumpbin/llvm dump

Exit code 1 (and prints the offenders) if any forbidden import is present,
otherwise exit 0 with "OK: no VC++ runtime imports".
"""

from __future__ import annotations

import argparse
import re
import sys

# Forbidden VC++ runtime DLL families. The trailing [0-9a-z_]* swallows the
# version/variant suffix (e.g. 140, 140_1, 120u for the MFC Unicode build,
# 140ud for debug+Unicode) while the leading \b guards against mid-word
# near-misses such as "statlib.dll" (which merely contains "atl"). The
# alternatives are ordered longest-first so e.g. "mfcm" wins over "mfc".
_FORBIDDEN_RE = re.compile(
    r"\b(?:vccorlib|vcruntime|concrt|vcamp|vcomp|msvcp|msvcr|mfcm|mfc|atl)"
    r"[0-9a-z_]*\.dll\b",
    re.IGNORECASE,
)


def find_forbidden(names: list[str]) -> list[str]:
    """Return, in input order, the names that match a forbidden VC++ runtime DLL.

    Each entry is tested as a standalone token; an entry like
    "    VCRUNTIME140.dll" (with surrounding whitespace) still matches thanks to
    the word boundaries in the pattern.
    """
    return [name for name in names if _FORBIDDEN_RE.search(name)]


def find_forbidden_in_text(text: str) -> list[str]:
    """Return every forbidden DLL token found anywhere in free-form text.

    Used for --from-text mode where the input is a dumpbin/llvm-readobj style
    listing rather than a list of clean DLL names.
    """
    return _FORBIDDEN_RE.findall(text)


def imports_from_pe(path: str) -> list[str]:
    """Return the DLL names referenced by a PE's import + delay-import tables.

    Tolerates a missing delay-import directory and always closes the PE handle.
    """
    import pefile

    pe = pefile.PE(path, fast_load=True)
    try:
        pe.parse_data_directories(
            directories=[
                pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
                pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
            ]
        )

        names: list[str] = []
        for attr in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
            for entry in getattr(pe, attr, None) or []:
                dll = entry.dll
                if dll is None:
                    continue
                if isinstance(dll, bytes):
                    dll = dll.decode("ascii", errors="replace")
                names.append(dll)
        return names
    finally:
        pe.close()


def _report(forbidden: list[str]) -> int:
    if forbidden:
        # De-duplicate case-insensitively while preserving first-seen order.
        seen: set[str] = set()
        unique: list[str] = []
        for name in forbidden:
            key = name.strip().lower()
            if key not in seen:
                seen.add(key)
                unique.append(name.strip())
        print("FORBIDDEN: VC++ runtime imports detected:")
        for name in unique:
            print(f"  {name}")
        return 1
    print("OK: no VC++ runtime imports")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Assert a PE imports no forbidden VC++ runtime DLL."
    )
    parser.add_argument(
        "target",
        help="Path to the .exe to inspect (or the text dump when --from-text is set).",
    )
    parser.add_argument(
        "--from-text",
        action="store_true",
        help="Treat TARGET as a dumpbin/llvm-readobj text dump and regex-scan it.",
    )
    args = parser.parse_args(argv)

    if args.from_text:
        try:
            with open(args.target, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        except OSError as exc:
            print(f"error: cannot read {args.target}: {exc}", file=sys.stderr)
            return 2
        return _report(find_forbidden_in_text(text))

    try:
        names = imports_from_pe(args.target)
    except FileNotFoundError as exc:
        print(f"error: cannot read {args.target}: {exc}", file=sys.stderr)
        return 2
    except Exception as exc:  # pefile raises its own exception types
        print(f"error: failed to parse PE {args.target}: {exc}", file=sys.stderr)
        return 2
    return _report(find_forbidden(names))


if __name__ == "__main__":
    raise SystemExit(main())
