# Third-Party Notices (Castlevania: Grimoire of Souls — Android ARM64)

The GoSRecomp source code is released under the project [LICENSE](LICENSE). No copyrighted Konami game assets, original Apple Arcade iOS `.ipa` files/executables/metadata, or personal save files are redistributed in this repository or its releases.

Prebuilt release packages (`GoSRecomp-Android-v1.1.10-Windows-x64.zip` and `GoSBuilder-Android-v1.1.10-arm64.apk`) bundle the third-party runtime and packaging components listed under **Shipped Alongside** below so end users can convert their own iOS 1.4.2 `.ipa` locally without installing Unity or the Android SDK/NDK.

## 1. Upstream Foundation

| Component | Source | License |
| :--- | :--- | :--- |
| GoSRecomp (static recompiler, SPFX/shader architecture, runtime references) | [BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp) | MIT License |
| UnleashedRecomp (static recompilation methodology inspiration) | [hedge-dev/UnleashedRecomp](https://github.com/hedge-dev/UnleashedRecomp) | Upstream project license |

## 2. Built Into the Binaries

| Component | Target | License / Terms |
| :--- | :--- | :--- |
| `libil2cpp`, Boehm GC (`bdwgc`), `zlib`, and `baselib` headers from Unity `2020.3.30f1` | `libil2cpp.so` | Unity Technologies' terms for the IL2CPP runtime sources (Boehm GC: MIT-style; zlib: zlib License) |
| Android NDK `libc++` (statically linked) | `lib*BundleWrapper.so`, `libSystemLangBundle.so`, `libSPFXUnityPlugin.so` | Apache License 2.0 with LLVM Exceptions |

## 3. Shipped Alongside (Release Downloads Only — Not in Git)

| Component | Where | License / Terms |
| :--- | :--- | :--- |
| Unity `2020.3.30f1` Android Player runtime (`libunity.so`, `libmain.so`, `classes.jar` compiled into `classes.dex`, `unity default resources`, `MonoBleedingEdge/etc/mono`) | `providers/runtime/android-runtime.zip` / `assets/runtime/android-runtime.zip` | Unity Technologies' terms |
| Android SDK Build-Tools (`aapt2`, `zipalign`, `apksigner`) & Platform-Tools (`adb`) | `providers/tools/` | Android SDK / Apache License 2.0 |
| Android `apksig` (`com.android.tools.build:apksig`) & AndroidX Core | `GoSBuilder-Android-v1.1.10-arm64.apk` | Apache License 2.0 |
| OpenJDK JRE (`java`, `keytool`) | `providers/tools/jre/` | GPL v2 with Classpath Exception |
| CPython `3.12`, Tcl/Tk (`8.6.15`), `tkinterdnd2` / TkDND (`2.10.3`), PyInstaller, Chaquopy (`17.2.0`), `UnityPy`, `tpk_ar`, `lz4`, `Pillow`, `attrs`, `fsspec` | `GoSSetup.exe`, `gos_builder.exe`, `GoSBuilder-Android-v1.1.10-arm64.apk` | Respective OSS licenses (PSF, Tcl/Tk, GPLv2 w/ Bootloader Exception, MIT, BSD-3, Apache 2.0) |

## 4. Build-Time Tooling Only

LLVM / Clang (`ld.lld`, `llvm-readelf`), Android NDK `27.2`, Gradle `8.9`, LIEF (Apache 2.0), Capstone (BSD 3-Clause), Il2CppDumper (MIT), and BuildForge.
