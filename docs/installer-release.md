# Original-image installer release

## Player experience

The intended release is a portable Windows x64 application: open **GoSSetup.exe**,
drop in one supported original IPA, choose **Build Android APK**, then optionally
choose a connected phone and **Install**. The generated APK includes its verified
payload and imports missing files before launching Unity. Future runs reuse the
same signing identity so compatible updates can preserve app data.

The `v1.0.0` public release (`GoSRecomp-Android-1.0.0-Windows-x64.zip`) bundles
`GoSSetup.exe` together with `providers/default.json`, `providers/gos_builder.exe`,
and local Android packaging tools (`aapt2`, `zipalign`, `apksigner`, `adb`, JRE) so
end users can verify an iOS 1.4.2 `.ipa`, build `GoSRecomp.apk`, and install over
USB out of the box without any Konami donor game files. The GitHub Actions
workflow continues to produce the compact source-only `GoSSetup-Windows-x64-preview.zip`
build artifact on CI runs. No fixture, diagnostic APK, or prebuilt owner APK is
treated as original-image recompilation. Successful static checks never set gameplay
verification true.

That complete-builder description applies only to a separately verified package
that actually contains the trusted original-image provider. The
`package_portable.py` workflow in this tree intentionally creates a
source-only **preview** and now rejects complete-release filenames; its
`BUILD_INFO.json` records `game_builder_included: false` and
`donor_to_apk_verified: false`. Missing compiler/provider implementation is an
engineering dependency, not an additional authorization requirement.

Generated iOS 1.4.2 APKs use `1.4.2-recompv1` for the first release, then increment only the final digit for compatible updates (`v2`, `v3`, and so on). The generated artifact filename remains `GoSRecomp.apk` for replacement and USB-install flows. Only the pinned iOS 1.4.2 donor identities are accepted.

## Implemented pieces

| Component | Implementation | Verification boundary |
| --- | --- | --- |
| Desktop | `installer/GoSSetup.py`, Tk native file drop, worker queue, cancellation, selected-device install | Windows source/frozen UI self-test in Actions; no screenshots |
| Donor | `installer/gos_setup/donor.py` | Version/build, pinned executable and metadata, ARM64 Mach-O, metadata v27, unencrypted input, bounded ZIP parsing and extraction |
| Build controller | `installer/gos_setup/controller.py` | Trusted local provider request/result binding, complete APK payload audit, argv-only subprocesses, no network/download code |
| Signing | `installer/gos_setup/signing.py` | Persistent owner-local key, no passwords in command arguments/reports; no automatic key replacement |
| APK audit | `installer/gos_setup/apk.py` | Complete payload hashes, original identity, required engine libraries, native architecture, bootstrap launcher, version and signature checks |
| Install | controller's separate `install` action | Explicit authorized device, API/ABI/page-size checks, same-signer update, no uninstall/clear/downgrade, installed APK hash readback |
| First launch | `android/bootstrap/` | Java 8 importer, lock, path/hash checks, missing-only writes, retry/cancel, Unity handoff only while resumed |
| Packaging | `installer/tools/package_portable.py` | PyInstaller onedir tree, dependency notices and SHA-256 inventory; private payload exclusion |

The public app identity is `org.gosrecomp.android`. It intentionally differs from
the established private diagnostic app so testing this release cannot silently
replace that installation. Private-test saves are not automatically migrated.

## Supported image identity

The primary supported original target is **iOS 1.4.2**, Unity 2020.3.30f1, IL2CPP metadata v27, with pinned donor identities:

- `UnityFramework` SHA-256: `f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb`
- `global-metadata.dat` SHA-256: `d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250`

The archive container itself is hashed per import because valid archive wrappers can differ. Binary pins are not proof of entitlement or a complete asset inventory. Input must already be readable; the installer does not decrypt an encrypted executable.

The upstream project's published target is **macOS 1.4.2 to Windows x64**. Its
public setup flow and runtime cannot be assumed to implement iOS-to-Android.
The existing `tools/local_checkpoint/build.py` starts from an already compiled
private APK, a private converted asset tree and a licensed Unity export. It is a
maintainer repackager, not the missing original-image build provider.

## Build-provider contract

See [the provider protocol](../installer/PROVIDER_PROTOCOL.md). A provider is
executable software from a trusted project maintainer; hashes identify it but do
not make an unknown download trustworthy. A user-supplied image can never supply
commands, a provider or tool paths. The GitHub Actions preview has no enabled default provider. For a
ready-to-use installer, extract the full Windows ZIP from GitHub Releases and
keep `GoSSetup.exe` beside its bundled `providers` folder.

A ready provider must reproduce, starting from a newly verified original image:

1. Authenticated donor extraction and original code translation.
2. Android ARM64 runtime, imports, platform shims and native plugins compiled
   from the corresponding private or redistributable sources.
3. Correct target assets and GLES shader conversion, including the actual fixes
   present in the latest private checkpoint.
4. The licensed Unity Android host and opt-in bootstrap wired into the real
   manifest, with version code, original metadata and the complete payload.
5. A fresh unsigned self-contained APK and a result bound to this exact request.

The controller then audits, aligns, signs and verifies it independently. The
private source pipeline and its dependency redistribution permissions must be
established before publishing a complete provider package. This implementation
does not grant rights to ship game-derived code or licensed engine components.

## Release acceptance gates

| Gate | What closes it |
| --- | --- |
| Reproducibility | A clean private build from the supported original image using the actual Android runtime/converter source; no fallback to an existing APK |
| Dependency package | Exact tool versions, hashes, notices and distribution terms reviewed; no signing keys or game content in public artifacts |
| Windows build | Successful Windows executable build and native drag-and-drop runtime check on the final commit |
| Android bootstrap | Android SDK compile plus first-install, interruption/resume, low-space and Unity lifecycle tests on a separate installation |
| Playability | Cold launches, tutorial/stage/transition, save reload, touch, offline behavior, ghosting, SPFX and secondary shaders checked on the built candidate |
| Updates | Persistent signer and increasing version code; update test preserves a separate test save |
| Public metadata | Current-file cleanup is distinct from historical Git objects, PR edit histories and old workflow artifacts |

Owner-reported private iOS 1.4.2 ARM64 device verification is recorded in [README.md](../README.md) and [RELEASE_NOTES.md](../RELEASE_NOTES.md). This installer preview work does not independently ship game binaries or raise a readiness percentage on its own. Existing device installations and rollback packages are not modified.

## Reproduction

```bash
PYTHONPATH=installer python -m unittest discover -s installer/tests -v
python android/bootstrap/tests/run_host_tests.py
python -m unittest discover -s tests -p 'test_bootstrap_manifest.py' -v
gradle -p android :android-bootstrap:assembleDebug
```

`run_host_tests.py` uses a real JDK and `--release 8`. The optional local
`--host-api` fallback checks Java 8 syntax/bytecode only and must not be described
as a Java 8 API or Android SDK compile. Windows packaging runs separately in
`.github/workflows/installer.yml`; no game files enter GitHub Actions.

## Primary references

- [Upstream repository and supported platform](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp)
- [Android APK signing and verification](https://developer.android.com/tools/apksigner)
- [Android APK ZIP alignment](https://developer.android.com/tools/zipalign)
- [Android Debug Bridge installation](https://developer.android.com/tools/adb)

ZIP alignment is separate from ELF segment alignment. A 16 KiB ZIP boundary does
not make an old engine library compatible with a 16 KiB device; the controller
records native ELF compatibility and checks the selected device before install.
