# Castlevania: Grimoire of Souls (Android ARM64) release notes

## Unreleased

- Windows builder APKs now 4-byte-align stored entries at write time, matching the on-device builder. Direct installs no longer depend on a later zipalign pass.
- Setup rejects a signed APK whose stored `resources.arsc` is still unaligned after zipalign.
- The Android builder install check reads signing certificates and version codes on API 28 and later.
- Gamepad and legacy Android D-pad input now also read Unity arrow KeyCodes and HAT axes, so menus can move when the Input System D-pad stays idle.
- The Unity activity requests a 60 Hz display mode at the current resolution when it resumes.

## v1.1.10 - Android builder update for game v20

Both builders produce `1.4.2-recompv20`. If v20 is already working, keep playing without rebuilding. When you rebuild, the Android builder advances the installed version code so Android can treat the new APK as an update. The Windows builder uses matching version labels.

## v1.1.9 - Startup video skip compatibility

Both skip options now use a half-second blank video with silent audio to address
playback errors on some devices. Original videos are unchanged when both switches
are off. Rebuild the game to get `1.4.2-recompv20`. Device confirmation is pending.

## v1.1.8 - Opening video playback and optional skip

- Both builders now put the opening movie in both locations the game can use at startup.
- Choose **Skip opening video** to replace the intro with a brief blank clip. The Apple splash switch remains separate. Story movies are unchanged.
- Windows can now prepare larger APKs with the original opening movie included.
- Back up your saves, then rebuild and install `1.4.2-recompv19` with the same builder and signing key. [Odin 3 Max playback](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android/issues/31) still needs confirmation.

## v1.1.7 - Improved text on supported phones

- Both builders test a new way to display outlined text that can appear as black boxes. This affects stage banners, hit counters and other labels. The [F7 tutorial report](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android/issues/23) still needs a retest.
- Android checks your phone automatically. In Windows, connect your phone and choose **Refresh** and your phone before **Prepare Android APK**. If the check fails or you build without a phone, the game keeps its OpenGL ES 3.0 settings.
- Switching modes now refreshes the affected files. The builder shows the mode it used when the build finishes.
- Rebuild and install `1.4.2-recompv18` with the same builder and signing key as before. Back up saves before updating. Updating the builder alone leaves your game unchanged.

## What's new in `v1.1.6`

* **Rust-Accelerated Shader Rewriter (`gles3-rewrite-rs`):** Extracted the pure GLES3 shader rewriter (`tools/shaders/gles3_rewrite.py`) and enabled the 5 fastest native Rust functions (`select_helpers` **26.0×**, `rewrite_body_to_glsl` **6.4×**, `rewrite_comparisons` **5.0×**, `strip_half_literals` **3.1×**, `tokenize_glsl` **2.0×**). Passed `rust-anything gate` (`1,889/1,889` recorded + `615` held-out cases).
* **Rust Binary Shader Table Writer (`shader-blob-rs`):** Extracted binary Unity subprogram table helpers (`tools/shaders/shader_blob.py`) and enabled `write_entries` in Rust (**6.6×** faster; `2,931 ns` -> `444 ns`). Passed `rust-anything gate` (`639/639` recorded + `142` held-out cases, `100%` line coverage).
* **Synced Windows & Android Builders (`v1.1.6`):** Bundled native Rust shader extensions into `GoSRecomp-Android-v1.1.6-Windows-x64.zip` and synced the shared shader pipeline modules into `GoSBuilder-Android-v1.1.6-arm64.apk`.
* **CI & Signing Hygiene (`45f962d`):** Pinned GitHub Actions versions and cleaned temporary APK signing files.

---

## What's new in `v1.1.3`

