# Castlevania: Grimoire of Souls — Android

*Castlevania: Grimoire of Souls* (Apple Arcade, iOS 1.4.2) running natively on Android ARM64 through static recompilation.
Based on [GoSRecomp by BLSNCVS](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp), inspired by [Unleashed Recompiled](https://github.com/hedge-dev/UnleashedRecomp).

> **You need your own copy of the game:** the unmodified **iOS 1.4.2** `.ipa`.
> This repository contains **no** copyrighted game files (art, sound, text, original binaries, or save data). You must supply your own lawfully obtained iOS 1.4.2 `.ipa` on your own PC. Please do not ask for or share game files. Not affiliated with Konami, Apple, or Unity.

## Why this exists

*Castlevania: Grimoire of Souls* originally soft-launched on Android in 2019 as an online free-to-play gacha game whose servers shut down in September 2020, leaving that APK incomplete and unplayable. In 2021, Konami reworked and expanded the game for Apple Arcade (up through **1.4.2**), never bringing the finished edition back to Android.

This project brings the complete, self-contained **iOS 1.4.2** edition natively to Android ARM64 via static recompilation—eliminating server dependencies, preserving all later chapters and rebalanced progression, and restoring the in-game store completely offline.

## What's in it

- **Fully offline:** the game's server is emulated locally inside the port—no account, Apple Arcade subscription, or network connection required.
- **Restored store & progression:** the in-game store, summons, roster, quests, and upgrades work offline, with saves preserved across updates.
- **Native OpenGL ES 3.0 rendering:** Metal-to-GLES 3.0 shader pipeline with post-processing, bloom, and the full recompiled SPFX particle effects runtime.
- **60 fps pacing & touch controls:** locked 60 Hz presentation timing, Android touch input, and every language the game shipped with.
- **Modern Android compatibility:** `arm64-v8a` only (Android 8.0 / API 26+), supporting both 4 KiB and 16 KiB device memory page sizes.
- **Save-safe setup & first-launch importer:** `BootstrapActivity` verifies file checksums before launch, updates missing files only, and keeps your local saves intact across updates.
- **Portable Windows setup app (`GoSSetup.exe`):** retro 16-bit gothic pixel-art GUI for checking your iOS 1.4.2 `.ipa`, organizing builds, signing APKs locally, and optionally installing directly to your phone over USB.

## How to set it up (Step-by-Step)

### What you need before starting
- A **Windows 10 or 11 (64-bit) PC**.
- Your own unmodified **iOS 1.4.2** `.ipa` file for *Castlevania: Grimoire of Souls*.
- An **Android phone** running **Android 8.0 or newer** (64-bit ARM64).
- A **USB cable** (optional, only if you want `GoSSetup.exe` to install the APK onto your phone for you).

### Steps
1. **Download the Windows setup tool:**
   - Open the [**Releases**](../../releases) page on GitHub.
   - Download **`GoSSetup-Windows-x64-preview.zip`** (do **not** download "Source code" unless you are a developer building from source).
   - Right-click the `.zip` file → **Extract All…** into a new, empty folder on your PC (for example, `C:\GoSSetup`).
2. **Open `GoSSetup.exe`:**
   - Double-click **`GoSSetup.exe`** inside that extracted folder.
   - Wait a few seconds for it to unpack and appear. *(If Windows SmartScreen shows "Windows protected your PC", click **More info** → **Run anyway**—the tool is not code-signed, and you can verify its `.sha256` file from the Releases page.)*
3. **Select and check your `.ipa` file:**
   - Drag and drop your **iOS 1.4.2** `.ipa` file onto the altar box in the window (or click **Browse…** to pick it).
   - Click **Check game file**. This verifies on your own PC that your `.ipa` is intact and matches the supported iOS 1.4.2 version. Nothing is ever uploaded.
4. **Preparing the Android APK *(current preview note)*:**
   - **Important:** `GoSSetup-Windows-x64-preview.zip` currently ships the **setup & file-verification tool only**—the separate game-compiling package needed to convert your `.ipa` into a playable `.apk` is **not bundled inside this download yet**.
   - Until that companion builder package is bundled, clicking **Prepare Android APK** will tell you the builder package is missing unless you point **Build provider…** to a separate local builder manifest from the maintainer (or compile locally from source—see [BUILDING.md](BUILDING.md)).
5. **Install onto your Android phone *(optional, once you have a built APK)*:**
   - You can either copy the finished `.apk` to your phone and tap it to install normally, **or** let `GoSSetup.exe` do it over USB:
   - On your phone: open **Settings → About phone** and tap **Build number** 7 times to unlock Developer Options, then open **Developer options** and turn on **USB debugging**.
   - Plug your phone into your PC with a USB cable and tap **Allow** on the phone's USB debugging prompt.
   - In `GoSSetup.exe`, click **Refresh**, pick your phone from the dropdown, and click **Install**. Your existing saves and app data are never wiped.

## Status

The story, hub, quests, in-game store, summons, roster, upgrades, and particle effects run on ARM64 Android hardware. Known items still being tracked:

- **Bluetooth audio routing:** connecting Bluetooth headphones mid-session can mute background music while sound effects continue playing. Workaround: connect Bluetooth headphones before launching the game.
- **Wider device & late-campaign testing:** broader GPU/Android coverage and late-campaign regression checks remain ongoing.
- **Standalone APK builder packaging:** the public `GoSSetup.exe` release currently verifies your `.ipa` and manages signing/installation, while the full `.ipa`-to-`.apk` builder package is not yet bundled in the release ZIP.

## Developer docs

- [BUILDING.md](BUILDING.md) — Android SDK/NDK diagnostic builds, host unit tests, and contributor rules.
- [installer/README.md](installer/README.md) — Technical details on how `GoSSetup.exe` is built and audited.
- [RELEASE_NOTES.md](RELEASE_NOTES.md) — `v1.0.0` changelog and supported iOS 1.4.2 file details.

## Reporting bugs

Include your Android version, GPU family, release version, reproduction steps, and expected vs. observed behavior. Keep reports text-only—never attach original `.ipa` files, `.apk` files, game assets, serial numbers, or personal save data.

## Credits & License

- [BLSNCVS / GoSRecomp](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp) — upstream static recompilation project ([MIT License](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp/blob/main/LICENSE)).
- [Unleashed Recompiled](https://github.com/hedge-dev/UnleashedRecomp) — inspiration for static recompilation.

Third-party licenses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Castlevania is a trademark of Konami.
