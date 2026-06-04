#!/usr/bin/env python3
"""Windows MSVC environment helpers.

Pure parsers (parse_set_output, cl_banner_to_toolset, toolset_matches) are
unit-testable on any OS. vcvars_env and the CLI touch the OS and are intended
to run only on Windows.
"""

from __future__ import annotations

import re
import subprocess
import sys

# Pure parsers =====

_KEY_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_()]*$")
# cl.exe banner: "...Optimizing Compiler Version 19.MM.BBBBB for x64"
_BANNER_RE = re.compile(r"Version\s+(\d+)\.(\d+)\.(\d+)")


def parse_set_output(text: str) -> dict[str, str]:
    """Parse 'cmd /c "...vcvars64.bat" && set' output into a dict.

    Each KEY=VALUE line (CRLF tolerant) is split on the first '='. Only keys
    matching ^[A-Za-z_][A-Za-z0-9_()]*$ are kept (this tolerates keys such as
    'CommonProgramFiles(x86)' while dropping banner noise and malformed lines).
    """
    result: dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.rstrip("\r")
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        if _KEY_RE.match(key):
            result[key] = value
    return result


def cl_banner_to_toolset(banner: str) -> str:
    """Convert a cl.exe banner to an MSVC toolset version.

    From a banner containing "Version 19.MM.BBBBB" return "14.MM.BBBBB" (same
    minor and build, compiler major 19 mapped to toolset major 14). Raise
    ValueError if the banner has no recognizable 19.x.y version.
    """
    match = _BANNER_RE.search(banner)
    if match is None or match.group(1) != "19":
        raise ValueError(f"Cannot parse cl.exe banner: {banner!r}")
    return f"14.{match.group(2)}.{match.group(3)}"


def toolset_matches(pinned: str, cl_banner: str) -> bool:
    """Return True iff the toolset derived from cl_banner equals pinned."""
    try:
        return cl_banner_to_toolset(cl_banner) == pinned
    except ValueError:
        return False


# OS-touching helpers =====

def vcvars_env(vcvars_bat: str) -> dict[str, str]:
    """Run the given vcvars batch file then 'set', returning the env dict.

    Touches the OS (Windows only); not unit-tested. The command is passed as a
    single string (not a list): on Windows a list invocation routes through
    list2cmdline, which backslash-escapes the inner quotes around the .bat path
    into `"\\"...\\" && set"` — cmd cannot parse that, so vcvars never runs. A
    string command line reaches CreateProcess verbatim, so `cmd /c "<bat>" && set`
    parses correctly even with spaces/parens in the path. On failure the captured
    output is surfaced (vcvars errors otherwise vanish behind a bare exit code).
    """
    completed = subprocess.run(
        f'cmd /c "{vcvars_bat}" && set',
        capture_output=True,
        text=True,
    )
    if completed.returncode != 0:
        raise RuntimeError(
            f"vcvars failed (exit {completed.returncode}) for {vcvars_bat}\n"
            f"--- stdout ---\n{completed.stdout}\n--- stderr ---\n{completed.stderr}"
        )
    return parse_set_output(completed.stdout)


def _cl_banner(env: dict[str, str]) -> str:
    """Invoke cl.exe under the given environment and return its banner text.

    cl.exe with no arguments prints its banner to stderr.
    """
    completed = subprocess.run(
        ["cl"],
        capture_output=True,
        text=True,
        env=env,
    )
    return completed.stderr + completed.stdout


# CLI =====

def _validate(pinned: str, vcvars_bat: str) -> int:
    import os

    env = dict(os.environ)
    env.update(vcvars_env(vcvars_bat))
    banner = _cl_banner(env)
    if toolset_matches(pinned, banner):
        print(f"OK: cl.exe toolset matches pinned {pinned}")
        return 0
    try:
        actual = cl_banner_to_toolset(banner)
    except ValueError:
        actual = "<unparseable>"
    print(
        f"MISMATCH: pinned {pinned} but cl.exe reports {actual}\n"
        f"banner: {banner.strip()}",
        file=sys.stderr,
    )
    return 1


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if len(argv) == 3 and argv[0] == "validate":
        return _validate(argv[1], argv[2])
    print(
        "usage: msvc_env.py validate <pinned-toolset> <vcvars64.bat>",
        file=sys.stderr,
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
