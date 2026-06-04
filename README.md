# graalvm-hybridcrt

Builds a **HybridCRT-patched GraalVM Community Edition** (JDK 25 line) and publishes it as a versioned GitHub Release. Native-image binaries produced with this GraalVM link the MSVC runtime **statically** (`/MT`) while keeping UCRT dynamic — so they run on a clean Windows host (Win10 1803+ / Server 2016+) with **no `vcruntime140*.dll` sidecars**. Consumed by `qodana-kotlin-cli` to ship a single-file `qodana.exe`.

## What it is

A ~10-line patch to SubstrateVM's `CCLinkerInvocation.java` (`patches/graal-hybridcrt.patch`, from QD-14840) plus a pinned Windows build environment. **No OpenJDK rebuild** — only `mx build` of substratevm.

- **Pins** live in `versions.yaml` (the single source of truth): the GraalVM release tag, the labsjdk, `mx`, the MSVC toolset, and the builder base image. Dependent fields (graal SHA/version, labsjdk URL/sha256) are maintained by `scripts/sync_versions.py`.
- **Versioning:** releases are tagged `v<graal>-msvc.<toolset>.<rev>` (e.g. `v25.0.2-msvc.14.44.35207.1`), ordered GraalVM-then-`<rev>` via Renovate `regex:` versioning. The MSVC toolset is shown for traceability; ordering is driven by `<rev>`, which bumps on every input change.

## Cadence (Renovate-driven)

Renovate tracks the real release tags — `graal-*` (GraalVM CE) and the bare `X.Y.Z+B-jvmci-bNN` labsjdk releases — and opens a PR when one moves; a `postUpgradeTasks` hook runs `sync_versions.py` so the dependent pins update in the same PR. CI verifies the PR (including a `common.json`↔labsjdk match gate); merge publishes a new release. `mx` is a manual pin re-set alongside GraalVM (it has no clean release tags). The base-image digest is Renovate-tracked but CI-gated: a digest newer than the runner's kernel fails its own PR and stays unmerged.

## Local reproduction

The builder image is the canonical environment. On a Windows host with Docker:

```pwsh
docker pull ghcr.io/qodana/graalvm-hybridcrt-builder:<tag>
docker run --rm -it --isolation=hyperv -v ${PWD}:C:\src ghcr.io/qodana/graalvm-hybridcrt-builder:<tag> uv run C:\src\scripts\build.py
```

Use `--isolation=hyperv` locally: Windows process isolation requires the container OS build to be ≤ the host's, which a dev machine may not satisfy; Hyper-V isolation lifts that. (macOS/Linux developers drive a Windows host — you cannot build Windows binaries without a Windows kernel.) CI on `windows-2022` uses process isolation with the base image pinned ≤ the runner UBR.

## License

The original tooling here (scripts, workflows, Dockerfile) is **Apache-2.0** (`LICENSE`). The redistributed GraalVM CE is **GPLv2 + Classpath Exception** (`THIRD-PARTY/GRAALVM-CE-LICENSE.txt`), bundled inside each release artifact along with the patch. See `NOTICE.md`.
