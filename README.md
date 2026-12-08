# Castlevania: Grimoire of Souls â€” Android

*Castlevania: Grimoire of Souls* (Apple Arcade, iOS 1.4.2) running natively on Android ARM64 through static recompilation.
Based on [GoSRecomp by BLSNCVS](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp), inspired by [Unleashed Recompiled](https://github.com/hedge-dev/UnleashedRecomp).

> **You need your own copy of the game:** the unmodified **iOS 1.4.2** `.ipa`.
> This repository contains **no** copyrighted game files (art, sound, text, original binaries, or save data). You must supply your own lawfully obtained iOS 1.4.2 `.ipa` on your own PC. Please do not ask for or share game files. Not affiliated with Konami, Apple, or Unity.

## Why this exists

*Castlevania: Grimoire of Souls* originally soft-launched on Android in 2019 as an online free-to-play gacha game whose servers shut down in September 2020, leaving that APK incomplete and unplayable. In 2021, Konami reworked and expanded the game for Apple Arcade (up through **1.4.2**), never bringing the finished edition back to Android.

This project brings the complete, self-contained **iOS 1.4.2** edition natively to Android ARM64 via static recompilationâ€”eliminating server dependencies, preserving all later chapters and rebalanced progression, and restoring the in-game store completely offline.

## What's in it

- **Fully offline:** the game's server is emulated locally inside the portâ€”no account, Apple Arcade subscription, or network connection required.
- **Restored store & progression:** the in-game store, summons, roster, quests, and upgrades work offline, with saves preserved across updates.
- **Native OpenGL ES 3.0 rendering:** Metal-to-GLES 3.0 shader pipeline with post-processing, bloom, and the full recompiled SPFX particle effects runtime.
- **60 fps pacing, touch & controller support:** locked 60 Hz presentation timing, Android touch input, officially tested Android controller support (Xbox, PlayStation, and Nintendo layouts with button remapping and crisp glyph icons), and every language the game shipped with.
- **Modern Android compatibility:** `arm64-v8a` only (Android 8.0 / API 26+), supporting both 4 KiB and 16 KiB device memory page sizes.
- **Save-safe setup & first-launch importer:** `BootstrapActivity` verifies file checksums before launch, updates missing files only, and keeps your local saves intact across updates.
- **Portable Windows setup app (`GoSSetup.exe`):** retro 16-bit gothic pixel-art GUI for checking your iOS 1.4.2 `.ipa`, organizing builds, signing APKs locally, and optionally installing directly to your phone over USB.

## How to set it up (Step-by-Step)

### Generated APK release identity

The generated game APK uses the iOS 1.4.2 identity `1.4.2-recompv16` and Android `versionCode=116` in the current release. Each subsequent compatible update increments only the final release digit. The output filename remains `GoSRecomp.apk` so GoSSetup and the Android builder can replace it safely. Users supply an iOS 1.4.2 `.ipa`; the provider accepts only the pinned donor identities. Before any builder or release work, read [BUILDING.md](BUILDING.md) and the private Google Drive `Agent Progress | Read First` handoff. Test both builders from IPA through signed APK and perform a same-signer upgrade check before publishing.

### What you need before starting
- A **Windows 10 or 11 (64-bit) PC**.
- Your own unmodified **iOS 1.4.2** `.ipa` file for *Castlevania: Grimoire of Souls*.
- An **Android phone** running **Android 8.0 or newer** (64-bit ARM64).
- A **USB cable** (optional, only if you want `GoSSetup.exe` to install the APK onto your phone for you).

### Steps
1. **Download the Windows setup & builder package:**
   - Open the [**Releases**](../../releases) page on GitHub.
   - Download **`GoSRecomp-Android-1.1.3-Windows-x64.zip`** (do **not** download "Source code" unless you are a developer building from source).
   - Right-click the `.zip` file â†’ **Extract Allâ€¦** into a new, empty folder on your PC (for example, `C:\GoSSetup`). Keep `GoSSetup.exe` and the `providers` folder together in that extracted folder.
2. **Open `GoSSetup.exe`:**
   - Double-click **`GoSSetup.exe`** inside that extracted folder.
   - Wait a few seconds for it to unpack and appear. *(If Windows SmartScreen shows "Windows protected your PC", click **More info** â†’ **Run anyway**â€”the tool is not code-signed, and you can verify its `.sha256` file from the Releases page.)*
3. **Select and check your `.ipa` file:**
   - Drag and drop your **iOS 1.4.2** `.ipa` file onto the altar box in the window (or click **Browseâ€¦** to pick it).
   - Click **Check game file**. This verifies on your own PC that your `.ipa` is intact and matches the supported iOS 1.4.2 version. Nothing is ever uploaded.
4. **Build your Android APK locally:**
   - Click **Prepare Android APK** and wait a few minutes while `GoSSetup` converts the shaders/assets from your `.ipa`, packages the Android runtime, and signs **`GoSRecomp.apk`** inside your chosen output folder.
5. **Install onto your Android phone:**
   - You can either copy the finished **`GoSRecomp.apk`** to your phone and tap it to install normally, **or** let `GoSSetup.exe` install it over USB:
   - On your phone: open **Settings â†’ About phone** and tap **Build number** 7 times to unlock Developer Options, then open **Developer options** and turn on **USB debugging**.
   - Plug your phone into your PC with a USB cable and tap **Allow** on the phone's USB debugging prompt.
   - In `GoSSetup.exe`, click **Refresh**, pick your phone from the dropdown, and click **Install**. Your existing saves and app data are never wiped.

### Option B: Build Directly on Your Android Phone (No PC Needed)

> **Android builder download:** Use the [release page’s Checksums table](../../releases/latest#checksums-sha-256) and the `.sha256` file next to the APK to verify the exact download. Replacement APKs can use the same filename but have a different checksum. For the classic-ZIP large-APK cutoff, see [issue #4](../../issues/4) and the [release checklist](BUILDING.md#large-apk-packaging-android-builder).

1. Download **`GoSBuilder-Android-1.1.3-arm64.apk`** from the [**Releases**](../../releases) page directly on your phone (Android 8.0+ ARM64, ~5 GB free space recommended during conversion) and install it.
2. Open **GoSRecomp Builder**, tap **1. Select iOS 1.4.2 .ipa**, and pick your unmodified **iOS 1.4.2** `.ipa` file.
3. Tap **2. Build GoSRecomp.apk** and wait a few minutes while it converts your game assets/shaders locally and signs the APK with your phone's local key.
4. Tap **3. Install GoSRecomp.apk** when finished (allow "Install unknown apps" for GoSRecomp Builder if prompted).

## Status

The story, hub, quests, in-game store, summons, roster, upgrades, and particle effects run on ARM64 Android hardware. Known items still being tracked:

- **Supported `.ipa` variants:** The builder accepts the unmodified original **iOS 1.4.2** `.ipa` (`f331e11e...`) and the compatible offline-patched variant (`7405318f...`). Both must contain the pinned iOS 1.4.2 metadata and assets. No other donor identities are accepted.
- **Controller mapping & remapping ([#2](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android/issues/2)):** Now included and working in **`v1.1.2` / `v1.1.3`** — **Gamepad Info** renders crisp button glyph labels instead of blank boxes, Xbox/PlayStation/Nintendo layouts switch dynamically, D-pad/stick inputs work in menus and gameplay, and button remapping works. *(So far only tested on physical Android hardware with a single **Nintendo Switch Pro Controller**; not yet tested across a wide range of third-party controllers. Dual-screen DS-style custom map/bestiary features remain out of scope.)*
- **Startup video playback:** Startup movies are now emitted into both the direct APK asset namespace and the verified external payload namespace. Devices that still report the video dialog should include the device model and Android media codec details in an issue.
- **Bluetooth audio routing:** connecting Bluetooth headphones mid-session can mute background music while sound effects continue playing. Workaround: connect Bluetooth headphones before launching the game.
- **Wider device & late-campaign testing:** broader GPU/Android coverage and late-campaign regression checks remain ongoing.

## Developer docs

- [BUILDING.md](BUILDING.md) â€” Android SDK/NDK diagnostic builds, host unit tests, and contributor rules.
- [installer/README.md](installer/README.md) â€” Technical details on how `GoSSetup.exe` is built and audited.
- [RELEASE_NOTES.md](RELEASE_NOTES.md) â€” current release changelog and supported iOS 1.4.2 file details.

## Reporting bugs

Include your Android version, GPU family, release version, reproduction steps, and expected vs. observed behavior. Keep reports text-onlyâ€”never attach original `.ipa` files, `.apk` files, game assets, serial numbers, or personal save data.

## Support

If you find my open-source tools and projects useful, you can support ongoing development on [Ko-fi](https://ko-fi.com/jukenews). Donations are completely optional and never required.

## Credits & License

- [BLSNCVS / GoSRecomp](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp) â€” upstream static recompilation project ([MIT License](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp/blob/main/LICENSE)).
- [Unleashed Recompiled](https://github.com/hedge-dev/UnleashedRecomp) â€” inspiration for static recompilation.

Third-party licenses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Castlevania is a trademark of Konami.
