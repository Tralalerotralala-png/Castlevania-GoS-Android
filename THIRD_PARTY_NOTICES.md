# Third-Party Notices (Castlevania: Grimoire of Souls — Android ARM64)

This Android ARM64 port is an independent fan project based on [GoSRecomp by BLSNCVS](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp) (MIT License). Source files in this repository are released under the project's license; local builds and optional setup packages also interact with or include the third-party components below.

No copyrighted Konami game assets, original Apple Arcade iOS executables/metadata, personal save files, or proprietary Unity engine binaries are redistributed in this repository or its releases.

## 1. Upstream Foundation

| Component | Source | License |
| :--- | :--- | :--- |
| GoSRecomp (static recompiler, SPFX/shader architecture, runtime references) | [BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp](https://github.com/BLSNCVS/Castlevania-Grimoire-of-Souls-Recomp) | MIT License |
| UnleashedRecomp (static recompilation methodology inspiration) | [hedge-dev/UnleashedRecomp](https://github.com/hedge-dev/UnleashedRecomp) | Upstream project license |

## 2. Linked / Built Into Local Android Binaries (User-Built Locally)

| Component | Target | License / Terms |
| :--- | :--- | :--- |
| `libil2cpp`, Boehm GC (`bdwgc`), `zlib`, and `baselib` headers from Unity 2020.3.30f1 | `libil2cpp.so` (locally linked) | Unity Technologies' terms for Unity IL2CPP runtime sources (Boehm GC: MIT-style; zlib: zlib License) |
| Android NDK `libc++` (statically linked into Android plugin `.so`s) | `lib*BundleWrapper.so`, `libSystemLangBundle.so`, `libSPFXUnityPlugin.so` | Apache License 2.0 with LLVM Exceptions |
| Unity 2020.3.30f1 Android Player runtime (`libunity.so`, `libmain.so`, `classes.jar`) | Local user-built APK only (never redistributed in Git) | Unity Technologies' terms |

## 3. Build, Conversion, Verification & Installer Tooling (Host / Build-Time Only)

| Component | Purpose | License |
| :--- | :--- | :--- |
| Python 3 + Standard Library | Build orchestration, shader translation, static audits, `GoSSetup` | PSF License |
| Tcl / Tk & `tkinterdnd2` / TkDND | Desktop GUI & native file drag-and-drop in `GoSSetup.exe` (bundled verbatim notices in `installer/licenses/`) | Tcl/Tk License / BSD-style |
| PyInstaller (Windows `GoSSetup.exe` preview only) | Bundling portable Windows setup executable | GPL v2 with Bootloader Exception |
| UnityPy | Reading/converting Unity SerializedFiles & AssetBundles locally | MIT License |
| lz4 (`python-lz4`) | LZ4 block compression/decompression for Unity shader blobs | BSD 3-Clause License |
| Pillow (PIL) | Decoding donor CgBI app icons locally | MIT-CMU License |
| LIEF | Mach-O / ELF binary inspection | Apache License 2.0 |
| Capstone | ARM64 disassembly during static recompilation | BSD 3-Clause License |
| Il2CppDumper | Metadata / method signature extraction during translation | MIT License |
| LLVM / Clang / `ld.lld` (Android NDK) | ARM64 compilation, linking, and ELF inspection (`llvm-readelf`) | Apache License 2.0 with LLVM Exceptions |
| Android SDK Build-Tools (`aapt2`, `d8`, `zipalign`, `apksigner`) & `adb` | Local APK packaging, signing, and explicit device installation | Android SDK / Apache License 2.0 |
| OpenJDK (`javac`, `jar`, `java`, `keytool`) | Compiling `BootstrapActivity` / Android Java sources and running `d8`/`apksigner` | GPL v2 with Classpath Exception |
| BuildForge | Generic multi-stage local build scheduling, fingerprinting, and ELF page checks | Project repository license |
