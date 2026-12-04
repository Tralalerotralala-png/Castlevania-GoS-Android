# Android touch and named-button contract

This document describes the source-only diagnostic bridge shipped with the
Android iOS 1.4.2 project. It is deliberately independent of managed game
objects and does not claim to implement the game's controller or touch stack.

## Scope

The native bridge exposes a bounded, thread-safe model for tests and optional
Unity probes:

- up to 32 printable ASCII button names, each 1–64 bytes;
- one Unity-main-thread owner established by the first valid registration or
  frame-clock call;
- monotonic finite `Time.frameCount`/`Time.time` samples supplied by the caller;
- deterministic DOWN, UP, EXIT, cancellation and reset transitions;
- an 11-value diagnostic snapshot that never returns game-owned state.

Invalid names, duplicate transitions, backwards clocks, wrong-thread calls and
capacity exhaustion fail closed. Pause/focus loss cancels active diagnostic
buttons without synthesizing a game input event.

## Java/JNI surface

`g3_button_jni.cpp` is compiled into the source-only bridge AAR and its symbols
are checked by the release verifier:

| Method | Meaning |
| --- | --- |
| `nativeG3InputVersion()` | Diagnostic contract version (`1`) |
| `nativeG3RegisterButton(String)` | Stable bounded name-to-ID registration |
| `nativeG3BeginFrame(int,float)` | Main-thread frame/time sample |
| `nativeG3ButtonDown(int)` / `nativeG3ButtonUp(int)` | Numeric transitions |
| `nativeG3CancelButtons()` | Clear active diagnostic buttons |
| `nativeG3ResetButtons()` | Clear and rebind the diagnostic model |
| `nativeG3ButtonSnapshot(int)` | 11-value diagnostic snapshot |
| `nativeG3NamedLifecycleVersion()` | Named lifecycle extension version (`1`) |
| `nativeG3NamedButtonDown/Up/Exit(String)` | Name-based diagnostic transitions |

The optional `GoSG3InputProbe.cs` is not attached to the default scene. It is a
test harness only and must not be described as proof of game input or managed
IL2CPP execution.

## Controller boundary

Android key and generic-motion forwarding is implemented in the Unity activity
bridge. The blank labels in the game's Gamepad Info screen are a separate
iOS 1.4.2 runtime issue: the native `gsJoystick` input/remap layer that fills
the game's action table is not part of this diagnostic JNI contract. A physical
controller pass is required before claiming mapping or remapping support.

## Verification

Host tests cover invalid input, duplicate registration, simultaneous buttons,
clock preconditions, pause cancellation, capacity and wrong-thread rejection.
The JNI host test uses a synthetic `JNIEnv`; it does not load a Unity player or
an owner game image. Android acceptance additionally requires a clean AAR build,
an authorized ARM64 device, real two-finger gestures, non-empty controller
labels and save-safe restart behavior.

Do not commit original archives, UnityFramework, global metadata, translated
game code, engine binaries, credentials, save data, screenshots or videos.
