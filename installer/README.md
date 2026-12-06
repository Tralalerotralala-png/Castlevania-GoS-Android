# GoSRecomp Android Setup

Generated iOS 1.4.2 game APKs use the stable `1.4.2-recompv1` identity, advancing only the final digit for later compatible updates. The output file remains `GoSRecomp.apk` for replacement and USB-install flows. Only the pinned iOS 1.4.2 donor identities are accepted.

Provides the retro gothic pixel-art desktop interface, original iOS 1.4.2 IPA inspection, local build-provider orchestration, APK alignment/signing/auditing, and explicit USB device installation controls. The source-only Windows package is a **preview**: it contains no complete original-image compiler or trusted provider and cannot turn an IPA into a playable APK by itself. A complete-builder release must be separately produced and verified from the owner-supplied donor before it may use a non-preview filename.

No game assets, original iOS executables, save files, or signing keys are included in any package.

## Portable Windows app

Extract `GoSSetup-Windows-x64-preview.zip`, then open **GoSSetup.exe**. It is one self-contained executable with Python, Tk and native drag-and-drop included; users do not install Python or keep a companion runtime directory. The client area and OS title bar both show **BUILDER VERSION 1.1.2** so support screenshots identify the exact builder. Startup can take a few seconds while the executable prepares its temporary runtime.

The preview ZIP has only four files: `GoSSetup.exe`, a short `README.txt`, complete `THIRD_PARTY_NOTICES.txt`, and `BUILD_INFO.json` with source/dependency provenance and file hashes. Keep the notices with redistributed copies. A separate `.sha256` file verifies the complete download. The build metadata explicitly records that the game builder and donor-to-APK verification are not included.

1. Drop your lawfully obtained compatible original iOS 1.4.2 `.ipa` into the altar drop zone, or choose **Browse…**.
2. Select **Check game file**. The supported input is an **iOS 1.4.2 IPA**. Matching a filename or version number alone is insufficient; the donor binary and metadata identities are checked against the accepted SHA-256 pins.
3. With a complete trusted Android build provider available, choose the output folder and select **Prepare Android APK**. This preview clearly reports when the provider is missing.
4. After a successful build, transfer the resulting APK to your phone or select a connected, authorized Android device and choose **Install**. USB installation requires locally available Android platform tools and signing verification tools configured by the maintainer.

Original input files stay on the computer. The setup window has no telemetry, account requirement or upload action. A selected build provider is executable software and must come from a trusted maintainer. It is never loaded from the game image.

The installer never automatically installs an APK, uninstalls an application or clears saved data. Installation depends on the controller's package, signature, ABI and receipt checks; a failed update does not trigger a destructive fallback.

## Current boundaries

| Capability | Preview behavior |
| --- | --- |
| Native file drag-and-drop | Included through TkDnD |
| Original IPA inspection | Included; exact supported input required |
| Android preparation | Requires a trusted, complete build provider |
| Public full-game binaries | Not included |
| Signing | Maintainer-configured local toolchain; controller manages local identity |
| USB installation | Explicitly chosen device after a successful, verified build |
| Gameplay or shader correctness | Not established by installer tests |
| Android-only original-image import | Not implemented by this desktop preview |

**Copy support details** copies a small allowlisted report containing installer version, platform, operation and result state. It excludes input/output paths, serial numbers, signing information and raw logs. The user should describe any additional problem in their own words.

## Development

From the repository root, using Python 3.12 with Tk support:

```text
python -m pip install -r installer/requirements-build.txt
python installer/GoSSetup.py
```

For tests, add `installer` to `PYTHONPATH`, then run:

```text
python -m unittest discover -s installer/tests -v
```

The headless tests use synthetic data. To test the actual desktop runtime on a system with a desktop session:

```text
python installer/GoSSetup.py --self-test --self-test-report desktop-check.json
```

This creates a hidden window and checks that Tk and native TkDnD load. It does not inspect a real donor, build a game, access a phone or capture screenshots.

## Windows packaging

Build the Windows executable on Windows using the pinned dependencies:

```text
python -m PyInstaller --noconfirm --clean installer/GoSSetup.spec
dist/GoSSetup/GoSSetup.exe --self-test --self-test-report frozen-check.json
python installer/tools/package_portable.py --frozen dist/GoSSetup --output release/GoSSetup-Windows-x64-preview.zip --commit <full-source-commit-sha>
```

The GitHub Actions **Windows installer preview** workflow runs the source tests, tests both source and frozen desktop runtimes, and packages the result with SHA-256 checksums, compact build metadata and complete runtime license notices. It uploads a build artifact only; it does not publish a playable-game release or consume private game inputs.

Packaging requires a desktop session to load and record the Tcl, Tk and TkDND versions. It includes the exact upstream notices tracked in `installer/licenses`, because Windows Python installations may omit standalone Tcl/Tk license files. A missing notice or unreviewed native runtime version stops packaging. Updating a native dependency requires reviewing its corresponding notice and version gate; the packager does not download licenses.

The packager inspects the complete PyInstaller onedir tree, embedded Python-module table and standard-library ZIP without executing their code. It requires Python and native TkDnD inside `_internal/`, rejects external dependencies, links, private providers and known game/signing payload paths, and records the runtime inventory digest. The per-file hashes cover all bundled runtime bytes. These checks are not a legal determination or a general detector of arbitrary copyrighted bytes. Inspect the final artifact before any public release. The Windows executable is not Authenticode-signed by this workflow.

## Build references

- [PyInstaller 6.22.3](https://pypi.org/project/pyinstaller/6.22.3/), [specification files](https://pyinstaller.org/en/stable/spec-files.html) and [onedir runtime behavior](https://pyinstaller.org/en/stable/operating-mode.html#bundling-to-one-folder).
- [tkinterdnd2 0.7.0](https://pypi.org/project/tkinterdnd2/0.7.0/), including its native drop event handling and automatic PyInstaller hook.
- [Tcl 8.6.15 license](https://github.com/tcltk/tcl/blob/core-8-6-15/license.terms) and [Tk 8.6.15 license](https://github.com/tcltk/tk/blob/core-8-6-15/license.terms), copied verbatim.
- [TkDND 2.10.3 license](https://github.com/Squiblydoo/tkdnd/blob/f2b256ecf374595fa20005c479655e9fd72889f8/license.terms), copied verbatim from the fork supplying the native runtime bundled by tkinterdnd2. Its [VERSION file](https://github.com/Squiblydoo/tkdnd/blob/f2b256ecf374595fa20005c479655e9fd72889f8/VERSION) identifies 2.10.3. The license text is unchanged from the previously cited 2.9.5 version.

This is an independent fan-project installer. Original game content and third-party components retain their respective rights and licenses.
