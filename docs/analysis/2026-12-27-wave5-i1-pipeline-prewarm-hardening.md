# Wave 5 Track I1: Pipeline Prewarm Hardening and Narrowed Shader Cache Keys

- **Date**: 2026-12-27
- **Scope**: `G15` / `G29` (`hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm_store.h`, `annibalemetal_prewarm.inc`, `annibalemetal_device.inc`, `annibalemetal_device_caps.inc`; `hackios-xnu-userland/tools/mesa/air/air_metal_nircache.inc`; `tools/k90auto/build-air.py`)
- **Validation**: Host ASan+UBSan C11/ObjC unit tests, mutation tests, and real iPhoneOS `arm64e` syntax checks; one K90 boot with replay counts in §3.1.

## 1. Problem Statement

The original `ANNHARV1` harvest/prewarm path in [annibalemetal_prewarm.inc](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm.inc) wrote raw AIR bitcode inline into one monolithic per-process `.harvest` file and loaded the whole file into memory on boot. That layout carried four operational gaps.

- **Crash-loop exposure**: No sentinel or quarantine existed around background pipeline replay, so a shader that crashed `air_to_nir` or `ir3` during startup prewarm could loop on every respawn of `backboardd` or `SpringBoard`.
- **Unbounded duplicated storage**: Shared system AIR libraries were copied once per pipeline and once per process with no deduplication, no total size cap, and no orphan or LRU eviction.
- **Foreground compile contention**: Prewarm ran at `QOS_CLASS_UTILITY` and only paused briefly for `commit_in_flight`, competing directly with foreground render and compute pipeline compilation.
- **Coarse NIR disk-cache invalidation**: [air_metal_nircache.inc](../../hackios-xnu-userland/tools/mesa/air/air_metal_nircache.inc) keyed `/private/var/db/annibale-nircache/` on the whole `libannibaleair.dylib` Mach-O `LC_UUID`, wiping all cached NIR entries whenever runtime-only files changed.

## 2. Clean-Room Design

Inspired conceptually by `tiann/iDroid`'s pipeline precompilation architecture, Track I1 splits storage and policy cleanly across the HackiOS Metal driver and Mesa AIR cache layers.

### 2.1 Content-Addressed Store and Compact Entries

[annibalemetal_prewarm_store.h](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm_store.h) and [annibalemetal_prewarm_policy.h](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_prewarm_policy.h) define a pure C11 store under `/private/var/db/annibale-pipeharvest` (overridable via `ANNIBALE_PREWARM_DIR`) with `0777` directories and `0666` atomic files for multi-UID processes.

| Path | Role |
|---|---|
| `blobs/<64-hex-sha256>` | Content-addressed AIR and stitch-node bitcode written once and verified by SHA-256 on read |
| `entries/<prog>/<64-hex-key>` | Compact `ANNHARV2` binary records holding metadata, shape, linked-node topology, SHA-256 blob refs, and FNV-1a checksum |
| `state/<prog>.current` | Atomic fsynced crash sentinel naming compiler ID, active entry key, and unique referenced blob digests |
| `state/<prog>.quarantine` | Atomic fsynced per-process quarantine (`air`, `entry`, `suspect`, `library` lines) |
| `cache-key` | Narrowed GPU identity (`air=<air_uuid>`, `drv=<drv_uuid>`) |
| `progress.<prog>` | Atomic replay status (`idle`, `running`, `done`, or `stopped` plus counters) |

### 2.2 Crash Isolation and Clean Exit Gate

Prewarm replay runs crash recovery before reading any entries, enforcing a strict write order and fail-closed error handling.

- **First crash**: A surviving `state/<prog>.current` adds the entry key to `entry` and each unique referenced blob to `suspect`, deletes the entry file, and unlinks `current` last. Sibling pipelines sharing the same blob continue to replay.
- **Second distinct crash**: A second distinct entry crashing while referencing an existing `suspect` blob promotes that blob to `library` and deletes all entries referencing it. Harvest checks quarantine before writing so quarantined entries and libraries do not re-enter the store.
- **Idempotency**: If recovery itself is interrupted after persisting `state/<prog>.quarantine` and before unlinking `current`, the entry is already in `q.entries` and is never re-struck against its blobs.
- **Fail-closed safety**: If writing `state/<prog>.current` or persisting `state/<prog>.quarantine` fails, prewarm aborts for that boot and leaves `current` intact rather than compiling unprotected.
- **Clean exit gate**: `rw_prewarm_shutdown()` (registered via `atexit` and called from `-dealloc`) stops new compiles and waits up to 500 ms for an active replay compile to unlink `current`, preventing false quarantine on normal process exit.