* **Fixed `"No provider data."` in `GoSSetup.exe` ([#13](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android/issues/13)):** Fixed a `profile_id` mismatch (`"ios-1.4.2-build101"` vs `"ios-1.4.2"`) in the `v1.1.2` provider manifest (`providers/default.json`) that caused `GoSSetup.exe` to report `"This provider cannot rebuild Android from the supported original iOS game image"` / `build_available: False`.
* **Fixed Controller D-Pad Menu Navigation:** Mirrored D-pad directions onto `m_flags_default` (`kFlagsDefault`) in addition to `m_flags` inside `gsJoystick$$NewInputDevices`, fixing menus that poll `GetKeyDownDefaultKeyMap` for D-pad movement.
* **Smaller Runtime & Lower APK Overhead (~89 MiB Saved):** Stripped non-dynamic symbol/string tables (`--strip-unneeded`) from `libil2cpp.so` (`543.6 MB` -> `450.1 MB`) while keeping 16 KiB ELF segment alignment and `.dynsym` exports (`il2cpp_init`) intact for faster transfers and lower disk/mmap footprint on entry-level devices.

---

## `v1.1.2` controller support & fast-launch release

* **Controller Support Now Working (Button Labels, Mapping & Remapping):**
  * Fixed blank button icons on **Gamepad Info** via 4x supersampled Android vector stroke glyphs (`libSymbolImageBundleWrapper.so`) and `IsJoystickSymbolImageEnabled` override.
  * Wired the native iOS 1.4.2 `gsJoystick` controller hooks, `NewInputDevices` (Unity Input System + legacy Android fallback + D-pad mirroring + connect callback), `IsTrigger`, dynamic Xbox/PlayStation/Nintendo layout detection (`_setControllerFamily`), and live button remapping (`outMenuGameSettingControlJoyStickInputCheck::Update`).
  * **Testing note:** Officially tested on physical Android ARM64 hardware (`1.4.2-recompv13`) with a **Nintendo Switch Pro Controller** — crisp button icons, gameplay controls, and remapping all work. It has **not yet been tested across a wide range of controllers** (Xbox, DualSense, 8BitDo, Backbone, etc.); if your controller has unmapped buttons or quirks, please open/re-open an issue with your controller model, connection type (USB/Bluetooth), and Android device details.
* **Faster Subsequent Launches:** Android `BootstrapActivity` records `gos-payload.stamp` after verified payload extraction so subsequent launches with unchanged metadata skip redundant per-file hashing while still verifying missing files.

---

## `v1.1.1` controller and large-APK refresh

* **Controller input:** The bundled Unity activity forwards standard Android `SOURCE_GAMEPAD`/`SOURCE_JOYSTICK` key and generic-motion events to Unity. The refreshed iOS 1.4.2 runtime reaches `UnityPlayerActivity`, but its native `gsJoystick` action/remap table is still missing, so **Gamepad Info** can show blank labels. Controller compatibility is not claimed until that native provider hook is verified on a physical pad.
* **Large APK delivery:** The replacement Android builder is rebuilt from the current source, includes the runtime pack, retains classic ZIP records above the old cutoff, and passes alignment plus APK v2/v3 verification. SHA-256: `1801527d137e1d2965f924d20696e11219f6d826ab54ad10e75f02141af1afae`. Physical large-build/title-screen coverage remains a separate follow-up.
* **Build identity:** Generated APK is `org.gosrecomp.android`, `1.4.2-recompv2`, versionCode `102`. The existing Slot 1 save was backed up and restored during device validation.

The startup-video codec issue and Bluetooth headphone BGM routing remain device-specific follow-ups.

---

> **You need your own copy of the game:** the unmodified **iOS 1.4.2** `.ipa`.
> This release bundles `GoSSetup.exe` and the local standalone BYO-IPA builder (`providers/`). No copyrighted Konami game assets, original iOS `.ipa` files/executables, or save data are included—all game asset/shader conversion happens locally on your PC using your own `.ipa`.

---

## How to use this release

### Windows PC (`GoSRecomp-Android-1.1.3-Windows-x64.zip`)
1. Download **`GoSRecomp-Android-1.1.3-Windows-x64.zip`** below and extract the entire archive into a new, empty folder on your Windows 10/11 PC (keep `GoSSetup.exe` and `providers/` together).
2. Open **`GoSSetup.exe`** (wait a few seconds for startup).
3. Drag and drop your own unmodified **iOS 1.4.2** `.ipa` onto the window and click **Check game file** to verify it locally on your PC.
4. Click **Prepare Android APK** and wait a few minutes while it converts your game files and builds/signs **`GoSRecomp.apk`**. This refresh emits `1.4.2-recompv2`; future updates increment only the final release digit (`v3`, `v4`, and so on).
5. Transfer **`GoSRecomp.apk`** to your Android 8.0+ ARM64 phone or use **Refresh** → **Install** in `GoSSetup.exe` over USB.

### Directly on Android — No PC Needed (`GoSBuilder-Android-1.1.3-arm64.apk`)
1. Download and install **`GoSBuilder-Android-1.1.3-arm64.apk`** on your Android 8.0+ ARM64 phone (~5 GB free space recommended during conversion).
2. Open **GoSRecomp Builder**, select your unmodified **iOS 1.4.2** `.ipa`, tap **Build GoSRecomp.apk**, and tap **Install GoSRecomp.apk** when finished.

---

## What's new in `v1.1.0`

* **Fixed Black / Dark UI Text on Adreno & Strict GLSL ES 3.00 GPUs:** Replaced invalid `mix(ivecN/uvecN, ..., bvecN)` helper calls emitted by the Metal-to-GLES 3.00 shader translator (`_sel`) with component-wise ternary selections, resolving black/unreadable text boxes and dialog overlays on Snapdragon/Adreno devices.
* **Faster Stage & Screen Loading (~45% Smaller Shader Payload):** Trimmed unused helper functions per translated shader stage in `msl2gles3.py` (`_select_helpers`), cutting `unity_builtin_extra` translated shader size from `1,781,244` bytes down to `987,112` bytes (~794 KB saved) for noticeably faster shader parsing and transitions.
* **Fixed On-Device Builder (`GoSBuilder-Android-1.1.0-arm64.apk`):**
  * Fixed the `FileNotFoundError` (`AssetFinder/app/gos_android_ondevice.py`) by loading the Chaquopy-bundled Python module directly rather than reading an unpacked AssetFinder path.
  * Fixed APK v2/v3 on-device signing (`LocalApkSigner`) with RFC 5280 `GeneralizedTime` validity dates, deterministic signature verification, and 4-byte ZIP alignment for `ZIP_STORED` entries.
* **Restored Original App Icon:** Decodes Apple `CgBI` PNGs from your `.ipa` so the generated `GoSRecomp.apk` (`1.4.2-recompv1` / `versionCode 101`) keeps the original game icon on both the Windows and Android builders.
* **Updated Third-Party & Runtime Attribution:** Updated [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) and release manifests for `v1.1.0`.

---

## What's in `v1.0.0` (baseline)

* **Fully Offline with Restored Store:** The game's server is emulated locally inside the port—no account or network connection needed. The in-game store, summons, roster, quests, and upgrades are all restored and playable offline.
* **Native OpenGL ES 3.0 SPFX Particle Engine:** Replaces the stub effects plugin with the full recompiled SPFX runtime running directly on Unity's GLES 3.0 context (`0` GL compile/link errors).
* **Open & Foggy-Stage Flicker Eliminated:**
  * Upgraded all **168/168** SPFX ARM64 exclusive-atomic sites (`ldxr`/`ldaxr`/`stxr`/`stlxr`/`clrex`) to thread-local hardware CAS (`spfx_exclusive_monitor.h`), eliminating multi-core worker races under continuous mist and fog emitters.
  * Added a GLES 3.0 `GL_TEXTURE_MAX_LEVEL` mipmap-completeness guard (`spfx_mipmap_guard.h`) so level-0 SPFX fog and distortion textures never sample solid black on mobile GPUs.
  * Added a cached 2-stage GLES 3.0 MSAA-resolve + HDR/sRGB-to-`GL_RGBA8` framebuffer copy path (`spfx_color_source.h`), guest VAO-0 sandboxing + 8-bit `GLboolean` masking + full `SaveGl`/`RestoreGl` state isolation (`ios142_gl_isolation.py`), and link-time uniform caching (`spfx_parameter_pair.h`).
* **GLES 3.0 Shader Pipeline Parity (`S-1`–`S-8`):** Hardware-tier VS/FS pairing, fail-closed pass preflight, `#version 300 es` `UNITY_LOCATION`, preserved texel offsets and 3D `ivec3` `texelFetch`, cascaded matrix array layout, NaN/Inf-safe shader math guards, and PostProcessing Y-flip / local qualifier fixes.
* **Locked Native 60 Hz Presentation:** Display-mode pacing (`preferredDisplayModeId`, `preferredRefreshRate`, and Android 11+ `Surface.setFrameRate`) keeps combat and frame timing consistent at 60 fps.
* **4 KiB & 16 KiB Android Page-Size Ready:** All packaged `arm64-v8a` native libraries pass both 4 KiB and 16 KiB `PT_LOAD` ELF alignment and `DT_NEEDED` dependency closure checks (`minSdk 26`).
* **Save-Safe First-Launch Importer:** `BootstrapActivity` verifies SHA-256 payload hashes into app-scoped storage before launching Unity, updates missing files only, and preserves existing local saves across same-signer updates.
* **Retro Gothic Pixel-Art `GoSSetup.exe` (`v1.0.0`):**
  * Focused cleanly on **iOS 1.4.2**.
  * Original 16-bit procedural pixel-art desktop UI (castle battlement header with flickering sconces, 3-stage HUD tracker, Grimoire drop zone, segmented vitality progress gauge, and DPI-aware non-clipping layout).

---

## Supported Game File (iOS 1.4.2)

| Field | Expected Value |
| :--- | :--- |
| Supported Version | `1.4.2` (IL2CPP metadata v27, Unity `2020.3.30f1`) |
| `UnityFramework` SHA-256 | `f331e11ebefafb926135003a1b101b23bbd2ec278f586ffbe1a0be23301c1ffb` |
| `global-metadata.dat` SHA-256 | `d24ac3c50cdcef981d69519ef7f695be39763472495708efcbee5a6cf8df3250` |
| Android Package ID | `org.gosrecomp.android` (ARM64 `arm64-v8a`, `minSdk 26`) |

> **Note on `.ipa` variants:** The builder accepts both the unmodified original iOS 1.4.2 `.ipa` (`f331e11e...`) and the compatible offline-patched variant (`7405318f...`). The pinned iOS 1.4.2 metadata and asset identities are still required; no other donor identities are accepted.

---

## Known Issues

* **Startup Video Error Loop ([#3](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android/issues/3)):** Startup movies are now placed in both the direct APK asset namespace and the verified external payload namespace. Device-specific media codec failures may still require follow-up.
* **Controller input & remapping ([#2](https://github.com/Tralalerotralala-png/Castlevania-GoS-Android/issues/2)):** Officially tested and working on Android ARM64 hardware (`1.4.2-recompv13`). The native iOS 1.4.2 `gsJoystick` mapping/remap hooks, `IsJoystickSymbolImageEnabled`, and Android vector glyph labels (`libSymbolImageBundleWrapper.so` / `libGCControllerBundleWrapper.so`) resolve the `v1.1.1` blank **Gamepad Info** labels and enable button remapping in the upcoming runtime refresh. *(DS-style dual-screen custom map/bestiary UI mods remain out of scope.)*
* **Bluetooth Headphone BGM Routing:** Connecting Bluetooth headphones mid-session can pause background music while sound effects continue playing. Workaround: connect Bluetooth headphones before launching the game.
* **Wider Hardware & Late-Campaign Coverage:** Broader cross-GPU validation and late-campaign regression checks are ongoing.
* **ComputeShader Parity:** The 12 Metal-only PostProcessing `ComputeShader` assets remain deferred unless a later stage requires GLES 3.1 compute translation.

---

## Credits & Legal

Independent fan project based on [GoSRecomp by BLSNCVS](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp) (MIT License). Not affiliated with or endorsed by Konami, Apple, or Unity. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for component and license attributions.
