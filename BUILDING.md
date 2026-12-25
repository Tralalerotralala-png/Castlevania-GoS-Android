# BUILDING.md — GoS Android 1.4.2 handoff

This repository targets the owner-supplied iOS 1.4.2 IPA and
produces the Android ARM64 bridge, bootstrap importer, installer and clean-room
diagnostic tools. It does not contain the original game payload, donor archive,
translated game objects, signing keys or private Unity distribution.

## v1.1.10 builder handoff

Published builders display 1.1.10. Android builder code 120 produces game version
`1.4.2-recompv20` (120). Generate both resource templates with these game values.
Keep the v1.1.8 Windows aligner. See #33 for device feedback.

## v1.1.9 builder handoff

PR #34 changes both skip options. Builder code 119 produces game version
`1.4.2-recompv20` (120). Generate both resource templates with these game values.
Keep the v1.1.8 Windows aligner. See #33 for device feedback.

## v1.1.8 builder handoff

Based on PR #32 (`10d2ea9`). Both builders must display 1.1.8. The Android builder
uses code 118. Both game outputs must report `org.gosrecomp.android`,
`1.4.2-recompv19`, code 119. Regenerate both resource templates with
`android_template.py` using 119 and 1.4.2-recompv19, once with `--text-es31`
and once without. Follow the Windows staging and movie checks below.

## Black-box text [#23](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android/issues/23#issuecomment-7727484453) — candidate, F7 unverified

Both v1.1.7 builders generate `org.gosrecomp.android` version 118 (`1.4.2-recompv18`).
Android runs TextShaderProbe on a worker. Windows runs the same compiled probe through
ADB on the selected target and checks it again before installing an enhanced build.
The probe compiles and links a small sampler program and checks locations and unit readback.
A missing target or unsuccessful probe selects the baseline. The environment override below
is only for offline shader tests. Production builds use the probe result.
Only OpenGL ES 3.1/3.2 enables literal sampler locations and GLSL ES 3.10 in both stages of
TextMeshPro and TextMeshPro Fixed Distance Field. Unknown targets, ES 3.0 and Mobile stay
on GLSL ES 3.00. Both bundle caches include this choice. Core assets are reconverted.

Both builders use `build_gles3_bindings` then `msl2gles3.emit_pair_gles3`. Windows can
bundle Rust body rewriting and table writing. Android uses the mirrored Python fallback
without those extensions. The final declarations come from Python in either case.
After a single-member ZIP round trip of `assets/bin/Data/globalgamemanagers.assets`,
the full variant retained `_MainTex`, `_FaceTex`, `_OutlineTex` at units 0/1/2. Fixed
can use 1 for either face or outline, depending on the variant. Mobile uses only atlas 0.
The probe queries each location, sets the unit with `glUniform1i`, reads it back and
samples distinct colors. Unity's player binding code is unavailable here. High locations
alone do not prove a unit error. On a POCO X7 a separate v18 test APK showed a readable Crystal Drop banner, combo counter and enemy names. The F7 tutorial still needs testing.

Repeat from the builder environment with glslang on PATH. Set `$ipa` to the local original
IPA, `$scratch` to an empty temporary directory and `$targetGL` to the verified version
(synthetic profile string `OpenGL ES 3.2` for offline testing only).

```powershell
$env:PORTKIT_REQUIRE_GLSLANG='1'
python -m unittest discover -s tests -p test_builder_pipeline.py
python -m unittest discover -s tests -p test_shader_glslang.py
python tests/tmp_sampler_fixture.py android $scratch
$env:RUST_ANYTHING_MODE='old'
foreach ($gl in 'OpenGL ES 3.0', $targetGL) {
    $env:GOS_TMP_VERIFIED_GL_VERSION=$gl
    python tests/trace_tmp_asset.py windows $ipa
    python tests/trace_tmp_asset.py android $ipa
}
# With both native Python extensions on PYTHONPATH
$env:RUST_ANYTHING_MODE='new'
python -c "import gles3_rewrite_rs, shader_blob_rs, sys, runpy; sys.path.insert(0,'tests'); runpy.run_path('tests/trace_tmp_asset.py')" windows $ipa
Remove-Item Env:GOS_TMP_VERIFIED_GL_VERSION, Env:RUST_ANYTHING_MODE, Env:PORTKIT_REQUIRE_GLSLANG
# With Android NDK clang on PATH
clang --target=aarch64-linux-android26 tests/tmp_sampler_probe.c -o "$scratch/probe" -lEGL -lGLESv3
```

