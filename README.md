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
- **Graphics** - The builder tests whether your phone can use improved text rendering. Older phones keep OpenGL ES 3.0.
- **60 fps pacing, touch & controller support:** locked 60 Hz presentation timing, Android touch input, officially tested Android controller support (Xbox, PlayStation, and Nintendo layouts with button remapping and crisp glyph icons), and every language the game shipped with.
- **Modern Android compatibility:** `arm64-v8a` only (Android 8.0 / API 26+), supporting both 4 KiB and 16 KiB device memory page sizes.
- **Game updates** — Use the same builder and device you used for the original installation. Keep your signing key and back up your saves before switching devices.
- **Portable Windows setup app (`GoSSetup.exe`):** retro 16-bit gothic pixel-art GUI for checking your iOS 1.4.2 `.ipa`, organizing builds, signing APKs locally, and optionally installing directly to your phone over USB.

## How to set it up (Step-by-Step)

> **Updating an existing game?** Back up your saves first. If Android rejects the update, **do not uninstall the game or clear its data**. Use the original builder and signing key. A different key can prevent Android from accepting the update.

### Generated APK release identity

Builder 1.1.10 creates game version `1.4.2-recompv20`. Rebuild and install the game to get the changes. Your iOS 1.4.2 file stays on your device.

If the opening movie fails to play, select **Skip opening video** before rebuilding. **Skip Apple Arcade startup splash** controls the Apple logos separately. Both options leave story movies intact.

### What you need before starting
- A **Windows 10 or 11 (64-bit) PC**.
- Your own unmodified **iOS 1.4.2** `.ipa` file for *Castlevania: Grimoire of Souls*.
- An **Android phone** running **Android 8.0 or newer** (64-bit ARM64).
- A **USB cable** (optional, only if you want `GoSSetup.exe` to install the APK onto your phone for you).

### Steps
1. **Download the Windows setup & builder package:**
   - Open the [**Releases**](../../releases) page on GitHub.
   - Download **`GoSRecomp-Android-v1.1.10-Windows-x64.zip`** (do **not** download "Source code" unless you are a developer building from source).
   - Right-click the `.zip` file -> **Extract All...** into a new, empty folder on your PC (for example, `C:\GoSSetup`). Keep `GoSSetup.exe` and the `providers` folder together in that extracted folder.
2. **Open `GoSSetup.exe`:**
   - Double-click **`GoSSetup.exe`** inside that extracted folder.
   - Wait a few seconds for it to unpack and appear. *(If Windows SmartScreen shows "Windows protected your PC", click **More info** -> **Run anyway** - the tool is not code-signed, and you can verify its `.sha256` file from the Releases page.)*
3. **Select and check your `.ipa` file:**
   - Drag and drop your **iOS 1.4.2** `.ipa` file onto the altar box in the window (or click **Browse...** to pick it).
   - Click **Check game file**. This verifies on your own PC that your `.ipa` is intact and matches the supported iOS 1.4.2 version. Nothing is ever uploaded.
4. **Build your Android APK locally:**
   - For the improved text mode, connect the target phone with USB debugging enabled, click **Refresh** and select it **before building**. Setup runs a small temporary graphics check on that phone. If you skip this or the check fails, Setup builds a compatible ES 3.0 APK.
   - Click **Prepare Android APK** and wait a few minutes while `GoSSetup` converts the shaders/assets from your `.ipa`, packages the Android runtime, and signs **`GoSRecomp.apk`** inside your chosen output folder.
5. **Install onto your Android phone:**
   - You can either copy the finished **`GoSRecomp.apk`** to your phone and tap it to install normally, **or** let `GoSSetup.exe` install it over USB:
   - On your phone: open **Settings -> About phone** and tap **Build number** 7 times to unlock Developer Options, then open **Developer options** and turn on **USB debugging**.
   - Plug your phone into your PC with a USB cable and tap **Allow** on the phone's USB debugging prompt.
   - In `GoSSetup.exe`, click **Refresh**, pick your phone from the dropdown, and click **Install**.

