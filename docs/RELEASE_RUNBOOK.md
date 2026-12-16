# Maintainer Release & Builder Runbook

> **Rule #1 — Reuse working builders incrementally.**
> Once `GoSSetup.exe`, `gos_builder.exe`, `android-runtime.zip`, and `GoSBuilder-Android-*.apk` have been built cleanly, do **not** rebuild them from scratch when only a manifest, a Python script, or a single binary changed.

This runbook documents the incremental patch paths and **blocking** pre-release verification gates established after Issues `#13`, `#14`, and `#15`.

---

## 1. Incremental Update Paths (Do Not Rebuild from the Ground Up)

| What Changed | Minimal Update Path (Fast & Reproducible) | What Stays Untouched |
| :--- | :--- | :--- |
| Windows provider config (`providers/default.json`) | Edit `providers/default.json`, update `BUILD_INFO.json` (`bytes` / `sha256` for modified files), re-zip stage folder into `GoSRecomp-Android-<ver>-Windows-x64.zip`, write `.sha256`. Also update the generator script if kept out of repo. | `GoSSetup.exe`, `gos_builder.exe`, `android-runtime.zip`, `tools/` |
| Windows builder Python (`tools/builder/gos_builder.py` / `tools/shaders/*.py`) | Rebuild only `gos_builder.exe` with PyInstaller, update `"gos_builder.exe"` hash in `providers/default.json` and `BUILD_INFO.json`, re-zip and write `.sha256`. | `GoSSetup.exe`, `android-runtime.zip`, `tools/` |
| Android builder Python (`android-builder/app/src/main/python/*.py`) | Compile modified `.py` -> `.pyc` using **Python 3.12** (bytecode magic `cb0d0d0a`, `optimize=0`), replace `.pyc` inside `assets/chaquopy/app.imy`, update `app.imy` SHA-1 in `assets/chaquopy/build.json`, preserve entry compression (`app.imy` and `resources.arsc` must stay `ZIP_STORED`), run `zipalign -f -p 4`, sign with `gos-builder-release.p12` (`apksigner.jar`), write `.sha256`. | CI Gradle APK base, Chaquopy `.so` libs, Java classes, `android-runtime.zip` |
| Android runtime (`libil2cpp.so` / `classes.dex` / `libunity.so`) | Update only the changed entry inside `runtime/android-runtime.zip`, refresh `"runtime/android-runtime.zip"` in `providers/default.json` + `BUILD_INFO.json` (Windows), and apply the same entry change separately to the Android builder's own `assets/runtime/android-runtime.zip`, preserving its Android-only `base_res.apk` before `zipalign` + `apksigner`. | `GoSSetup.exe`, `gos_builder.exe`, Chaquopy `app.imy`, `tools/` |

> **Chaquopy invariant:** Inside `GoSBuilder-Android-*.apk`, `assets/chaquopy/app.imy` contains **only compiled `.pyc` modules**, not `.py` source files on disk. Never assume `Path(__file__).read_bytes()` or sibling `.py` filenames exist on disk inside Python code executed in the Android builder APK — always support `loader.get_data(origin)` / `loader.get_code(...)` / disk-file fallback (as in `_pipeline_fingerprint()`).

---

## 2. Mandatory Pre-Release Verification Gates (Blocking)

Never upload or publish any release asset until **every check below passes on the final packaged artifact**.

### Shared graphics probe

Compile `android-builder/app/src/main/java/org/gosrecomp/builder/TextShaderProbe.java` with javac targeting Java 8 and the Android SDK. Use D8 with `--min-api 26` to package the class in `tools/text-probe.jar` under the Windows provider. Pin its digest in the files inventory and set the provider tool `text_probe` to this path. Verify a build without a connected phone emits ES 3.0. Select a capable phone before building to exercise the ES 3.1 path. Test both ZIP entry points and core shader tables. Never ship a private test package, signer or user data.

