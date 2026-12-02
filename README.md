# Castlevania: Grimoire of Souls — Android

*Castlevania: Grimoire of Souls* (Apple Arcade, iOS 1.4.2) running natively on Android ARM64 through static recompilation.
Based on [GoSRecomp by BLSNCVS](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp), inspired by [Unleashed Recompiled](https://github.com/hedge-dev/UnleashedRecomp).

> **You need your own copy of the game:** the unmodified **iOS 1.4.2** `.ipa`.
> This repository contains no game code, assets, keys, or save data. A release does not ship original game files (art, sound, text, or game binaries); you must supply your own lawfully obtained IPA and a trusted local build provider to produce an Android APK. Please do not request or share game files. Not affiliated with Konami, Apple, or Unity.

## Why this exists

*Castlevania: Grimoire of Souls* originally soft-launched on Android in 2019 as an online free-to-play gacha game whose servers shut down in September 2020, leaving that APK incomplete and unplayable. In 2021, Konami reworked and expanded the game for Apple Arcade (up through **1.4.2**), never bringing the finished edition back to Android.

This project brings the complete, self-contained **iOS 1.4.2** edition natively to Android ARM64 via static recompilation—eliminating server dependencies, preserving all later chapters and rebalanced progression, and restoring the in-game store completely offline.

## What's in it

- **Fully offline:** the game's server is emulated locally inside the port—no account, Apple Arcade subscription, or network connection required.
- **Restored store & progression:** the in-game store, summons, roster, quests, and upgrades work offline, with saves preserved across updates.
- **Native OpenGL ES 3.0 rendering:** Metal-to-GLES 3.0 shader pipeline with post-processing, bloom, and the full recompiled SPFX particle effects runtime.
- **60 fps pacing & touch controls:** locked 60 Hz presentation timing, Android touch input, and every language the game shipped with.
- **Modern Android compatibility:** `arm64-v8a` only (Android 8.0 / API 26+), supporting both 4 KiB and 16 KiB device memory page sizes.
- **Save-safe setup & first-launch importer:** `BootstrapActivity` verifies payload SHA-256 checksums before launch, updates missing files only, and keeps your local saves intact across same-signer updates.
- **Portable Windows setup tool (`GoSSetup.exe`):** retro 16-bit gothic pixel-art GUI for drag-and-drop iOS 1.4.2 IPA verification, local provider orchestration, persistent APK signing, payload auditing, and optional USB ADB installation.

## Status

The story, hub, quests, in-game store, summons, roster, upgrades, and particle effects run on ARM64 Android hardware. Known items still being tracked:

- **Bluetooth audio routing:** connecting Bluetooth headphones mid-session can mute background music while sound effects continue playing. Workaround: connect Bluetooth headphones before launching the game.
- **Wider device & late-campaign testing:** broader GPU/Android coverage and late-campaign regression checks remain ongoing.
- **Clean-room build provider:** this public repository ships source code, build tooling, and the Windows `GoSSetup` preview without bundled proprietary game assets or a bundled build provider.

## Installing & Building

- See [installer/README.md](installer/README.md) for using `GoSSetup.exe` on Windows.
- See [BUILDING.md](BUILDING.md) for Android SDK/NDK diagnostic builds, host unit tests, and contributor guidelines.
- See [RELEASE_NOTES.md](RELEASE_NOTES.md) for the `v1.0.0` changelog and supported iOS 1.4.2 donor details.

## Reporting bugs

Include your Android version, GPU family, release version, reproduction steps, and expected vs. observed behavior. Keep reports text-only—never attach original `.ipa` files, `.apk` files, game assets, serial numbers, or personal save data.

## Credits & License

- [BLSNCVS / GoSRecomp](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp) — upstream static recompilation project ([MIT License](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp/blob/main/LICENSE)).
- [Unleashed Recompiled](https://github.com/hedge-dev/UnleashedRecomp) — inspiration for static recompilation.

Third-party licenses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Castlevania is a trademark of Konami.
