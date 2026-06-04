# NOTICE

This repository's original code (scripts, workflows, Dockerfile) is licensed under **Apache-2.0** (see `LICENSE`).

It builds and redistributes a **modified GraalVM Community Edition**, which is licensed under **GPLv2 with the Classpath Exception** (see `THIRD-PARTY/GRAALVM-CE-LICENSE.txt`). The sole modification is `patches/graal-hybridcrt.patch` (the HybridCRT linker change from QD-14840): it switches SubstrateVM's Windows link from `/MD` to `/MT` while keeping UCRT dynamic, so binaries produced by the resulting `native-image` carry **no `vcruntime140*.dll` dependency**.

The Classpath Exception applies to binaries produced by the `native-image`, so consumers' application code is unaffected by the GPL. Each release artifact bundles `GRAALVM-CE-LICENSE.txt` and the patch for GPL compliance.

Upstream: https://github.com/oracle/graal