### Gate A — Windows Builder Archive (`GoSRecomp-Android-<ver>-Windows-x64.zip`)

Run these checks against a **clean temporary extraction directory** created directly from the final `.zip` (never against the staging directory):

1. **Manifest schema & CLI contract checks (`providers/default.json`):**
   - `profile_id == "ios-1.4.2"` (prevents `#13`: *"No provider data"*).
   - `package_id == "org.gosrecomp.android"`.
   - `command == ["gos_builder.exe", "--request", "{request}", "--result", "{result}"]` (prevents `#14`: missing `--result` flag causing argparse exit code `2`).
2. **Provider integrity & capability checks (using `installer/gos_setup`):**
   - `load_provider(tmp / "providers" / "default.json").verify()` passes all `137` inventory files with zero missing or mismatched SHA-256 digests.
   - `provider.command(Path("req.json"), Path("res.json"))` expands with `--request` and `--result` flags intact.
   - `SetupController(app_root=tmp).capabilities()` returns `{"build_available": True, "install_available": True, ...}`.
3. **Executable smoke tests:**
   - `GoSSetup.exe --self-test` exits `0`.
   - `providers/gos_builder.exe --request <missing.json> --result <tmp.json>` does **not** exit with argparse code `2` (confirming `--request` and `--result` flags are accepted).

### Gate B — Android On-Device Builder APK (`GoSBuilder-Android-<ver>-arm64.apk`)

Run these checks against the **final signed APK**:

1. **APK signature & packaging checks:**
   - Generate the Android template with `python tools/builder/android_template.py <providers> 118 1.4.2-recompv18 base_res.apk` for this version. Use a desktop provider with no donor files. Repeat with `base_res_es31.apk --text-es31`. Put both outputs at the root of the Android runtime ZIP. Verify GLES requirements 0x30000 and 0x30001 respectively. Compare its compiled manifest and resource table with the Windows game APK. The phone replaces all five launcher PNGs during conversion. An adaptive XML icon would override them on Android 8 and later.
   - Open the packaged `assets/runtime/android-runtime.zip` and verify that its `base_res.apk` contains a compiled `AndroidManifest.xml` and `resources.arsc`. Check the game version in that manifest before running the full donor conversion.
   - Use a local, fully downloaded copy of the donor for timed testing. Finish file transfers and other builds before timing launch.
   - `apksigner verify --print-certs <apk>` exits `0` (`CN=GoSRecomp Builder`).
   - `assets/chaquopy/app.imy` and `resources.arsc` use `ZIP_STORED` (`compress_type == 0`).
   - SHA-1 of `assets/chaquopy/app.imy` matches `"app.imy"` in `assets/chaquopy/build.json`.
   - Every `.pyc` in `assets/chaquopy/app.imy` matches Python 3.12 magic (`cb0d0d0a`).
2. **`.pyc`-only execution check (`#15` regression gate):**
   - Extract `assets/chaquopy/app.imy` to a temp file in an isolated directory with **no `.py` source tree on `sys.path`**.
   - Run Python 3.12 with `sys.path.insert(0, str(imy_path))` -> `import gos_android_ondevice; fp = gos_android_ondevice._pipeline_fingerprint()` and assert a 64-character hex SHA-256 is returned without `FileNotFoundError`.
   - Also run the same `_pipeline_fingerprint()` check directly against the source file in `android-builder/app/src/main/python/`.

---

### Gate C — Upgrade and save recovery (both builders)

Before moving multi-gigabyte files, run `python android/bootstrap/tests/run_art_checks.py --serial <emulator>` with a JDK on PATH and ANDROID_HOME set. Use `--api 30 --build-tools 30.0.2` for the older toolchain. The test uploads a temporary DEX, runs real filesystem and virtual memory checks on x86_64 Android, then removes it. It does not install the game. This catches missing Android API fields that compile against newer SDKs.

