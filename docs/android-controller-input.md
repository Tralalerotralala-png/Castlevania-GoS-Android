# Android controller input bridge

The iOS 1.4.2 runtime uses Unity's Android activity as its input boundary.
`GamePlayerActivity` remaps gamepad Back to Select, then lets Unity's
`UnityPlayerActivity` dispatch keys and generic motion. Standard buttons
(`BUTTON_A`, `BUTTON_B`, shoulders, D-pad) and axes reach Unity through that
base activity. The optional `AndroidControllerBridge` HAT helper is present in
bootstrap sources and is not wired into the packaged activity.

### Native mapping and button glyph fixes

The clean-room provider validates the seven current `gsJoystick`, `mvUiManager`,
and remap (`outMenuGameSettingControlJoyStickInputCheck`) symbols against the
owner-supplied iOS 1.4.2 `script.json` at
`tools/local_checkpoint/ios142_controller.py` and emits a private native hook compiled into the provider `libil2cpp.so`:

- `gsJoystick$$NewInputDevices`: reads Unity Input System `Gamepad` controls
  (`buttonSouth`/`buttonEast`/`buttonNorth`/`buttonWest`, shoulders, triggers,
  thumbstick presses, start/select, dual sticks, D-pad) with an Android legacy
  `Input` fallback. Gamepad D-pad also ORs Unity arrow KeyCodes 273-276 and HAT
  axes 4/5 so menus still move when the Input System D-pad stays idle. The hook mirrors
  D-pad onto the left stick / `LSTICK_*` flags in both `m_flags` and `m_flags_default` (`GetKeyDownDefaultKeyMap` menus), calls
  `callbackJoystickConnection(true)` when transitioning to connected, and notifies
  `libGCControllerBundleWrapper.so` (`_setControllerFamily`) dynamically for
  Xbox / PlayStation / Nintendo button layouts.
- `gsJoystick$$IsTrigger`: evaluates Android button/axis states against the
  game's default trigger table.
- `mvUiManager$$IsJoystickSymbolImageEnabled`: returns `true` on Android so
  prompt icons use the vector/raster symbol wrapper instead of depending on iOS
  OS-version parsing.
- `outMenuGameSettingControlJoyStickInputCheck$$Update`: detects rising edges on
  the mapped inputs during button remapping and invokes the UI callback when not
  in cooldown (`m_inIntervalInput`).

On the native wrapper side, `libSymbolImageBundleWrapper.so` renders 4x
supersampled button outlines, stick-press indicators, and a built-in vector
stroke font (`A`-`Z`, `0`-`9`, `+`, `-`) so button labels render visibly rather
than blank outlines, while `libGCControllerBundleWrapper.so` tracks the active
controller family (`_setControllerFamily`).

The generated controller C++ stays outside Git with the donor-derived runtime;
only the validator, build glue, and Android event contract are public.

Run the standalone validator or build with controller hooks enabled:

```powershell
python tools/local_checkpoint/ios142_controller.py C:\path\to\script.json --emit C:\private\controller_hooks_android_ios142.cpp
```

### Verification status

Controller support is **officially tested and working** on physical Android ARM64 hardware (`1.4.2-recompv13`) with a **Nintendo Switch Pro Controller**:

- Physical Android hardware verification (`1.4.2-recompv13`, Nintendo Switch Pro Controller): crisp button glyph labels in **Gamepad Info**, responsive live gameplay inputs, and functional button remapping. *(Broader testing across Xbox, DualSense, 8BitDo, and other third-party controllers has not yet been performed.)*
- Standalone Android native plugin probe (BlueStacks Pie64 `x86_64` probe): distinct non-blank glyph hashes (`A`, `B`, `X`, `Y`, `LB`, `LT`, `L` stick, `L3`) and Xbox / PlayStation / Nintendo family switching in `libSymbolImageBundleWrapper.so` / `libGCControllerBundleWrapper.so`.
- ARM64 `libil2cpp.so` relink (16 KiB ELF segment alignment, zero undefined symbols) and BlueStacks Pie64 boot/Home/Menu verification with preserved saves and zero crashes.
- Automated unit tests (`tests/test_ios142_controller.py`, `tests/test_builder_pipeline.py`, `installer/tests`).