### Option B: Build Directly on Your Android Phone (No PC Needed)

> **Android builder download:** Download the latest builder from the [Releases](../../releases) page.

1. Download **`GoSBuilder-Android-v1.1.10-arm64.apk`** from the [**Releases**](../../releases) page directly on your phone (Android 8.0+ ARM64, ~5 GB free space recommended during conversion) and install it.
2. Open **GoSRecomp Builder**, tap **1. Select iOS 1.4.2 .ipa**, and pick your unmodified **iOS 1.4.2** `.ipa` file.
3. Tap **2. Build GoSRecomp.apk**. The builder checks your phone automatically, chooses the supported text mode and signs the APK locally.
4. Tap **3. Install GoSRecomp.apk** when finished (allow "Install unknown apps" for GoSRecomp Builder if prompted).

## Back up and restore saves

Close the game first. Keep your `.gosbak` file somewhere private, outside the game folder.

- **Windows** — Connect over USB, click **Refresh**, select your device and choose **Back up**. To restore, choose **Restore** and open **Review Windows backup** on the device.
- **Android** — Tap **Back up or restore saves** in the builder. Choose **Back up saves** or **Restore from file**.

Windows can back up older installations. Restoring and Android backups require game version `1.4.2-recompv17` or later. Save the 12-character backup ID. Match it with the ID on your device before confirming, especially if two backups use the same slots.

**Restore replaces every slot and the settings saved with them.** You may need to select your language again after reinstalling. Use **Undo last restore** to recover the previous set. Only open backups you trust.

## Status

The story, hub, quests, in-game store, summons, roster, upgrades, and particle effects run on ARM64 Android hardware. Known items still being tracked:

- **Controller support:** Gamepad Info labels, common controller layouts, D-pad/stick input, gameplay controls, and remapping are supported. Menu D-pad on pads that expose a Gamepad with idle D-pad controls still needs a rebuilt game after the next runtime refresh. More controller models still need testing. See [#35](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android/issues/35).
- **Startup video playback:** Startup movies are now emitted into both the direct APK asset namespace and the verified external payload namespace. Devices that still report the video dialog should include the device model and Android media codec details in an issue. [#33](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android/issues/33) is waiting on device confirmation of the v1.1.9 skip clips.
- **Bluetooth audio routing:** connecting Bluetooth headphones mid-session can mute background music while sound effects continue playing. Workaround: connect Bluetooth headphones before launching the game.
- **Wider device & late-campaign testing:** broader GPU/Android coverage and late-campaign regression checks remain ongoing.

## Developer docs

- [BUILDING.md](BUILDING.md) - Android SDK/NDK diagnostic builds, host unit tests, and contributor rules.
- [installer/README.md](installer/README.md) - Technical details on how `GoSSetup.exe` is built and audited.
- [RELEASE_NOTES.md](RELEASE_NOTES.md) - current release changelog and supported iOS 1.4.2 file details.

## Reporting bugs

Include your Android version, GPU family, release version, reproduction steps, and expected vs. observed behavior. Keep reports text-only - never attach original `.ipa` files, `.apk` files, game assets, serial numbers, or personal save data.

## Support

If you find my open-source tools and projects useful, you can support ongoing development on [Ko-fi](https://ko-fi.com/jukenews). Donations are completely optional and never required.

- **[GoFundMe](https://gofund.me/267a0abd9)** — help me pay for my medical bills (optional and never required).

## Credits & License

- [BLSNCVS / GoSRecomp](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp) - upstream static recompilation project ([MIT License](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp/blob/main/LICENSE)).
- [Unleashed Recompiled](https://github.com/hedge-dev/UnleashedRecomp) - inspiration for static recompilation.

Third-party licenses are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Castlevania is a trademark of Konami.
