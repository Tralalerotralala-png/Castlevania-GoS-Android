# GoSRecomp Windows Builder

GoSSetup is the Windows companion for building an Android version from your own iOS 1.4.2 IPA.

## Use

1. Download the latest Windows builder from the [Releases](../../releases) page and extract it.
2. Open `GoSSetup.exe`. The window shows the builder version.
3. Select your iOS 1.4.2 IPA and choose **Check game file**.
4. Choose **Prepare Android APK**.
5. Copy the resulting `GoSRecomp.apk` to your phone, or install it over USB when prompted.

The IPA stays on your computer. The builder does not upload files, require an account, or include game data or saves. Existing Android app data is not cleared by the installer.

## Requirements

- Windows 10 or newer, 64-bit.
- An owner-supplied iOS 1.4.2 IPA.
- An Android 8.0 or newer ARM64 phone for the finished APK.
- USB debugging enabled only if you want the optional USB install.

## Building from source

```text
python -m pip install -r installer/requirements-build.txt
python installer/GoSSetup.py
python -m unittest discover -s installer/tests -v
```

This repository contains source code and tools only. It does not distribute the original game, game assets, save files, or signing keys.

See the root [README](../README.md) for the user guide and [BUILDING.md](../BUILDING.md) for contributor instructions.
