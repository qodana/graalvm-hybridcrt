#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.12"
# dependencies = ["pyyaml>=6", "pefile>=2024.8.26"]
# ///
"""Build + verify a HybridCRT-patched GraalVM from the pins in versions.yaml, then package it.

Runs on Windows — inside the builder container in CI, or directly on a Windows host that already
has mx + a labsjdk + MSVC (e.g. the wingolem spike host, for pre-CI validation).

Flow (matches the proven Phase 0 sequence):
  resolve vcvars -> validate installed toolset == msvc.toolset (if pinned) -> clone oracle/graal,
  checkout graal.sha, `git apply --check` then apply the HybridCRT patch -> `mx build` substratevm
  -> native-image a sample -> assert zero vc* imports (pefile) + runtime smoke -> package under
  a top-level graalvm/ dir with the CE license + patch bundled.

Env knobs: VCVARS64 (override vcvars path), PLAN_A_SCRATCH (scratch dir, default C:\\scratch).
NOTE: the graal clone strategy below is a CI-tunable (full vs partial vs shallow) — partial clone
keeps the image/runner footprint down while preserving the history mx needs.
"""
import glob
import os
import pathlib
import shutil
import subprocess
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import check_imports  # noqa: E402
import msvc_env  # noqa: E402


def run(cmd, env=None, cwd=None):
    print("+", " ".join(map(str, cmd)), flush=True)
    # Resolve via the active PATH + PATHEXT so .cmd tools (mx, native-image.cmd) are found:
    # CreateProcess only auto-appends .exe and cannot launch .cmd/.bat directly, so route
    # those through cmd.exe. (git/javac are real .exe and run directly.)
    exe = shutil.which(str(cmd[0]), path=(env or os.environ).get("PATH")) or str(cmd[0])
    rest = [str(a) for a in cmd[1:]]
    prefix = [os.environ.get("COMSPEC", "cmd.exe"), "/c"] if exe.lower().endswith((".cmd", ".bat")) else []
    subprocess.run([*prefix, exe, *rest], check=True, env=env, cwd=cwd)


def find_vcvars() -> str:
    if os.environ.get("VCVARS64"):
        return os.environ["VCVARS64"]
    pf = os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    vswhere = pathlib.Path(pf) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
    out = subprocess.run(
        [str(vswhere), "-latest", "-products", "*", "-property", "installationPath"],
        capture_output=True, text=True, check=True,
    ).stdout.strip().splitlines()[0]
    return str(pathlib.Path(out) / "VC" / "Auxiliary" / "Build" / "vcvars64.bat")


def main() -> int:
    v = yaml.safe_load((ROOT / "versions.yaml").read_text())
    scratch = pathlib.Path(os.environ.get("PLAN_A_SCRATCH", r"C:\scratch"))
    scratch.mkdir(parents=True, exist_ok=True)

    # 1) MSVC env + toolset validation
    env = {**os.environ, **msvc_env.vcvars_env(find_vcvars())}
    # On Windows, subprocess resolves the executable name via the *parent* PATH, not env["PATH"].
    # cl.exe lives only on the vcvars-augmented PATH, so resolve it to a full path explicitly.
    cl = shutil.which("cl", path=env.get("PATH"))
    if not cl:
        sys.exit("cl.exe not found on the vcvars PATH")
    banner = subprocess.run([cl], env=env, capture_output=True, text=True).stderr
    pinned = (v.get("msvc") or {}).get("toolset") or ""
    installed = msvc_env.cl_banner_to_toolset(banner)
    if pinned and not msvc_env.toolset_matches(pinned, banner):
        sys.exit(f"TOOLSET MISMATCH: pinned {pinned}, installed {installed}")
    print(f"MSVC toolset: installed={installed} pinned={pinned or '(unset; probe-resolve me)'}", flush=True)

    # 2) graal: clone (partial), checkout the pinned commit, apply HybridCRT patch
    graal = scratch / "graal"
    if not (graal / ".git").exists():
        run(["git", "clone", "--filter=blob:none", "https://github.com/oracle/graal.git", str(graal)], env=env)
    run(["git", "-C", str(graal), "fetch", "--quiet", "origin", "tag", v["graal"]["tag"]], env=env)
    run(["git", "-C", str(graal), "checkout", "-f", v["graal"]["sha"]], env=env)
    run(["git", "-C", str(graal), "reset", "--hard", v["graal"]["sha"]], env=env)
    run(["git", "-C", str(graal), "clean", "-fdxq"], env=env)
    patch = str(ROOT / "patches" / "graal-hybridcrt.patch")
    run(["git", "-C", str(graal), "apply", "--check", "--recount", patch], env=env)
    run(["git", "-C", str(graal), "apply", "--recount", patch], env=env)

    # 3) build substratevm
    run(["mx", "build"], env=env, cwd=str(graal / "substratevm"))
    matches = [m for m in glob.glob(str(graal / "sdk/mxbuild/windows-amd64/GRAALVM_*/graalvm-*-java25*"))
               if pathlib.Path(m).is_dir()]
    if len(matches) != 1:
        sys.exit(f"expected exactly one assembled GraalVM, found: {matches}")
    graalvm = pathlib.Path(matches[0])
    print("GRAALVM:", graalvm, flush=True)

    # 4) native-image the sample, verify zero vc* imports, runtime smoke
    work = scratch / "verify"
    work.mkdir(exist_ok=True)
    run([str(graalvm / "bin/javac.exe"), str(ROOT / "samples/HelloWorld.java"), "-d", str(work)], env=env)
    run([str(graalvm / "bin/native-image.cmd"), "-cp", str(work), "HelloWorld", str(work / "HelloWorld")], env=env)
    exe = str(work / "HelloWorld.exe")
    bad = check_imports.find_forbidden(check_imports.imports_from_pe(exe))
    if bad:
        sys.exit(f"VERIFICATION FAILED: forbidden VC++ imports: {bad}")
    smoke = subprocess.run([exe], capture_output=True, text=True)
    if smoke.returncode != 0 or "hybridcrt-ok" not in smoke.stdout:
        sys.exit(f"SMOKE FAILED: rc={smoke.returncode} out={smoke.stdout!r}")
    print("VERIFIED: zero vc* imports + runtime smoke OK", flush=True)

    # 5) package under a fixed top-level graalvm/ dir, with license + patch bundled
    stage = scratch / "pkg"
    if stage.exists():
        shutil.rmtree(stage)
    stage.mkdir(parents=True)
    shutil.copytree(graalvm, stage / "graalvm")
    shutil.copy(ROOT / "THIRD-PARTY" / "GRAALVM-CE-LICENSE.txt", stage / "GRAALVM-CE-LICENSE.txt")
    shutil.copy(ROOT / "patches" / "graal-hybridcrt.patch", stage / "graal-hybridcrt.patch")
    out = ROOT / "build"
    out.mkdir(exist_ok=True)
    archive = shutil.make_archive(str(out / "graalvm-hybridcrt"), "zip", root_dir=str(stage))
    print("PACKAGED:", archive, flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