For translated ARM64 startup, distinguish `bridge_layout_reserved` from `bridge_layout_clear`. Verify the mapped library with `bridge_runtime_separate` and inspect the actual Continue menu. A reservation or a successful compile alone proves neither startup nor gameplay. Use a second cold start and recheck the save. Time `preparation_begin` to `preparation_complete` separately for fresh and cached runs, then measure time to the first usable menu. Avoid concurrent APK transfers during timing.

1. Compile the launcher once. Package the same DEX in both runtimes. Generate Android base resources with the Windows resource generator and candidate version. Check that the compiled manifest registers `org.gosrecomp.bootstrap.SaveActivity` and that the DEX contains the class. Never patch the length of a compiled manifest string.
2. Run the bootstrap tests before large transfers. Start the Android conversion while the Windows builder runs in a separate directory. Check both output APKs for version, signing identity, payload index and launcher. Finish concurrent work before timing gameplay.
3. With the game closed, back up a populated test profile in Windows. Check an in-place update over the previous release, including changed cached assets. Compare backup bytes before and after installation, before starting Unity. Also test refusal of a different key and a downgrade. Never uninstall to make a test pass.
4. On BlueStacks, test Android file export and import, USB staging and confirmation, cancellation, a damaged backup, and undo. Use a disposable profile for changes. Check launch, load the restored game, and inspect the affected results screen before claiming the text issue is fixed.
5. Keep backups, images, device IDs and raw logs out of release artifacts. Record only outcomes. A successful build, shader link or frame counter alone cannot pass the gameplay checks.
6. Compare the 12-character ID from Windows with the Android export and both restore prompts. Compare the complete files before and after the test. Slot numbers alone cannot distinguish saves at different points in the game.

For a large emulator test install, if streamed ADB stalls, use a unique path under `/data/local/tmp` and `adb push`. Verify its SHA-256 before `pm install -r` and remove only that temporary file afterwards. For an isolated graphics test, check that the manifest, resource package and runtime data paths all use the test package before transferring the APK. Keep diagnostic builds separate from release assets.

### Optional WineDroid smoke test

The [WineDroid browser demo](https://winedroid.soham.sh/demo/) can provide a
quick package and basic Android-UI smoke test. It runs an experimental Android
compatibility layer in WebAssembly. The browser build does not support native
Android `.so` libraries, so it cannot validate the generated ARM64 game APK,
Unity presentation, GLES behavior, saves or controller input.

Use only a small synthetic or non-game helper APK. Do not upload the donor IPA,
the generated game APK, game assets, saves or private runtime files. Record a
WineDroid result as supplemental evidence only. It never substitutes for the
BlueStacks and authorized hardware gates above.

### Isolating startup graphics errors

Compile `tools/local_checkpoint/norm16_probe.c` for the emulator's native ABI with the Android NDK and link `-lGLESv3 -lEGL`. Run it separately from the game. Exit 1 identifies a driver that advertises normalized 16-bit textures but rejects a valid upload. The 8-bit and floating-point control uploads must both pass. Compare the log timestamps with Unity startup and the first effects callback. The standalone result alone cannot identify the cause of a later plug-in error.

## 3. Release Publishing & PowerShell Rules

* **GitHub CLI multi-line bodies (`gh` in Windows PowerShell 5.1):** Always write release notes and issue comments to a file and pass `--notes-file` / `--body-file`. Do not pass inline multi-line strings to `--comment` or `--notes`.
* **Checksums:** Regenerate `.sha256` files from the exact final `.zip` / `.apk` before `gh release upload --clobber`, and update the SHA-256 table in the release notes in the same step.
* **Privacy-safe Git commits:** Commit source and doc updates with:
  `Tralalerotralala-png <206353371+Tralalerotralala-png@users.noreply.github.com>`.
* **Device separation:** Local phone ADB installs are for physical verification only; the public Windows installer keeps USB install behind explicit device detection and `adb install -r` without wiping user data.