- Compiler: 17 builder and 2 shader tests passed, including cold/warm switching with a fixed fingerprint.
  glslang linked 100 distinct pairs from 136 entries per trace. Windows and Android tables
  matched in both modes. Windows Rust matched the Python candidate. Mobile stayed byte-identical.
- Host: ANGLE ES 3.0 sampled units 0/1/2 at locations 52/53/54 (white), Mobile red.
  Forcing 3.10 failed as expected. No running emulator tested.
- Phone: in a temporary wireless ADB directory run `./probe legacy.vert legacy.frag legacy`,
  `./probe candidate.vert candidate.frag candidate` and `./probe mobile.vert mobile.frag mobile`
  using only synthetic files. POCO X7 Mali-G720 ES 3.2 returned locations 0/2/1 then 0/1/2,
  units 0/1/2 both times, white/white/red and zero GL errors.

**F7 before/after** — use isolated test installs, identical disposable progress, language,
settings, driver and scene. Record Unity GL version and invalid-unit errors for both runs.
Check tutorial black boxes, an already readable label, stage banner, combo and victory text,
then quit and reload the disposable save. A baseline without the symptom is inconclusive.

## v1.1.5 startup and installation checks

Both builders target `1.4.2-recompv17` (117). The importer change is `12d6627`, the emulator startup change is `61e99a6`, and `3626b47` includes the complete launcher in CI and the local checkpoint compiler. The v17 game needs to be rebuilt and installed for launcher fixes to take effect. Keep the installed signing key and back up saves first.

Run the emulator checks in [the release runbook](docs/RELEASE_RUNBOOK.md) before rebuilding both packages. Check the final resource data offset from the ZIP **local header**. Its padding can differ from the central directory. Keep each launcher build tied to its own signed APK and receipt.

## Earlier checkpoint — 2026-12-06

- Supported donor: iOS 1.4.2, Unity 2020.3.30f1, IL2CPP metadata
  v27. `UnityFramework` SHA-256 is
  `f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb` and
  `global-metadata.dat` SHA-256 is
  `d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250`.
- The accepted offline-patched framework alias is
  `7405318fbf7dd777b55243f4ca513020230edd60ccc907dee3d6d2d084f6c528`.
- Generated APK identity is `org.gosrecomp.android`, version name
  `1.4.2-recompv1` and later compatible updates increment only the final digit.
  The generated filename remains `GoSRecomp.apk`.
