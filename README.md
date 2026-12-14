# Castlevania: Grimoire of Souls - Android

*Castlevania: Grimoire of Souls* (Apple Arcade, iOS 1.4.2) running natively on Android ARM64 through static recompilation.
Based on [GoSRecomp by BLSNCVS](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp), inspired by [Unleashed Recompiled](https://github.com/hedge-dev/UnleashedRecomp).

> **You need your own copy of the game:** the unmodified **iOS 1.4.2** `.ipa`.
> This repository contains **no** copyrighted game files (art, sound, text, original binaries, or save data). You must supply your own lawfully obtained iOS 1.4.2 `.ipa` on your PC or phone. Please do not ask for or share game files. Not affiliated with Konami, Apple, or Unity.

## Why this exists

*Castlevania: Grimoire of Souls* originally soft-launched on Android in 2019 as an online free-to-play gacha game whose servers shut down in September 2020, leaving that APK incomplete and unplayable. In 2021, Konami reworked and expanded the game for Apple Arcade (up through **1.4.2**), never bringing the finished edition back to Android.

This project brings the complete, self-contained **iOS 1.4.2** edition natively to Android ARM64 via static recompilation - eliminating server dependencies, preserving all later chapters and rebalanced progression, and restoring the in-game store completely offline.

## What's in it

- **Fully offline:** the game's server is emulated locally inside the port - no account, Apple Arcade subscription, or network connection required.
- **Restored store & progression:** the in-game store, summons, roster, quests, and upgrades work offline, with saves preserved across updates.
- **Native OpenGL ES 3.0 rendering:** Metal-to-GLES 3.0 shader pipeline with post-processing, bloom, and the full recompiled SPFX particle effects runtime.
- **60 fps pacing, touch & controller support:** locked 60 Hz presentation timing, Android touch input, officially tested Android controller support (Xbox, PlayStation, and Nintendo layouts with button remapping and crisp glyph icons), and every language the game shipped with.
- **Modern Android compatibility:** `arm64-v8a` only (Android 8.0 / API 26+), supporting both 4 KiB and 16 KiB device memory page sizes.
- **Game updates** — Use the same builder and device you used for the original installation. Keep your signing key and back up your saves before switching devices.
- **Portable Windows setup app (`GoSSetup.exe`):** retro 16-bit gothic pixel-art GUI for checking your iOS 1.4.2 `.ipa`, organizing builds, signing APKs locally, and optionally installing directly to your phone over USB.

## For Developers: Build & Test Locally

See `BUILDING.md` for full SDK/NDK `27.2.12479018` setup instructions. To verify changes locally before opening a pull request:
1. Run `ctest --test-dir build-host` for host parsers.
2. Run `python3 -m unittest discover -s tests` for Python regression tests.
3. Run `gitleaks git --redact --ignore-gitleaks-allow --config .gitleaks.toml .` for credential scanning.

## How to set it up (Step-by-Step)

> **Updating an existing game?** Back up your saves first. If Android rejects the update, **do not uninstall the game or clear its data**. Use the original builder and signing key. A different key can prevent Android from accepting the update.

### Generated APK release identity

Builder 1.1.5 creates game version `1.4.2-recompv17`. Rebuild and install the game to get the changes. Your iOS 1.4.2 file stays on your device.

### What you need before starting
- A **Windows 10 or 11 (64-bit) PC**.
- Your own unmodified **iOS 1.4.2** `.ipa` file for *Castlevania: Grimoire of Souls*.
- An **Android phone** running **Android 8.0 or newer** (64-bit ARM64).
- A **USB cable** (optional, only if you want `GoSSetup.exe` to install the APK onto your phone for you).