### 2.3 Bounded 3-Stage LRU Storage Pruner

`rw_prewarm_prune()` runs under a non-blocking `flock()` on `state/.prune.lock` with defaults of `128 MiB` high-water, `96 MiB` low-water, `7 d` old-orphan threshold, and `10 min` / `16 MiB` recent-orphan grace.

1. **Stage 1**: Unconditionally deletes unreferenced blobs older than 7 days.
2. **Stage 2**: Above 128 MiB, deletes remaining unreferenced blobs oldest-first down to 96 MiB while shielding up to 16 MiB of blobs younger than 10 minutes on the first pass (falling back to them only if still over 96 MiB).
3. **Stage 3**: If still above 96 MiB, evicts entries globally across `entries/*/*` in ascending `mtime` order and cascades deletion to blobs whose refcount reaches zero. Foreground pipeline cache hits refresh entry `mtime` once per boot via `rw_harvest_touch()`.

### 2.4 Background Scheduling and Narrowed Cache Invalidation

- **Priority and yielding**: `rw_prewarm_thread()` runs at `QOS_CLASS_BACKGROUND` and stops immediately if `<root>/stop` exists.
- **Foreground yield triggers**: `rw_prewarm_yield_if_busy()` yields in 2 ms slices whenever `commit_in_flight != 0` or `rw_fg_compile_active > 0`, tracked around foreground render and compute creation in [annibalemetal_device.inc](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_device.inc) and [annibalemetal_device_caps.inc](../../hackios-xnu-kernel/tools/userland-driver/annibalemetal_device_caps.inc).
- **Quarantine lifecycle**: `state/<prog>.quarantine` records `air <air_uuid>`. Kernel, OS, or driver-only updates keep quarantine and harvested entries intact; a new `libannibaleair.dylib` compiler build clears stale quarantine automatically.
- **Narrowed NIR disk cache key**: [build-air.py](../../tools/k90auto/build-air.py) hashes `MESA` version plus the 40-file transitive `NIR_COMPILER_FILES` subset (`libair` + `air_metal_nircache.inc`) into build-tree header `air_nircache_key.h` (`RWA_NIR_COMPILER_ID`).
- **Runtime cache-key fallback**: [air_metal_nircache.inc](../../hackios-xnu-userland/tools/mesa/air/air_metal_nircache.inc) validates and prefers `RWA_NIR_COMPILER_ID` and falls back to `LC_UUID` when unset or invalid, keeping NIR cache entries warm across runtime-only edits (`air_metal_copy.inc`, `air_metal_texture.inc`, `air_metal_bind.inc`, `air_metal_render_draw.inc`, `freedreno/*`, DRM).

## 3. Verification

- **`test-metal-prewarm-store.py`**: C11 ASan+UBSan (`-Wall -Wextra -Werror`) covering cross-process blob dedup, `ANNHARV2` round-trip, checksum/shape/SHA-256 tamper rejection, 1-entry and 2-strike library quarantine, idempotent double-crash recovery, and read-only fail-closed behavior.
- **`test-metal-prewarm-store.py` (eviction & scheduling)**: Covers compiler-ID quarantine reset vs driver-only preservation, 3-stage LRU pruning with touch survival, `progress`/`stop`, pthread foreground-compile yielding, and 4 source mutations.
- **`test-air-nircache-key.py`**: C11 ASan+UBSan verifying `RWA_NIR_COMPILER_ID` selection and invalid/missing `LC_UUID` fallback, plus Python tests proving runtime-only edits preserve `nir_compiler_id()` while compiler edits and Mesa version bumps rotate it.
- **Regression & real target compilation**: Existing Metal/AIR host tests plus real iPhoneOS `arm64e` `-fsyntax-only` checks on `annibalemetal.m` and Mesa 26.2.5 `air_metal.c`.

### 3.1 K90 replay on 2026-12-27

During `reuse-w6c-drx`, SpringBoard replayed 20 of 136 pipelines, found 115 in the cache and counted one entry as `bad`. Backboardd replayed 206 of 313 pipelines and found 107 in the cache. Neither process reported a quarantine. The `bad` counter covers several checks, including metadata parsing, blob loading and key comparison. The log does not identify which check failed.

Local logs are in `docs/analysis/local/w6c-drx/A/applib/pre.log` and `docs/analysis/local/w6c-drx/B/desktop/raw.log`. Both samples came from the same boot. Repeated cold boots remain to be verified.
