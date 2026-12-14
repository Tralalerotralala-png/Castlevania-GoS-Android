# BUILDING.md — GoS Android 1.4.2 handoff

This repository targets the owner-supplied iOS 1.4.2 IPA and
produces the Android ARM64 bridge, bootstrap importer, installer and clean-room
diagnostic tools. It does not contain the original game payload, donor archive,
translated game objects, signing keys or private Unity distribution.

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
- APK packaging keeps only the small `Movie/AppleLogo/` startup family in the
  direct asset namespace. All campaign movies remain in the indexed external
  payload, eliminating the previous full-movie duplication while preserving
  startup-video resolution.

## Large APK packaging (Android builder)

[Issue #4](../../issues/4): `LargeZipFile: Central directory offset would require ZIP64 extensions` occurs while the builder finalizes the unsigned game APK, before signing or installation. CPython 3.12 switches to ZIP64 above 2,147,483,647 bytes. Keep `allowZip64=False`: Android APK signature verification rejects ZIP64 APKs. The classic-ZIP writer cutoff is raised in the current source while retaining classic ZIP records; final offsets still have to fit after alignment and signing.

**Android builder verification and upgrade baselines (public downloads):**

| Release asset | SHA-256 | Embedded builder version / code |
| --- | --- | --- |
| [v1.1.1 replacement (832694813)](../../releases/tag/v1.1.1) | `1801527d137e1d2965f924d20696e11219f6d826ab54ad10e75f02141af1afae` | `1.0.1` / `101` |
| [v1.1.2 refreshed APK (841713207)](../../releases/tag/v1.1.2) | `2645446a434dcb5bc4fc3ab2c1447ff773a31cdd688bc207cbeb140286f0b6ee` | `1.1.2` / `112` |

Workflow `47361770334` and the Dec 4 classic-ZIP and APK v2/v3 checks apply to the **v1.1.1 replacement**, not the refreshed v1.1.2 APK. The refreshed v1.1.2 APK contains the builder version badge text and shares the earlier package ID and embedded signing certificate. These are artifact checks, not a device upgrade test. Verification of an on-device build over 2 GiB and subsequent title-screen startup remains separate.

**Current v1.1.3 downloads:** Android asset `843636164` embeds `1.0.1` / `101` without the in-window version badge; Windows asset `843636167` shows `1.1.2`. Use the exact archive or APK SHA-256 to identify these downloads in bug reports. The Android asset is not a normal in-place upgrade over builder code `112`. Do not clear builder data or uninstall to work around a downgrade; the builder's locally stored key may be needed to update an existing generated game. These checks do not establish an installed upgrade, full donor build, or gameplay.

## Developer Prerequisites & Verification

- **SDK / NDK:** Android SDK 30/35, NDK `27.2.12479018`, CMake `3.22.1`.
- **Tools:** Java 17, Python 3.12, Gradle 8.9, `glslang-tools`, `lz4`, `attrs`, `fsspec`.
- **Local Test Commands:**
  ```bash
  ctest --test-dir build-host
  python3 -m unittest discover -s tests
  ```
