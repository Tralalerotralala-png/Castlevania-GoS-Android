# Local build provider protocol v1

See [BUILDING.md](../BUILDING.md) for the iOS 1.4.2 shader profiles. The packaged Windows builder includes a provider. Source-only preview packages require one separately.

From v1.1.7, the optional `text_probe` tool must be in the checksum inventory.
Windows runs it only on a selected, authorized device. A successful check sets
`text_es31: true` in the request, result and authenticated receipt. Missing or false
selects the ES 3.0 baseline. A mismatched result stops the build. Installation of
an enhanced APK requires a second successful check on the selected device.
No device ID is written to the request or receipt.

## Provider manifest

The controller reads `providers/default.json` beside the executable, or an
explicitly selected maintainer manifest. All paths are relative to that manifest
and must remain inside its directory without symlinks/junctions. Every command
executable, runtime, DLL dependency and build component must be in the provider's
`files` checksum inventory. Do not point to an arbitrary user's PATH tools.

The shape below is documentation, not an enabled provider. Placeholder hashes
are intentionally invalid and this example cannot pass validation. The
`ios-1.4.2` value is an internal provider profile identifier; the
user-facing donor is simply an owner-supplied iOS 1.4.2 `.ipa`.

```json
{
  "schema": 1,
  "enabled": true,
  "id": "gos-android-original-image",
  "version": "REPLACE_WITH_VERIFIED_VERSION",
  "kind": "original-image",
  "profile_id": "ios-1.4.2",
  "package_id": "org.gosrecomp.android",
  "output_kind": "self-contained-apk",
  "command": ["builder.exe", "--request", "{request}", "--result", "{result}"],
  "files": {
    "builder.exe": "REPLACE_WITH_SHA256",
    "jdk/bin/java.exe": "REPLACE_WITH_SHA256",
    "jdk/bin/keytool.exe": "REPLACE_WITH_SHA256",
    "android/zipalign.exe": "REPLACE_WITH_SHA256",
    "android/aapt2.exe": "REPLACE_WITH_SHA256",
    "android/lib/apksigner.jar": "REPLACE_WITH_SHA256",
    "android/adb.exe": "REPLACE_WITH_SHA256"
  },
  "tools": {
    "java": "jdk/bin/java.exe",
    "keytool": "jdk/bin/keytool.exe",
    "zipalign": "android/zipalign.exe",
    "aapt2": "android/aapt2.exe",
    "apksigner_jar": "android/lib/apksigner.jar",
    "adb": "android/adb.exe"
  }
}
```

Tool inventories must include required dependent DLLs, JDK resources and licenses
too; the abbreviated example is not a redistributable SDK package. The direct
executable receives exact argv elements. Shell wrappers are rejected. The setup
does not download tools or run any file from an original game archive.

## Request

The private request JSON contains `schema:1`, a random `request_id`,
`profile_id`, `donor_archive_sha256`, `framework_sha256`, `metadata_sha256`,
`app_directory`, `output_directory`, `package_id`, `target_abi:"arm64-v8a"`
and `output_kind:"game-self-contained-unsigned"`. Paths are absolute and private.

The provider must rebuild from the supplied extracted application. It must not
read a stale prebuilt APK instead, install to a device, sign the APK, touch saves,
alter the input, access accounts, upload content or write into a Git checkout.
The controller owns signing and installation. Cancellation terminates the
provider process group; providers must not detach or start independent workers.

## Result

On success, exit zero and write the designated result JSON exactly once:

```json
{
  "schema": 1,
  "request_id": "COPY_FROM_REQUEST",
  "kind": "game-self-contained-unsigned",
  "package_id": "org.gosrecomp.android",
  "donor_archive_sha256": "COPY_FROM_REQUEST",
  "framework_sha256": "COPY_FROM_REQUEST",
  "metadata_sha256": "COPY_FROM_REQUEST",
  "apk": "game-unsigned.apk",
  "sha256": "CALCULATED_OUTPUT_SHA256"
}
```

The APK path is relative to `output_directory`. Failure means nonzero exit and
no successful result. The controller rejects stale request identities, changed
input identities, duplicate JSON keys, traversal, symlinks and output hash drift.

## APK contract

- Exactly the public package ID, positive/increasing Android version code,
  minimum API 26+, and launcher `org.gosrecomp.bootstrap.BootstrapActivity`.
- Non-debuggable, ARM64-only, with complete `libunity.so`, `libil2cpp.so`,
  `libmain.so` and every additional plugin needed by the real runtime.
- Runtime configuration and original metadata at
  `assets/bin/Data/Managed/Metadata/global-metadata.dat`.
- `assets/gos-index.tsv`: row count on the first line, then
  `sha256<TAB>byte_count<TAB>relative_name`, one line per file.
- Exactly corresponding entries under `assets/gos-payload/`. Names are
  `UnityFramework`, `ab/...` and `Movie/...`; no saves or account data. The
  original executable hash must match the selected image.

The controller verifies every payload byte, the source identities, engine ELF
headers/load alignment, manifest, package/signature and final output checksum.
Those checks do not prove code translation correctness, source provenance or
playability. Original-image reproducibility and real gameplay remain separate
release gates that cannot be satisfied by self-reported provider JSON.

## Signing and installation

One local PKCS12 identity is created under the user's setup data directory and
reused. A damaged or incomplete identity causes an error; it is never silently
replaced. Passwords are provided through child environment variables. Private
keys, password files and local receipts must not be published. The directory
should be included in the user's private backup before reinstalling Windows.

Receipts are authenticated using a separate local HMAC key and include APK hash,
certificate, provider identity and static audit. The final output directory is
new on each build; prior APKs are not overwritten. An installation requires an
explicit selected authorized device and a valid receipt, checks the existing
signer/version when applicable, uses only `adb install -r`, and reads back the
installed APK hash. It never uses uninstall, data clear or downgrade flags.

Public preview packaging explicitly excludes provider directories, even if a
developer has one locally. Publishing a complete provider requires a deliberate
packaging change and verified source/dependency distribution review.

## Optional startup splash

Schema 1 accepts an optional boolean `skip_startup_splash`. Omission or false preserves all movies. True substitutes a short black frame for the nine Apple Arcade logos only. Providers must echo true in the result when applied. GoSSetup stops before signing if the provider fails to confirm the request. Direct provider calls can also use `--skip-startup-splash`.
