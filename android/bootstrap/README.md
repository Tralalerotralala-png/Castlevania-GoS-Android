# Android first-launch preparation

This small Android library safely prepares files that have already been converted and packaged by the builder before starting the game.

## What it does

- Checks the packaged file list and refuses missing, duplicate, or damaged files.
- Copies only files that are not already present.
- Uses temporary files and a lock so interrupted preparation can be resumed safely.
- Leaves unrelated files and saved games alone.
- Starts the game only after preparation succeeds.

The library does not translate an IPA, build the native runtime, download content, or make network requests. It contains no game assets or Unity binaries. Android 8.0 (API 26) or newer is required.

## Build and test

From the repository root:

```text
gradle -p android :android-bootstrap:assembleDebug
python3 android/bootstrap/tests/run_host_tests.py
python3 -m unittest discover -s tests -p 'test_bootstrap_manifest.py' -v
```

The tests use synthetic files and do not access a phone or game data.
