# BUILDING.md — START HERE: First-read guide for every AI agent and developer

> **MANDATORY FIRST READ FOR ALL AI AGENTS:** Read this entire file before inspecting other source files, making a plan, running commands, or editing either the Android port or its build/installer integration. Treat the verified handoff below as the starting checkpoint, then reconcile it against current source, branches and CI. Follow the assigned lane and maintain one shared, concise handoff here; do not repeat obsolete investigations.

This repository builds the Android bridge, diagnostic app, first-launch importer
and Windows installer preview. It does not contain the complete original-image
translation, runtime and GLES pipeline needed to reproduce the private playable
game. Current owner-reported results and limitations are in the [README](README.md).

## Agent handoff — verified checkpoint, 2026-11-26

Read this section first on every development run, then check the current Git
heads and open PRs. It is a compact source map and release-critical plan, not
a promise of playable public builds. Update this section with new evidence;
do not create another progress log for each run.

### Large APK packaging (Android builder)

[Issue #4](../../issues/4): `LargeZipFile: Central directory offset would require ZIP64 extensions` occurs while the builder finalizes the unsigned game APK, before signing or installation. CPython 3.12 switches to ZIP64 above a central-directory start offset of 2,147,483,647 bytes. This offset measures the bytes already written to the output archive, not the donor IPA size or the phone's free space. Keep `allowZip64=False`: the [Android APK signature verifier](https://android.googlesource.com/platform/frameworks/base/+/190d0468b09b74d8eaf254c9fc260943194ae748/core/java/android/util/apk/ApkSignatureSchemeV2Verifier.java) rejects ZIP64 APKs. [Commit `391ca8f`](../../commit/391ca8f) raises the writer cutoff while retaining classic ZIP. The resulting offsets still have to fit in classic ZIP after alignment and signing.

**Verified Dec 4, 2026:** The Android APK published for [v1.1.1](../../releases/tag/v1.1.1) (SHA-256 `0bce419e0ebc69885e39be4803ffd58ce3c5987aff12a5a79763b6ae96a6b85f`) matches its checksum, but its embedded packager is byte-for-byte the v1.1.0 version. It disables ZIP64 and uses the bundled stock 2 GiB cutoff; the tagged source override is not in that download. Extra stored movie copies increase APK size, but whether those copies pushed the issue reporter's build over the cutoff is not established. Use the Windows builder for large-build testing. The project recorded a Windows development APK over 2 GiB aligned and signed with Android SDK Build Tools 35.0.0 and launched to the runtime on a POCO; that does not verify the title screen or the Android builder.

**Release gate for the replacement Android builder:**

1. Rebuild from a pinned source revision that contains the classic-ZIP change. Use a new release version and publish the builder checksum and source revision.
2. Inspect the exact signed download before publishing. Verify the embedded writer uses the raised cutoff and still disables ZIP64. Test the final unsigned offset, alignment and v2/v3 signature verification; do not infer success from the release label, a source diff, or a checksum alone.
3. On a disposable ARM64 Android target, use the normal picker and the same verified iOS 1.4.2 donor to build, sign and install a game APK over 2 GiB. Record the builder and game APK digests, output size and unsigned central-directory offset. If the translator changed, test both a warm builder upgrade and a clean build so the old conversion cache cannot mask the change.
4. Test startup through the title screen separately ([issue #3](../../issues/3)). Preserve the working installation and saves. A successful package or launch to the runtime alone does not prove video playback or gameplay.

### Active work: restore 1.4.1 behavior in 1.4.2

- **Primary Android donor:** lawfully obtained **iOS 1.4.2 / iOS 1.4.2** (`ios-1.4.2`, ARM64 Mach-O `UnityFramework` SHA-256 `f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb`, IL2CPP `global-metadata.dat` v27 SHA-256 `d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250`, Unity 2020.3.30f1). The working 1.4.1 installation (`org.gosrecomp.renderertrial`) is a protected reference, not a target to rebuild or modify. `GoSSetup` defaults to iOS 1.4.2 while retaining Build 93 as a secondary profile.
- **Keep** verified import and save-safe startup, upright rendering with bloom,
  responsive input and working gameplay/save behavior. Compare exact source
  and packaged members first. Preserve verified iOS 1.4.2 effect-counter,
  SPFX atomics/mipmap, and stencil/shader fixes. Regenerate donor-specific inputs;
  never transplant build-93 binaries, offsets, compiled shaders, assets, saves, or
  macOS/Windows runtime.
- **Verify one change at a time.** Pin the donor, link and conversion inputs and
  signed APK. Require verified import, actual game presentation/title, repeat
  cold launches and warm resume, upright hub/world/HUD, responsive input,
  combat effects, stage clear and correct save reload on authorized isolated
  profiles. Test fresh tutorial separately from save migration and protect the
  original installs and saves. Observe bounded windows of
  consecutive presentations during idle, non-combat movement, menus/hub,
  transitions and combat. Do not require an attack trigger. Record numeric
  brightness and frame identity; missing frames and host-only checks are not passes.
  Record which 1.4.1 behaviors are retained, restored or still unmatched.
- **Browser-only review:** use available source and receipts, propose diagnostic
  diffs, and hand off local checks. Build, APK identity readback and live testing
  require an authorized local environment; a browser review cannot establish them.

### Historical build-93 reference

- **Baseline Android donor:** lawfully obtained iOS 1.4.1/build 93, ARM64 Mach-O
  `UnityFramework`, IL2CPP metadata v27, Unity 2020.3.30f1. The private runtime
  uses the matching Android player and NDK r19; the public diagnostic build
  uses the newer SDK/NDK specified below. Do not substitute the macOS 1.4.2
  image, Windows x64 offsets, D3D shaders or upstream hooks.
- **Owner-reported device checkpoint:** startup, title/save selection,
  tutorial/stage gameplay and a self-contained APK that imported 7,599 files
  and loaded an existing save. Hub, world and dialogue orientation corrected
  by a scene-bundle post-processing change; HUD upright, bloom retained.
  Faint ghosting, actual SPFX rendering and wider gameplay QA remain open.
  This is stronger evidence than a host fixture, but is not an independent
  cross-device or full-campaign verification.
- **Cross-device startup:** an additional ARM64 tester saw preparation at
  about 2,600/7,599, then a persistent black screen. That is not proof that
  import stopped at that count, Unity drew a frame, or GPU/page size caused
  the failure. Require exact candidate identity and stage-specific evidence.
- **Private inputs:** the custodian's existing Drive workspace contains the
  original IPA, separately extracted executable/metadata, private conversion
  source, M1 outputs, and a roughly 2 GB beta APK in Builds. Folder and file
  metadata were located; the APK download exceeds the connector's 256 MiB
  limit, so the complete APK's bytes/hash/internal contents were not read.
  Do not retry the same oversized transfer or publish private file links.
  Use authorized smaller files and custodian-local build outputs.
- **Public source/CI & verified local updates:** integrated PR
  [#62](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android-ARM64/pull/62)
  (`fix/private-native-page-alignment`), `fix/startup-lifecycle-watchdog`,
  and `qa/diagnostic-identity-guard` into `main`. Added pre-extraction cache
  storage preflight (16 MiB reserve) and non-empty `UnityFramework` checks in
  `PrepareActivity.java` / `BootstrapActivity.java`, plus post-resume
  `SurfaceView` attach and first-draw tracking (`unity_surface_not_observed_15s`)
  in `GameRuntimePolicy.java`, and constrained `zipalign -p 4` fallback in
  `gos_setup/controller.py` to compressed 16 KiB ELF APKs. An external private
  BuildForge-powered original-image provider (iOS 1.4.1 build 93) produced a
  fresh signed `org.gosrecomp.android` APK (`7,599` payload files, static
  `libc++` in `libSPFXUnityPlugin.so`, passing both 4 KiB / 16 KiB `PT_LOAD`
  and `DT_NEEDED` static audits); BuildForge `pipeline_state.json` flush
  throttling reduced `prepare_asset_bundles` (`7,585` bundles) from `739.58s`
  to `233.03s` (`899.68s` cold vs `383.01s` warm end-to-end provider build).
  Real Android GLES3 SPFX particle rendering, external F7 device log capture,
  residual ghosting checks and full-campaign gameplay QA remain open.
  CI never establishes full gameplay.

### Read-only trial on an authorized Android target

With the candidate APK on the computer and one authorized ADB target connected,
run `python tools/read_installed_candidate.py "path/to/GoSRecomp.apk"`. Use
`--adb` to select platform-tools and `--serial` to select among connected targets.
The command reads the installed base APK digest and Android platform properties.
Exit 0 means the bytes match, 1 records a mismatch, split install or absent
package path, and 2 means the readback failed. The JSON can be kept privately.
Verify the transferred file separately and record the install result, actual
first game frame, title, control response and save reload for that attempt.

The locally verified V2 provider candidate is 2,008,473,889 bytes, SHA-256
`a50bf2e6d6b9ad730c8bbd8b85f99287f9487d8493cd3a46dd04d046f7542064`,
package `org.gosrecomp.android`, version `1.4.1-recomp` (code 1).
Its v2/v3 signatures, 10 native libraries, 4/16 KiB ELF checks and 7,599
indexed payload hashes passed static checks. A separate older candidate has
digest prefix `a78df1e4`. F7 transfer, installed identity, and first-frame
observations are still required to attribute the reported failure.

### Source-to-APK map

| Phase | Existing implementation / evidence | Required next integration |
|---|---|---|
| Authenticate/extract donor | `installer/gos_setup/donor.py`; private executable + metadata available | Preserve source hashes, archive bounds, private extraction; no original code/data in Git |
| Analyze/translate | Private `tools/analysis/function_table.py`, `tools/recomp/{registration_tables,lsda,classify_types,arm64_recomp,gen_bridges,icall_targets,gen_icall_imports,gen_libc_imports,match_runtime,align_object}.py` | Use build 93 as a workflow reference; authenticate iOS 1.4.2 function tables, runtime/helper mapping and imports independently; the inspected `translate_gameassembly.sh` is **macOS 1.4.2**, not a valid Android command |
| Native runtime | Private `recomp/runtime/`, `recomp/androidbuild/build_m1_libil2cpp.py` + registration/import glue, compatible Unity Android runtime | M1 script compiles libil2cpp/GC/zlib/glue with a timestamp-only cache and up to 12 workers, but includes M1 stubs and does not build the full translated runtime. Recover actual M2 link inputs; use fingerprinted build scheduling, strict symbol closure, genuine ARM64 ELF and actual boot checks |
| Graphics | Private `tools/shaders/convert_shaders_gles3.py`, `msl2gles3.py`, `convert_shaders.py` codec and `msl2hlsl.py` parser | Reproduce paired Metal-to-GLES3 variants, Unity serialized platform and scene-bundle correction from exact donor; verify compile/link, draw-use and scene orientation, not just shader counts |
| Effects | Private `plugins/spfx/spfx_stub_android.cpp` and upstream `spfx_host.cpp`, `spfx_gl.cpp`, `gl_d3d11.cpp`, generator tools | Stub exports 59 plugin entry points plus Unity load/unload; most render operations are no-ops. Implement/link real Android GLES effects and preserve GL state; don't treat D3D11 backend or stub ABI closure as rendered effects |
| Private APK | `tools/local_checkpoint/build.py`, `GameApplication.java`, `PrepareActivity.java` | Existing builder needs a prior verified APK, Unity export, asset manifest and staged/converted files; packages, hashes, aligns and signs them. It is a **repackager**, not an original-image builder. Retain working checkpoint for regression, not as a hidden public-provider dependency |
| Public setup | `installer/gos_setup/{controller,provider,apk,signing,process}.py`, [provider protocol](installer/PROVIDER_PROTOCOL.md) | Supply real trusted original-image provider: verified request -> fresh unsigned self-contained APK + request-bound result. Preserve controller-owned signing, package identity, complete payload and ELF checks |
| Android startup | `android/bootstrap/` plus private launcher above | Integrate the intended launcher into actual playable candidate and test first install, warm boot, activity recreation, retry, save preservation and first real Unity frame |

The external private provider now produces a signed candidate. The repository
alone still lacks its full translation, native runtime and asset inputs.
Validate a clean build with those prerequisites and verify the resulting
candidate on-device before enabling a default provider. The
upstream Windows README/BUILDING guide and historical M1/M2 progress notes
are references, not current Android build instructions. Do not restart
translation merely because a historical log marks M2 incomplete.

### Runtime and packaging boundaries

- Private `GameApplication` sets `GOSR_GAME_IMAGE` to the app-internal
  `UnityFramework` before game initialization. `PrepareActivity` imports
  the executable internally and game assets under app-specific
  `files/data/cache`, then launches `UnityPlayerActivity` only when
  preparation succeeded and the activity is resumed/focused.
- Both the private checkpoint and public bootstrap consume
  `assets/gos-index.tsv` and `assets/gos-payload/`. Their importer/launcher
  implementations are distinct: changes to the public bootstrap AAR alone
  do not repair an already installed private APK.
- The public provider contract requires `org.gosrecomp.android`,
  `org.gosrecomp.bootstrap.BootstrapActivity`, ARM64-only release
  libraries, and the complete payload. Preserve the separate private
  package and existing signer; no forced migration or downgrade.
- Diagnose F7-like failures in order: exact APK/manifest/ABI/ELF and ZIP
  alignment; storage/index/copy/hash completion; launcher claim/focus and
  handoff; native loading and Unity initialization; GLES context; actual
  first frame/title. `GoSStartup` handoff/resume and a watchdog timeout
  are lifecycle evidence, not rendered-frame evidence. A page-size check
  cannot repair a library or prove that page size caused this failure.
- Graphics: retain scene-specific Uber correction and bloom; a global
  vertical flip can break the already correct gameplay or UI. Track producer
  render-target coordinates, shader variants and consumer sampling for
  ghosting. Validate real SPFX draw/update and touch/controls separately.
- Upstream Windows release notes provide hypotheses only: 60 Hz timing
  affects combat, per-camera effect orientation matters, animation-bundle
  lifetime affects hub/roster, and a shader constant-slot conflict affected
  Chapter IX. Validate each against Android's exact iOS donor before
  applying any fix or claiming equivalence.

### Shared BuildForge work

[BuildForge](https://github.com/Tralalerotralala-png/BuildForge) main
`08e769c` merges PR
[#16](https://github.com/Tralalerotralala-png/BuildForge/pull/16)
and PR [#17](https://github.com/Tralalerotralala-png/BuildForge/pull/17) plus
`fix/android-elf-page-compat`, `pipeline.py` (hardware-aware multi-stage
`PipelineRunner` with throttled state persistence, NDK/toolchain detection,
structured compiler/linker diagnostics and APK ELF page auditing), and
`updater.py` (`SecureUpdater` with manifest/version/downgrade checks, isolated
staging, active-build lock guard, deferred handoff, interruption recovery and
rollback), passing all 4 CI matrix jobs (`45820654560`).

Reuse generic resource-budgeted job admission, strict dependency
fingerprints, cancellation and phase timing for translation, compilation,
asset conversion and package verification. Keep game-specific policy in
GoS. Measure CPU/RAM/I/O and cold/warm durations; bounded parallelism is not
a guaranteed speedup. Never replace mandatory verification with mtime-only
cache reuse, trust a self-reported digest, or parallelize device writes.
Avoid competing writers: one trusted provider owns its isolated output,
one process owns signing/activation, and only an explicit authorized
device installation can change the phone.

### Release-critical next steps (in order)

1. **Provider:** authenticate the iOS 1.4.2 iOS 1.4.2 donor, pin the link and
   conversion inputs and produce a fresh candidate under protocol v1. Reuse
   the audited build-93 workflow, not its binaries or assets. Use BuildForge
   for generic acceleration; keep the working APK immutable.
2. **Compatibility/startup:** incorporate reviewed lifecycle and native
   page-size checks into the actual playable candidate. Collect sanitized
   milestones on the affected and known-good devices, locate the first
   failed stage, and verify clean/warm launch and real first frame. No
   speculative GPU or memory-page workaround.
3. **Gameplay/rendering:** verify upright hub/world/HUD, text and touch,
   eliminate residual ghosting, real SPFX and secondary shader defects;
   verify timing, tutorial, stage clear/transitions, save reload, pause/resume
   and representative later campaign stages.
4. **Distribution:** reproducible original-image build, self-contained
   payload, stable signer and save-safe installation; verify BuildForge
   update trust, staged activation, interruption and rollback; pass clean
   Windows and cross-device Android tests before calling either stable.

On each run, fetch current main/PRs, choose one highest-impact unblocked
task, implement and test it, reconcile failures, and record exact commit,
test scope and observed outcome. Coordinate nonoverlapping lanes. Use
host/static, Android compilation, owner-reported device and independent
device evidence as separate labels. Never equate a triggered automation,
a fixture test or an unchanged APK with a finished feature. Maintain
privacy, source-only Git, zero cost and explicit installation consent.

## Android diagnostic and importer

Android sources and Gradle configuration live in `android/`: `app/` is the
diagnostic APK, `bridge/` is the native Unity bridge, `bootstrap/` is the optional
first-launch importer, and `sample/` is the Unity host project. The Gradle project
IDs remain `:app`, `:unity-host-plugin` and `:android-bootstrap`.

Use JDK 17, Gradle 8.9, Android SDK 35, build-tools 35.0.0,
NDK 27.2.12479018 and CMake 3.22.1. Set `ANDROID_HOME` to that SDK.
From the repository root:

```bash
bash tools/build_all.sh
gradle -p android --no-daemon :android-bootstrap:assembleDebug
```

The first command builds and audits the diagnostic APK, instrumentation APK and
Unity bridge AAR. The second builds the optional bootstrap AAR against the Android
SDK. Neither command runs Unity Editor or establishes gameplay. See the
[bootstrap guide](android/bootstrap/README.md) for private integration and device
acceptance checks.

## Host checks

Use Python 3.12, a C++17 compiler, CMake, Ninja and JDK 17. In a Bash shell:

```bash
cmake -S tests -B build-host -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-host
ctest --test-dir build-host --output-on-failure
PYTHONPATH=installer python -m unittest discover -s installer/tests -v
python3 android/bootstrap/tests/run_host_tests.py
python3 -m unittest discover -s tests -p 'test_bootstrap_manifest.py' -v
```

These checks use synthetic fixtures. The Java host runner uses `javac --release 8`;
its optional `--host-api` mode is not Java 8 API or Android SDK verification.
Additional source-contract and integration suites run in the Android workflow.

## Windows installer

The [installer guide](installer/README.md) covers source launch, native drag-and-drop,
PyInstaller packaging and dependency notices. Build the Windows executable on
Windows with the pinned dependencies. Its runtime check requires a desktop
session; it opens a hidden window and captures no media.

The preview has no enabled default game build provider. The
[provider protocol](installer/PROVIDER_PROTOCOL.md) and
[release gates](docs/installer-release.md) describe what is still needed.
An existing private APK is a rollback or repackaging input, not evidence of a
reproducible build from an original IPA.

## Private full-runtime work

The **active target is iOS 1.4.2 iOS 1.4.2 to Android ARM64** (Unity **2020.3.30f1**,
IL2CPP metadata **v27**). Authenticate its exact Unity, metadata, native objects and
toolchain before linking. The historical build-93 Unity 2020.3.30f1/NDK r19 reference
(`org.gosrecomp.renderertrial` untouched rollback baseline) and public diagnostic
NDK are not a iOS 1.4.2 contract. Do not substitute macOS/Windows assumptions.

Preserve these development rules:

- Keep the tree minimal: maintain one README and a combined build guide/release history.
  Put run-specific evidence in CI artifacts, use Git history for retired code,
  and remove superseded files with their references instead of adding archives.
- Keep execution and evidence text-only. Do not open, capture, analyze or attach
  screenshots, images or videos; use source, numeric probes, compiler output,
  sanitized logs and written owner observations.
- Keep original archives, extracted assets, translated game code, proprietary
  binaries, Unity distributions, signing keys, private logs and device identifiers
  outside public Git and CI. Retain applicable upstream and dependency notices.
- Preserve the tested APK **and matching payload**, source, signing identity and
  saves as the private rollback baseline. Build candidates into separate new
  outputs. Do not overwrite the baseline, uninstall the existing app or clear data.
- Device installation requires the owner's explicit target and authorization.
  Verify package, signer and version before an update; test using a separate save.
- Separate host/static checks, actual Android builds, owner-reported device results
  and independently observed tests. Do not infer gameplay from diagnostics, rerun
  proven baselines just to increase counts, or raise readiness percentages from
  planning alone. Fix available source; state the precise blocker when it is absent.
- Keep the existing zero-cost budget. Use authorized local licensed tools already
  available; do not purchase tools or licenses.

The current rendering checkpoint has corrected the inverted world while retaining
upright HUD and bloom. Remaining ghosting, SPFX, secondary shaders, touch, saves,
stage progression and wider device compatibility still require candidate-specific
testing. Preserve working transforms and fix only a demonstrated rendering boundary.

## Release history

### v0.2.0-beta.1 — iOS 1.4.2 (iOS 1.4.2) v7.2 Baseline & GoSSetup Overhaul

- **GLES 3.0 SPFX & Open/Foggy-Stage Flicker Fix (`v5`–`v7.2`):**
  - Replaced the SPFX stub with the recompiled 6,438-function GLES 3.0 native runtime (`spfx_color_source.h`, `spfx_parameter_pair.h`, `spfx_stencil_scope.h`, `ios142_gl_isolation.py`), all **168/168** ARM64 exclusive-atomic sites upgraded to thread-local hardware CAS (`spfx_exclusive_monitor.h`, `ios142_all_atomics.py`), and GLES 3.0 `GL_TEXTURE_MAX_LEVEL` mipmap-completeness protection (`spfx_mipmap_guard.h`).
  - Integrated GLES 3.0 shader pipeline parity (`S-1`–`S-8`: `msl2gles3.py` and `convert_shaders_gles3.py`), staged `UnityPlayerActivity` 60 Hz display mode lock (`gosLockDisplay60Hz`), and 4K/16K `PT_LOAD` ELF + `DT_NEEDED` audits (`tools/verify_unity_native_deps.py`).
  - Captured sanitized ARM64 Android device QA receipt (`7599` payload files, `0` embedded saves): bounded Ch1-1 Forest window averaged `57.96 fps`, `shaders_ok=416 fail=0`, `programs_ok=208 fail=0`, `0` genuine GL errors.
  - Known open items tracked in [RELEASE_NOTES.md](RELEASE_NOTES.md): mid-session Bluetooth headphone BGM mute (deferred; connect before launch), independent BlueStacks/Adreno/late-campaign QA receipts, and 12 deferred Metal-only PostProcessing `ComputeShader` assets.
- **GoSSetup iOS 1.4.2 & Retro Pixel-Art Overhaul:**
  - Focused `DonorPolicy` / `provider.py` / GUI copy / packaged `README.txt` cleanly on **iOS 1.4.2 (iOS 1.4.2)** while preserving dual-profile detection.
  - Overhauled `installer/GoSSetup.py` / `installer/gos_setup/{gui,pixel_art}.py` into a DPI-aware retro early Castlevania gothic pixel-art interface using pure-Python procedural `tk.PhotoImage` / `tk.Canvas` artwork (zero external image files, `requirements-build.txt` unchanged).

### Unreleased - Game integration and startup

- Reuse a single 128 KiB preparation buffer without skipping SHA-256 checks, and share the bounded payload index parser across launchers.
- Add `GoSStartup` preparation, Unity handoff and lifecycle milestones; these are diagnostics, not evidence of a visible frame.
- Declare Android game classification, keep the screen awake during foreground play and preparation, and use optional Android 13+ loading-state hints.
- Avoid redundant metadata checks and unchanged verification-cache writes; retain shared preparation work across Activity recreation.
- Compile launcher sources against Android SDK 30 and 35 and verify the manifest contract.
- Validate BuildForge Windows release-candidate harness (`bac97a7`, CI run `45933257832` green), API-26 NDK symbol stub closure audit (`tools/verify_unity_native_deps.py`), and APK alignment/receipt checks (`installer/gos_setup/{apk,controller}.py`).
- Promoted reproducible original-image build (`v3.3` with real SPFX GLES3 and clean shader orientation, `org.gosrecomp.android`, `gos-android-original-image` `1.4.1-bf07`, APK `2,019,238,177` B, SHA-256 `3b0766c6c2cae1f65a3821adfbf57a2197b152e15474e7ab4776ed3a71714a13`, receipt HMAC `bb1329ef6563a0989a26dcc0c5511c839395f3a033d300d3635b9654e98fa70f`) passed static 4K/16K ELF & API-26 dependency audits and live verification across two cold starts on both an Android 16 ARM64 handset (`3.69-3.72%` legacy jank, `59.0-60.5 FPS`, `[SPFX-GLES3] render_event: shaders_ok=24 shaders_fail=0 programs_ok=12 programs_fail=0 textures=18 instances=35 render_events=3300 draws=18039 vertices=652104`, saves preserved, `0` crashes) and BlueStacks Pie64 (`331-336` frames, `0.60-0.91%` jank, `0` crashes):
  - **Shader inversion & ghost-image fix:** Removed the legacy `world_uv.py` (`flip_uber=True`) patch from the provider (`globalgamemanagers.assets` and `package_7e971*.ab`). `PostProcessLayer.ApplyFlip`/`ApplyDefaultFlip` + `SystemInfo.GetGraphicsUVStartsAtTop()` already output upright `_UVTransform = (1, 1, 0, 0)` on Android GLES3 and `msl2gles3.py` already normalized `Copy`/`CopyStd`/`Bloom`/`DepthOfField`; `flip_uber=True` on only `Uber._MainTex` inverted the world relative to `_BloomTex`. Static shader scan confirms `0` `_gos_world_vflip` and `0` Metal vertex Y-flips across all `Hidden/PostProcessing/*` shaders.
  - **SPFX GLES3 runtime fix:** Registered and patched the 6 `CLASS.STANDARD` non-lazy `__DATA,__data` GLES extension pointers (`0x4c86500..0x4c86528`: `_glBindVertexArrayOES`, `_glGenVertexArraysOES`, `_glDeleteVertexArraysOES`, `_glMapBufferRangeEXT`, `_glMapBufferOES`, `_glUnmapBufferOES`) in `spfx_android_gles3.cpp` to core OpenGL ES 3.0 calls via `CallImport`, eliminating the `v3.2` indirect jump fault in `f_f66520`.

Source-only candidate (`v3.3` SPFX GLES3 + shader-aligned build verified on BlueStacks Pie64 and local ARM64 Android 16 handset; F7 external handset confirmation & full-campaign visual/gameplay signoff remain open). Existing package identity and save paths remain preserved.

### Unreleased — Windows installer preview

- Portable Windows app with native IPA drag-and-drop, supported-image checks, local build-provider orchestration and explicit device installation controls.
- Persistent local signing identity and APK/payload validation; optional Android first-launch importer.
- Windows source and frozen runtime checks, synthetic regression tests, dependency notices and package checksums.
- Android modules and Gradle configuration grouped under `android/`, with existing module IDs and output filenames preserved.

The complete original-image-to-Android build provider is still missing. This preview cannot produce a playable game by itself. See the [installer guide](installer/README.md) and [remaining release gates](docs/installer-release.md).

### v0.1.0-beta.1 — Initial Android ARM64 Beta

Initial source-only prerelease of the unofficial Castlevania: Grimoire of Souls Android port, based on [BLSNCVS's GoSRecomp](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp).

#### Highlights

- Native ARM64 runtime, Android/Unity integration and diagnostic tooling.
- Local ARM64 device tests reached title/save selection, tutorial and stage gameplay.
- Core Metal-to-OpenGL ES shader conversion.
- Latest private checkpoint corrected inverted hub/world rendering while preserving upright HUD and bloom.
- Local standalone candidate installed and loaded an existing save.

#### Known limitations

- Residual post-processing ghosting and possible HUD/secondary shader issues.
- SPFX particle-effects integration incomplete.
- Touch, save reload, stage-clear and campaign regression testing pending.
- Broader Android device, GPU, OS and memory-page-size compatibility is unverified.
- Full-game results are owner-reported; CI validates source-only diagnostics, not full gameplay.

#### Release scope

This historical build-93 entry is a development-source prerelease, not an installable full-game release. No proprietary game payload or private standalone APK is included. The iOS 1.4.2 direction and release gates are above; this tree alone does not reproduce the private full build.

Please report bugs with device model, OS, GPU, build identifier, reproduction steps and sanitized evidence. Do not post original game files, personal identifiers or save contents.

Independent fan project; not affiliated with Konami, Apple or Unity. Upstream credit and license information are linked in the README.
