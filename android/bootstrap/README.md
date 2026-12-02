# Android first-launch preparation

The [iOS 1.4.2 parity plan](../../BUILDING.md#active-work-restore-141-behavior-in-142) carries forward this verified import and launch design. Comparable source does not establish installed bytecode or gameplay.

This optional Java library prepares **already converted, locally packaged game files** before starting Unity. It reads the exact `assets/gos-index.tsv` and `assets/gos-payload/` format produced by `tools/local_checkpoint/build.py`. It is a reusable successor to the earlier standalone-bootstrap toolkit; the existing owner-tested prototype remains unchanged.

This library does not translate an original IPA or build the game runtime on a phone. It contains no original game content, runtime library or Unity binaries. Adding its AAR alone does not change the app's launcher.

## What it does

- Bounds and validates the entire index before writing game files. There must be exactly one nonempty `UnityFramework`, plus at least one external asset.
- Reads each declared packaged entry from the installed base APK, rejecting missing, extra, duplicate, incorrectly sized or noncanonical payload entries. Android verifies the APK's signature during installation; this library does not independently attest a package's signing identity.
- Routes `UnityFramework` into `Context.getFilesDir()`. Routes only `ab/...` and `Movie/...` into `Context.getExternalFilesDir(null)/data/cache`.
- Hashes all existing required files before creating any new game file. A mismatch stops preparation and preserves the file, including for files with unchanged length or timestamps.
- Copies only missing files, with SHA-256 and exact byte-count checks. Files are flushed and staged beside their destinations. Final moves omit `REPLACE_EXISTING` and `ATOMIC_MOVE`, preserving an existing destination.
- Leaves unrelated files and saves alone. Reserved `.gos-import-<digest>.part` files are the only interrupted-import files it removes. Verified completed files are reused on retry.
- Uses one app-private file lock across the entire operation and one process-wide background worker across Activity recreation. Cancellation is checked between stream reads and before committing a file.
- Checks required internal and external storage, combining requirements when the paths share a filesystem, with a 16 MiB reserve.
- Starts the explicit Unity Activity only after successful verification while the bootstrap Activity is resumed and focused. It sets the existing runtime's `GOSR_GAME_IMAGE` environment variable to the verified internal image path immediately before handoff.

The module needs Android API 26 or newer. It introduces no network, shared-storage or package-install permissions and makes no network requests.

## Payload contract

`assets/gos-index.tsv` is ASCII with a count on the first line, followed by that exact number of tab-separated rows:

```text
<entry-count>
<64-lowercase-hex-sha256>\t<byte-count>\tUnityFramework
<64-lowercase-hex-sha256>\t<byte-count>\tab/<relative-asset-name>
<64-lowercase-hex-sha256>\t<byte-count>\tMovie/<relative-movie-name>
```

The shown `\t` denotes a literal tab. Both LF and CRLF are accepted. Paths must use forward slashes and ASCII letters, digits, spaces, `_`, `-` and `.`. Empty, dot, traversal, trailing-dot, trailing-space, reserved staging and case-colliding path components are rejected. Maximums are 30,000 entries, 2 GiB per file and 8 GiB total. The importer requires a monolithic base APK containing the full index and payload; split-delivery integration is outside this module.

The index is a packaging integrity contract. Its hashes are not proof that the source image was lawfully obtained or that an arbitrary build is the authentic game. The desktop setup pipeline owns original-image identity, provenance, signing and build validation.

## Build and integrate

The Gradle build in `android/` includes this module as `:android-bootstrap`. Its AGP 8.7.3 configuration supplies the plugin; this module compiles against Android SDK 35 with Java 8 source and target compatibility. Run these commands from the repository root:

```sh
gradle -p android :android-bootstrap:assembleDebug
python3 android/bootstrap/tests/run_host_tests.py
python3 -m unittest discover -s tests -p 'test_bootstrap_manifest.py' -v
```

The host runner uses `javac --release 8`, then executes real filesystem, ZIP, SHA-256, cancellation and locking tests using synthetic content. `BootstrapActivity` needs the actual Android SDK and is excluded from host compilation. A minimal local runtime can use `--compiler-module --host-api` to run the same tests against its JDK compiler module, but that mode checks Java 8 syntax/bytecode against host APIs and does not prove Java 8 API compatibility.

In a **separate private candidate** Android project:

1. Add the AAR to the launcher dependency graph. Preserve the existing Application and native/runtime wiring.
2. Package the independently checked original-derived payload and exact index using the local build pipeline. Keep this output outside public Git and CI.
3. Prepare a new source manifest from the actual combined Unity launcher manifest:

   ```sh
   python3 tools/prepare_bootstrap_manifest.py prepare original-manifest.xml candidate-manifest.xml
   ```

   The helper moves the one simple `MAIN/LAUNCHER` filter to `org.gosrecomp.bootstrap.BootstrapActivity`, preserves the original orientation, metadata, permissions and Application, and makes Unity internal. It refuses complex launch filters, aliases that bypass the gate, separate Unity processes, existing bootstrap declarations and API levels below 26. It never overwrites its output.

4. After the real Android build, verify the actual merged source XML manifest:

   ```sh
   python3 tools/prepare_bootstrap_manifest.py verify-merged actual-merged-manifest.xml
   ```

5. Verify the packaged manifest, code, payload, package identity and intended signer as part of APK validation. A prepared source manifest does not establish what Gradle packaged.

## Evidence and remaining acceptance

Host tests cover real synthetic file/ZIP operations. They do not establish Android storage behavior, Android lifecycle correctness, Unity initialization or gameplay. The existing private standalone build's reported device success belongs to its original prototype, not automatically to this module.

Before adopting this module in a release, compile its Activity with the actual SDK and validate a separate owner-authorized candidate on a device: fresh installation, cancellation and reopening, process interruption midway through extraction, insufficient space, a mismatched existing asset, rotation/backgrounding, repeated launcher taps, Unity handoff, two cold starts and save reload. Check application/task restoration paths as well as the explicit launcher; an internal Unity Activity is not a claim that Android can never restore it directly.

Changed-asset updates deliberately stop if the previous file differs. A future versioned asset migration must be explicitly designed and tested against the runtime's cache lookup before automatic replacement is enabled. This module never uninstalls, clears data or rewrites saves. Full hashing on later launches is a deliberate integrity cost; no startup speedup is claimed.

References: [Android Activity lifecycle](https://developer.android.com/guide/components/activities/activity-lifecycle), [Java 8 Files move semantics](https://docs.oracle.com/javase/8/docs/api/java/nio/file/Files.html).

## Game recognition and startup

The playable manifest paths declare `android:appCategory="game"` and the legacy `android:isGame="true"`. `GameRuntimePolicy` keeps the screen awake only during foreground Unity play or active preparation, preserving ordinary background timeout behavior. Android 13+ loading hints are optional and guarded against unavailable OEM services. Game recognition does not guarantee a GPU frequency or frame-rate increase. The private launcher retains the existing manifest-bound size/timestamp cache (not a full integrity check for unchanged metadata), avoids rewriting unchanged stamps, and shares one preparation job across recreation. The public importer retains full hashing. Rebuild a separate private GLES candidate with the existing signed local inputs; do not replace the working installation until device tests pass.