- Public release `v1.1.3` (`GoSRecomp-Android-1.1.3-Windows-x64.zip` + `GoSBuilder-Android-1.1.3-arm64.apk`) fixes the `providers/default.json` `profile_id` (`"ios-1.4.2"`, all 137 components verified via clean-folder extraction + `SetupController.capabilities()`), restores the `--result` CLI flag in `providers/default.json` ([#14](../../issues/14)), fixes compiled `.pyc` cache fingerprinting in `gos_android_ondevice.py` ([#15](../../issues/15)), mirrors D-pad input onto `m_flags_default` (`kFlagsDefault`), and strips non-dynamic symbol/string tables (`--strip-unneeded`) from `libil2cpp.so` (`543.6 MB` -> `450.1 MB`). See [Maintainer release & builder runbook](docs/RELEASE_RUNBOOK.md) before cutting or refreshing any release assets.
- The builder checks the owner image, prepares a self-contained APK, signs it locally, and offers explicit standard `adb install -r` USB installation.
- Current authorized POCO verification reached Unity and preserved Slot 1. The
  APK and save were intentionally left untouched during this source cleanup.
- The `feat/v1.1.2-fixes-and-hardening` branch removes deleted legacy CI test
  selectors, runs the active iOS 1.4.2/controller/readback/builder suites, and
  fingerprints every bundled shader translator before reusing an on-device
  AssetBundle cache.
- Android bootstrap now records `gos-payload.stamp` only after a complete
  verified import. The stamp is invalidated by an index SHA-256, size or
  modification-time change; a second unchanged launch skips payload hashing,
  while changed metadata falls back to stable full verification. Saves and
  removed index rows remain untouched. Missing-file preparation now authenticates
  bytes while streaming and avoids a redundant pre-move rehash; the importer
  uses a 1 MiB shared I/O buffer to reduce first-launch storage overhead on
  lower-end phones.
- The on-device AssetBundle translator reserves one CPU core and caps parallel
  conversion at six workers, reducing memory pressure and thermal throttling on
  two- and four-core phones while retaining the existing content-addressed
  cache.
- Both startup paths now include `Movie/AppleLogo/` and `Movie/Opening.mp4`.
  The opening adds about 44 MiB to a default build. Lucy and the monologues
  stay in the indexed payload only.

## Large APK packaging

For Windows packages built after #31, use the Windows SDK Build Tools 35.0.0
aligner. The v1.1.7 tool rejects a default 2,162,400,325-byte APK. After building
the updated provider and its manifest, run the command below with a new destination.
Package the resulting directory as `providers/`. Check the default build with
both skips off, since the smaller replacement clips can hide this failure.

```powershell
python installer/tools/stage_zipalign.py $sourceProviders "$sdk/build-tools/35.0.0" $newProviders
```

[Issue #4](../../issues/4): `LargeZipFile: Central directory offset would require ZIP64 extensions` occurs while the builder finalizes the unsigned game APK, before signing or installation. CPython 3.12 switches to ZIP64 above 2,147,483,647 bytes. Keep `allowZip64=False`: Android APK signature verification rejects ZIP64 APKs. The classic-ZIP writer cutoff is raised in the current source while retaining classic ZIP records; final offsets still have to fit after alignment and signing.

**Android builder verification and upgrade baselines (public downloads):**

| Release asset | SHA-256 | Embedded builder version / code |
| --- | --- | --- |
| [v1.1.1 replacement (832694813)](../../releases/tag/v1.1.1) | `1801527d137e1d2965f924d20696e11219f6d826ab54ad10e75f02141af1afae` | `1.0.1` / `101` |
| [v1.1.2 refreshed APK (841713207)](../../releases/tag/v1.1.2) | `2645446a434dcb5bc4fc3ab2c1447ff773a31cdd688bc207cbeb140286f0b6ee` | `1.1.2` / `112` |

Workflow `47361770334` and the Dec 4 classic-ZIP and APK v2/v3 checks apply to the **v1.1.1 replacement**, not the refreshed v1.1.2 APK. The refreshed v1.1.2 APK contains the builder version badge text and shares the earlier package ID and embedded signing certificate. These are artifact checks, not a device upgrade test. Verification of an on-device build over 2 GiB and subsequent title-screen startup remains separate.

**Current v1.1.3 downloads:** Android asset `843636164` embeds `1.0.1` / `101` without the in-window version badge; Windows asset `843636167` shows `1.1.2`. Use the exact archive or APK SHA-256 to identify these downloads in bug reports. The Android asset is not a normal in-place upgrade over builder code `112`. Do not clear builder data or uninstall to work around a downgrade; the builder's locally stored key may be needed to update an existing generated game. These checks do not establish an installed upgrade, full donor build, or gameplay.

## Controller labels and remapping (`v1.1.2` / `v1.1.3`)

The Android activity bridge forwards `SOURCE_GAMEPAD` and `SOURCE_JOYSTICK`
key/generic-motion events to Unity, and the native iOS 1.4.2 provider runtime
now pairs `tools/local_checkpoint/ios142_controller.py` with updated
`libSymbolImageBundleWrapper.so` (4x supersampled vector glyph labels) and
`libGCControllerBundleWrapper.so` (`_setControllerFamily`).

The public tree keeps only the iOS 1.4.2 symbol validator and private hook
emitter at `tools/local_checkpoint/ios142_controller.py`. It targets the iOS
1.4.2 profile only and maps Unity Input System standard controls back to the
game's trigger table, overrides `mvUiManager::IsJoystickSymbolImageEnabled` to
`true` on Android, invokes `callbackJoystickConnection(true)` on connect, and
handles button remapping in `outMenuGameSettingControlJoyStickInputCheck::Update`.

The Android builder also patches the converted legacy `InputManager`: every
`Submit*` axis keeps its existing keyboard/iOS binding and gains
`joystick button 0`, so the controller's bottom face button activates focused
menus and dialogs as well as gameplay. The `Horizontal`/`Vertical` UI axes also
gain the iOS-equivalent d-pad aliases (`7/5` and `6/4`) so focus can move before
Submit is pressed.
The generated C++ remains outside Git with the donor translation, and no donor
binaries, generated game C++, or private offsets belong in this repository.

Physical Android hardware verification (`1.4.2-recompv13`) confirmed **Gamepad
Info** button labels, live gameplay controls, and button remapping using a
**Nintendo Switch Pro Controller**; broader third-party controller coverage
remains ongoing. The new legacy-InputManager Submit alias still needs a fresh
APK install and focused-menu acceptance check on hardware.

## Optional WineDroid smoke testing

[WineDroid](https://winedroid.soham.sh/demo/) is an experimental compatibility
layer that runs selected Android apps in a browser or native desktop build. It
is useful for small Android UI and package smoke tests, but it is not a
replacement for a real ARM64 phone or emulator. The browser build does not
support Android native `.so` libraries, which the generated game APK needs.

Use WineDroid only with a tiny synthetic test APK or a non-game helper APK.
Never paste the iOS donor, `GoSRecomp.apk`, a generated game payload, saves, or
private runtime artifacts into the public demo. A WineDroid result is
supplemental evidence and cannot pass the device gameplay, GPU, save or release
gates.

## Source-to-APK boundaries

1. `installer/gos_setup/donor.py` authenticates the local IPA archive, ARM64
   Mach-O framework, metadata and bounded extraction.
2. `installer/gos_setup/controller.py` binds a request to a trusted local
   provider, audits the returned self-contained APK, signs it with the
   owner-local key and performs an explicitly selected ADB install.
3. `android/bootstrap/` verifies the packaged index and payload, imports only
   missing files, preserves existing data and hands off to Unity while resumed.
4. `android/bridge/` contains the source-only diagnostic/JNI contracts. These
   models are not a substitute for managed game code or a complete runtime.
5. The private provider supplies the translated ARM64 runtime, Unity Android
   player and owner-supplied assets at build time. Those inputs never enter Git
   or CI.

## Host checks

Use Python 3.12, JDK 17, Android SDK 35, build-tools 35.0.0, NDK
27.2.12479018, CMake 3.22.1 and Gradle 8.9:

```text
cmake -S tests -B build-host -G Ninja -DCMAKE_BUILD_TYPE=Release
cmake --build build-host
ctest --test-dir build-host --output-on-failure
PYTHONPATH=installer python -m unittest discover -s installer/tests -v
python android/bootstrap/tests/run_host_tests.py
python -m unittest discover -s tests -p 'test_bootstrap_manifest.py' -v
gradle -p android --no-daemon :android-bootstrap:assembleDebug
```

These tests use synthetic fixtures and do not establish full gameplay. Device
testing must record package identity, signer, actual Unity presentation, input
response and save reload separately from host results.

## Windows builder flow

### Portable-package boundary (release safety)

The `installer/tools/package_portable.py` path produces only the source-only
Windows installer preview. It intentionally excludes the original-image
compiler and trusted provider, so it now rejects complete-release ZIP names and
records `game_builder_included: false` and `donor_to_apk_verified: false` in
`BUILD_INFO.json`. Missing compiler/provider implementation is an engineering
dependency, not an authorization request. Do not relabel this artifact as a
complete builder until the full donor-to-APK path is actually packaged and
verified.

The native-link audit for the current local translation stage is **958 workspace
objects plus two NDK startup objects**, as supplied by the existing linker
response file. This is a build dependency, not a distributable game payload;
reconstruct it from the owner-supplied donor in a clean build directory before
publishing a complete builder.

1. Extract the matching `GoSRecomp-Android-*-Windows-x64.zip` into a new folder.
2. Run `GoSSetup.exe` and drop a lawfully obtained iOS 1.4.2 IPA. The
   provider's `ios-1.4.2` name is internal bookkeeping only.
3. Select **Check game file**, choose an output folder and select
   **Prepare Android APK**.
4. Select an explicitly authorized ADB device and choose **Install** only after
   the APK audit passes. The controller uses standard `adb install -r` for
   end-user USB installs and never uninstalls an app or clears data.

### Local developer/QA APK installation method

When doing rapid local developer/QA test installs over USB (outside `GoSSetup.exe`),
always push the ~2.5 GB APK first and invoke `pm install -r` locally rather than
using streamed `adb install -r`, which can hit USB transport resets or stalls:

```powershell
adb -s <device> push GoSRecomp.apk /data/local/tmp/gos-install.apk
adb -s <device> shell "pm install -r /data/local/tmp/gos-install.apk && rm -f /data/local/tmp/gos-install.apk"
```

The public source tree contains no game assets or complete private provider.
Release binaries may contain redistributable build tools and clean-room runtime
components, but never the original IPA, copyrighted game data, saves or keys.

## Release and privacy rules

- Keep source and CI artifacts free of donor archives, generated game C++,
  `libil2cpp.so`, object files, raw saves, screenshots, videos, device serials
  and credentials.
- Preserve the current APK and saves when testing upgrades; use a disposable
  profile for destructive experiments.
- Keep the package identity and signing flow stable; increase only the final
  compatible release digit.
- Record exact commit, test scope and observed device result in the handoff
  rather than inferring gameplay from compilation or lifecycle logs.
- Preserve upstream MIT notices and the clean-room boundary.

## References

- [Installer guide](installer/README.md)
- [Provider protocol](installer/PROVIDER_PROTOCOL.md)
- [Installer release gates](docs/installer-release.md)
- [Maintainer release & builder runbook](docs/RELEASE_RUNBOOK.md)
- [Android controller input notes](docs/android-controller-input.md)
- [Upstream GoSRecomp](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp)
# Mandatory release handoff check

Before changing a builder or publishing an APK, read the current `Agent Progress | Read First` document in the private Castlevania Google Drive workspace and record the exact source commit used for the build. Treat the Drive handoff and this file as one release checklist. Do not rely on an older local ZIP, cached runtime, or prior release notes.

## Builder identity and packaging gates

- The current game identity is `1.4.2-recompv20` with Android `versionCode=120`. Update both builder implementations and verify the final generated APK with `aapt dump badging`.
- The Windows builder's default identity is in `tools/builder/gos_builder.py`. The Android builder packages a nested `base_res.apk` inside `assets/runtime/android-runtime.zip`. Patch the inner `AndroidManifest.xml`, never the outer runtime ZIP bytes. Match the longest prior identity first so `recompv1` cannot accidentally match `recompv15` and corrupt the compiled string pool.
- The Android runtime base must be the game resource package. A builder-shell `base_res.apk` is invalid for donor-to-game conversion. Verify its manifest package is `org.gosrecomp.android` before packaging.
- After every builder rebuild, inspect the actual final artifacts, not only source or signatures. Run `aapt dump badging` on both generated game APKs, verify v2/v3 signatures, and open the APK with a ZIP reader.
- Test a fresh IPA conversion with each builder. For an upgrade test, use the same signing identity as the installed v15 package, run `adb install -r`, and verify the package version plus a readable save file after launch. Never clear the game package or save directory during this check.
- Clear only the Android builder's own cache when testing a fresh runtime. A stale `files/runtime/android-runtime.zip` can hide a broken packaged base resource.
- Upload the exact rebuilt Windows ZIP and Android builder APK to the matching draft only after verification. Publish only after both builders have emitted valid v20 APKs and the upgrade, save and gameplay tests have passed.

## Startup splash checks

Both builders keep the original movies by default. **Skip Apple Arcade startup splash**
(`--skip-startup-splash`) replaces only the nine logo clips. **Skip opening video**
(`--skip-opening-video`) independently replaces `Opening.mp4`. Each selected clip becomes
a half-second blank H.264 clip with silent AAC stereo. This still requires a working decoder.
For #33, compare both original clips, each skip separately, then both skips together.
Record the last visible logo and whether the title screen responds. The v1.1.8
single-frame clip failed with both skips on an Odin 3 Max. Original clips worked there.
Device confirmation of the new clip is pending.

For [#31](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android/issues/31),
v1.1.7 (`8ebe4f1`) lacked the direct opening asset. The Odin 3 Max cause is unconfirmed.
Test all four option combinations with `python -m unittest discover -s tests -p test_builder_pipeline.py -k movie`.
Verify identical, stored, four-byte-aligned startup files in both APK paths and one index row per movie.
On Android 15, check a default build first, then both skips if needed. Confirm the title screen
appears, a save reloads, and a story movie still plays. Do not clear game data.

Keep bundle extraction enabled until the runtime can open the full bundle set directly from the APK. The current loader expects files under `data/cache/ab/`.
