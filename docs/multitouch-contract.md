# Android input bridge contracts and diagnostics

The [iOS 1.4.2 parity plan](../BUILDING.md#active-work-restore-141-behavior-in-142) preserves this input behavior. Build-93 ABI evidence is historical; independently verify iOS 1.4.2 bindings and input in game.

## Multi-touch bridge contract (multitouch contract v1)

**Scope:** native input plumbing only. This does not make the game playable; it removes one known blocker for
it (a joystick finger plus attack/jump fingers at the same time). `gameReady` is still `false`.

The single-pointer contract (**touch contract v1**: `nativeRecordTouch` / `nativeTouchSnapshot`, `touchContract=1`)
is unchanged and is still what `GoSBridgeProbe.cs` uses and what ARM64 Android device verification confirmed.
The multi-touch contract is a separate, additive API with its own state. It is not wired into any Unity scene yet.

### API (`org.gosrecomp.unitybridge.NativeBridge`)

| Method | Meaning |
|---|---|
| `int nativeMultiTouchContractVersion()` | Returns `1`. |
| `boolean nativeRecordMultiTouch(int phase, int pointerId, float x, float y)` | `phase`: DOWN=0, UP=1, MOVE=2, CANCEL=3 (Android MotionEvent codes). Returns `true` if accepted. |
| `int nativeCancelAllTouches()` | Releases every down pointer as a CANCEL (app pause / focus loss). Returns how many were released. |
| `long[] nativeMultiTouchSnapshot()` | 72 values, see below. |

C-level export for tooling: `gos_unity_bridge_multitouch_contract_version()`.

### Rules (all fail closed: the call returns `false`, `rejected` is incremented, nothing else changes)

- `pointerId` in 0..31, `x`/`y` finite and within 0..100000 (same limits as v1).
- At most **10** pointers down at once; an 11th DOWN is rejected.
- DOWN for a pointer that is already down is rejected.
- MOVE / UP / CANCEL for a pointer that is not down is rejected.
- UP and CANCEL release the pointer; its stored position goes back to 0.
- Thread-safe (one mutex).

### Snapshot layout (`long[72]`)

| Index | Value |
|---|---|
| 0..4 | downs, ups, moves, cancels, rejected |
| 5 | active pointer count |
| 6 | active pointer bitmask (bit N = pointer id N is down) |
| 7 | max simultaneous pointers (10) |
| 8..39 | last accepted x of pointer 0..31, in 1/1000 px (0 while up) |
| 40..71 | last accepted y of pointer 0..31, in 1/1000 px (0 while up) |

Invariant: `downs == ups + cancels + activeCount`.

### What was verified, and where

| Check | Where it ran |
|---|---|
| Contract logic (`tests/multitouch_contract_test.cpp`), incl. ASan/UBSan and TSan runs | Linux host, g++ |
| JNI entry points through a fake `JNIEnv`, incl. the 72-value layout and v1 independence (`tests/jni_bridge_host_test.cpp`, stand-in `tests/host_jni/jni.h`) | Linux host, g++ (also registered with CTest for CI) |
| Exported symbols of a `-fvisibility=hidden` shared build match `tools/verify_release.py` | Linux host, `nm -D` |
| Java natives <-> C++ exports <-> verifier list (`tests/test_jni_surface.py`) | Linux host, Python |
| **Not run:** NDK/clang build, Gradle AAR, Unity compile, any device | needs your CI / Unity / phone |

### Wiring it into Unity (sample, NOT compiled or run)

Intended per-frame behaviour: forward every Unity finger it saw `Began` for, release fingers that vanish without
`Ended`/`Canceled`, and cancel everything when the app pauses. Treat this as a starting point; compile it in your
Unity 2020.3.30f1 Editor before relying on it. Keep it in its own file so it cannot break the existing probe.

```csharp
using UnityEngine;

public sealed class GoSMultiTouchForwarder : MonoBehaviour
{
#if UNITY_ANDROID && !UNITY_EDITOR
    private AndroidJavaClass bridge;
    private bool valid;
    private readonly bool[] down = new bool[32];
    private readonly bool[] seen = new bool[32];

    private void Start()
    {
        try
        {
            bridge = new AndroidJavaClass("org.gosrecomp.unitybridge.NativeBridge");
            valid = bridge.CallStatic<int>("nativeMultiTouchContractVersion") == 1;
            Debug.Log("GoS multitouch contract valid=" + valid);
        }
        catch (System.Exception ex)
        {
            valid = false;
            Debug.LogError("GoS multitouch init failed: " + ex);
        }
    }

    private void Update()
    {
        if (!valid) return;
        System.Array.Clear(seen, 0, seen.Length);
        for (int i = 0; i < Input.touchCount; ++i)
        {
            Touch t = Input.GetTouch(i);
            int id = t.fingerId;
            if (id < 0 || id > 31) continue;
            seen[id] = true;
            if (t.phase == TouchPhase.Began)
            {
                if (down[id]) Send(3, id, t.position);              // stale pointer: release before re-down
                down[id] = Send(0, id, t.position);
            }
            else if (!down[id])
            {
                continue;                                            // never forward orphaned Move/End
            }
            else if (t.phase == TouchPhase.Moved)
            {
                Send(2, id, t.position);
            }
            else if (t.phase == TouchPhase.Ended)
            {
                Send(1, id, t.position);
                down[id] = false;
            }
            else if (t.phase == TouchPhase.Canceled)
            {
                Send(3, id, t.position);
                down[id] = false;
            }
        }
        for (int id = 0; id < down.Length; ++id)
        {
            if (down[id] && !seen[id])                               // finger vanished without Ended/Canceled
            {
                Send(3, id, Vector2.zero);
                down[id] = false;
            }
        }
    }

    private void OnApplicationPause(bool paused)
    {
        if (!valid || !paused) return;
        try { bridge.CallStatic<int>("nativeCancelAllTouches"); }
        catch (System.Exception ex) { Debug.LogError("GoS cancel-all failed: " + ex); }
        System.Array.Clear(down, 0, down.Length);
    }

    private bool Send(int phase, int id, Vector2 p)
    {
        try { return bridge.CallStatic<bool>("nativeRecordMultiTouch", phase, id, p.x, p.y); }
        catch (System.Exception ex)
        {
            valid = false;
            Debug.LogError("GoS multitouch JNI failed: " + ex);
            return false;
        }
    }
#endif
}
```

If you add it to a scene, keep `GoSBridgeProbe` out of that scene or ignore its single-pointer counters: both
contracts count independently, so using them together will show different numbers by design.

---

## G3 named-button registry and Unity clock/JNI diagnostic (model, NOT gameplay)

### Scope / evidence classification

The Android bridge now includes a **separate opt-in, source-informed state model** for the original VirtualButton idea. It does **not** construct a managed IL2CPP object, execute the original iOS game methods, integrate the original input dictionary, or set `nativeGameReady` to true. The existing single-touch (ARM64 device-proven) and multitouch APIs remain unchanged.

Original private iOS 1.4.1 build93 source evidence (see `docs/g3-ios141-input-abi-handoff.md`) identified `MobileInput.SetButtonDown`, the `VirtualButton.Pressed` model, Unity's `Time.get_frameCount` and `Time.get_time` sources, and a possible name-to-button registry path. **The C++ model is our own source-informed implementation** and is not proof of native IL2CPP ABI closure.

### Native source-independent model

- Up to **32** named button IDs, stable and idempotent per exact printable ASCII label of **1–64 bytes**; invalid names and exhaustion fail closed.
- A single native owner thread is bound on first valid registration or clock call. Calls from any other thread are rejected. Snapshot, cancel, invalid event and unowned reset calls **must not claim ownership**; this prevents an early off-thread diagnostic query from blocking Unity's main thread.
- The caller must explicitly supply `begin_frame(Time.frameCount, Time.time)` **once per Unity Update** before any events; frame and time must be finite/nonnegative and advance monotonically (duplicates/backwards rejected). This avoids guessing a native Unity engine function address.
- `set_button_down(id)`, `set_button_up(id)`, and `cancel_all()` reuse the isolated `g3_virtual_button.cpp` state model. Duplicate/invalid transitions fail closed, active buttons can be canceled on pause.
- `reset()` destroys the probe's labels and state. There is **no game-owned object pointer**, managed callback, arbitrary address, or MethodInfo anywhere in this API.
- Snapshot is **11 longs**, in this exact order: `exists, pressed, buttonDown, buttonUp, lastPressedFrame, releasedFrame, clockFrame, clockReady, rejectedCalls, registeredCount, lastPressTimeMillis`. Snapshot reads are restricted to the bound thread.

### Java/JNI surface (additive to NativeBridge)

| Method | Contract |
| --- | --- |
| `nativeG3InputVersion()` | Returns `1`; independent of the legacy bridge ABI and gameReady |
| `nativeG3RegisterButton(String)` | Returns stable 0..31 id or -1; validates UTF-8 as printable ASCII and length |
| `nativeG3BeginFrame(int,float)` | Supplies frame/time from Unity main thread; strict monotonic |
| `nativeG3ButtonDown(int)` / `nativeG3ButtonUp(int)` | Source-informed press/release transitions by numeric id |
| `nativeG3CancelButtons()` | Clears pressed buttons without synthetic UP |
| `nativeG3ResetButtons()` | Clears diagnostic state; rebinding only via same-thread reset |
| `nativeG3ButtonSnapshot(int)` | 11-long diagnostic evidence snapshot; never returns game state |

The separate source file `g3_button_jni.cpp` is compiled into `libgos_unity_bridge.so`; every exported function is explicitly checked by the release verifier and matched against Java declarations. Legacy `nativeAbiVersion=1`, `nativeTouchContractVersion=1`, `nativeMultiTouchContractVersion=1` and `nativeGameReady=false` are not changed.

### Unity sample and deployment gate

`android/sample/Assets/GoSAndroid/GoSG3InputProbe.cs` is a **standalone optional MonoBehaviour**, **NOT attached to the existing scene**. Its `Update` method takes `Time.frameCount` and `Time.time` from the Unity main thread and forwards at most two simultaneous touches to registered `probe:left` and `probe:right` modeled buttons. It cancels them on pause/focus loss and shows model-only counters in a separate overlay.

**Evidence still required:** actual Unity Editor compilation, JNI initialization in the rebuilt ARM64 Unity APK, physical ARM64 Android two-finger gestures and frame-accurate counters, device page-size/install identity, and authentic G3 managed object/MethodInfo/implementation execution. Source/host/CI tests alone do not meet those gates. Keep the working existing Unity probe unmodified until an explicitly tested local opt-in build.

### Tests and source safety

- CTest `g3_button_registry_test`: invalid name/ID/clock, duplicate registration, two simultaneous buttons, press/release semantics, pause cancellation, capacity, wrong-thread rejection, reset.
- CTest `g3_button_jni_test`: actual eight new JNI entrypoints through a synthetic host JNIEnv and 11-long ABI snapshot; no Android emulator or real game loaded.
- Host Release and AddressSanitizer/UndefinedBehaviorSanitizer builds were exercised locally.
- Free GitHub Android NDK/Gradle CI compiles the real AAR and verifies ELF exports. Unity Editor/physical device are **not** run in GitHub CI.

Do not upload the private original IPA, UnityFramework, global-metadata.dat, engine binaries, licenses, credentials or original game content. The native prototype is safe to commit only because its labels/logic are source-independent. No cost beyond existing free CI. **G3 original game-method execution BLOCKED; G4 gameplay NOT IMPLEMENTED; engineering readiness estimate remains ~52%, not a playable-game percentage.**

### Extension: source-informed MobileInput named lifecycle JNI v1 (2026-11-22)

Private exact-source verification of iOS 1.4.1 build93 (see
`docs/g3-ios141-input-abi-handoff.md` and
`tools/verify_ios141_mobile_button_lifecycle.py`) authenticates three
methods and 12 direct edges for MobileInput.SetButtonDown / SetButtonUp /
SetButtonExit. Each original method checks a named dictionary key, calls
MobileInput.AddButton to create a missing VirtualButton, looks up the
instance, then calls VirtualButton.Pressed / Released / Exit.

The bridge now provides an **independent, source-informed native model** of
that flow, not the original managed dictionary or IL2CPP method execution:

| Additive Java native method | Native diagnostic behavior |
| --- | --- |
| `int nativeG3NamedLifecycleVersion()` | Returns **1**, separate from unchanged `nativeG3InputVersion=1` |
| `boolean nativeG3NamedButtonDown(String name)` | Valid name gets/reuses button ID automatically, then presses; duplicate DOWN is accepted idempotently |
| `boolean nativeG3NamedButtonUp(String name)` | Gets/creates name, applies release; UP of an unpressed button is a successful no-op |
| `boolean nativeG3NamedButtonExit(String name)` | Gets/creates name, clears active state without a synthetic UP frame |

All operations are **atomic under one native registry mutex**, use the
existing exact printable ASCII name restriction (1–64 bytes), have a hard
32-label limit, require a valid Unity `begin_frame` clock on the bound owner
thread, and reject invalid input without creating a name. The existing
numeric-ID `nativeG3ButtonDown/Up` strict transitions are **unchanged**.
A new standalone version function and all four JNI symbols are in the
release ELF verifier; real AAR JNI exports and Java types are checked by CI.

The optional `GoSG3InputProbe.cs` uses the extension for press and
release, and treats canceled or vanished touches as **EXIT** rather than UP;
it still only models two independent `probe:left` / `probe:right` names
and is **not attached to the default scene**. The old, verified single-touch
device probe and multi-touch source contract are unchanged.

Tests explicitly check name auto-registration, duplicate DOWN and UP,
EXIT on pressed/missing names, wrong thread, clock preconditions,
invalid names, Java/JNI signature consistency, and real ARM64 library
exports. This path is **not** a faithful emulation of all Unity/IL2CPP
exceptions, GC, MethodInfo or the original managed dictionary, and it has
not yet been compiled by a licensed Unity Editor or run on a physical ARM64 Android device.

**Still G3 BLOCKED:** actual original managed receiver/dictionary ownership,
runtime MethodInfo, exact instantiated generic helper ABI, and real game-owned
state transitions under the Android Unity player remain unverified. G4
gameplay remains unimplemented; subjective engineering readiness ~52%.

---

## G3 original VirtualButton — first isolated Android-native behavior model

**Gate:** partial source-informed state behavior. **NOT a runnable original iOS/IL2CPP method; not gameplay.**
The binary and metadata are from the user's original privately authenticated iOS
1.4.1 build 93 only. Expected UnityFramework SHA-256:
`8bf42e69297c290bc84426228f63e50630a4d9fea387b6bd50ed22679fa49a15`;
metadata SHA-256:
`3a29db46bffaef7b897c6d564a2b11e43a42510ba5b48d4910cb4353fae1cb02`.
Neither file is placed in GitHub. All VAs below are **unslid original iOS addresses**, not Android pointers.

### Source evidence rechecked privately

Original IL2CPP metadata v27 defines `VirtualButton` with fields
`m_LastPressedFrame`, `m_ReleasedFrame`, `m_Pressed`,
`m_LastPressedTimeSec`, `m_longdown`, `m_LongdownFrame`.
These fields correspond in that original binary to offsets `+0x1c`,
`+0x20`, `+0x24`, `+0x28`, `+0x2c`, `+0x30` from the object.
Original source-locked method-body SHA-256 witnesses:

| Original method / metadata token | iOS span [start,end) | Body SHA-256 |
|---|---|---|
| `.ctor` / 0x06000a87 | 0x1213f64–0x1213fbc | `4b5ed372fad8ebd4a4e0654989c7ac93bec9aa14b7f80f861a2ebfef83e2295b` |
| `Pressed` / 0x06000a89 | 0x121401c–0x1214064 | `13189f51d2071d567b977d8d451371d880131497dbd2948be96025ffb54e68ec` |
| `Released` / 0x06000a8a | 0x1214064–0x121409c | `24e09eb93ee9336cad86841ef2eae925220c088cb56fac5162b68cd796312cc2` |
| `Exit` / 0x06000a8b | 0x121409c–0x12140b8 | `753cfb49c6b7dce8c105b8070531afd1d796ff26bc33d28e5ae3d5930c4089a6` |
| `Clear` / 0x06000a8c | 0x12140b8–0x12140d4 | `753cfb49c6b7dce8c105b8070531afd1d796ff26bc33d28e5ae3d5930c4089a6` |
| `get_GetButton` / 0x06000a8e | 0x1214144–0x121414c | `4c7311b6cf7dbdf318175e52c58b89eb6112ca243c7cf54056f63fdf042c418d` |
| `get_GetButtonDown` / 0x06000a8f | 0x121414c–0x121417c | `8a0d48d703112681ee57f9b3bff1ebf07c5c2b4a508342bea67c824ee5705b3c` |
| `get_GetButtonLongDown` / 0x06000a90 | 0x121417c–0x1214250 | `d34c657aafe349959b128fc39e1e535d68e32da335517b038fc81ea1aee101d7` |
| `get_GetButtonUp` / 0x06000a91 | 0x1214250–0x1214280 | `9c4a3133834d738941ac69da137bcea798303b9980f2157a3041bc80b69c57b5` |

The source-informed state contract, not disassembly, is:
- Constructor initializes both press/release frames to **-5**, last-press time to
  **-5.0**, and long-down frame to **-5**.
- `Pressed` is idempotent while held; on first press, marks pressed, records
  the current frame/time, and resets the long-down flag.
- `Released` only stores the release frame when previously pressed, then
  clears the long-down flag even for a redundant release.
- `Exit` and `Clear` share the same body: if pressed, clear it and store
  release sentinel **-5**; long-down flag always clears.
- The two frame-edge getters compare stored press/release frame to the
  **previous** Unity frame (`currentFrame - 1`, 32-bit wraparound).
- **New private source check (2026-11-22):** `VirtualButton.get_GetButtonLongDown`
  (method token `0x06000a90`) has the SHA-locked body above. With its
  `m_longdown` flag already set, it returns true only when
  `m_LongdownFrame == Unity.Time.frameCount`. Otherwise, if held, it tests
  `Unity.Time.time - m_LastPressedTimeSec >= CrossPlatformInputManager.longPressInterval`.
  The first passing call latches the flag and stores the current frame; further
  frames return false until release/clear and a fresh press. Original initializer
  (0x11e50cc–0x11e51b0, body SHA
  `1a1cbf86e5e49624979ecc08b14fb6af9bbb7918ea965a7ce46ba57e21ec7a1a`)
  writes 32-bit float **0.32 seconds** to the static `longPressInterval` field.
  The original interval can be mutable; the model takes it explicitly per call.
  Unity engine helper addresses, dynamic field mutations and exceptions remain
  unported and do not establish original method execution.

### What the new code actually does

`android/bridge/src/main/cpp/g3_virtual_button.h/.cpp` is an **independent
C++ state model**, written from the above high-level behavior. It has no IL2CPP
managed object pointers, strings, GC roots, MethodInfo, Java/JNI entry points,
scene objects or callback dispatch. Invalid non-finite time is rejected as an
additional safety guard (the original native code did not enforce this).
`gameReady` remains false. Neither the original iOS code nor its encrypted
assets run on Android as a result of compiling this model.

`tests/g3_virtual_button_test.cpp` checks constructor sentinels, first and
repeated press, normal and redundant release, clear/exit, previous-frame
getters, invalid clocks and 32-bit rollover. Checks are active even in
CMake Release (`NDEBUG`). The model is compiled in free Android NDK/Gradle
CI along with the existing diagnostic bridge. No original game bytes are
included in the tests or APK.

**G3 next block:** implement and evidence a managed-name registry and
verified `MobileInput.AddButton` / `RegisterVirtualButton` paths, resolve
runtime dictionary imports and frame/time JNI boundary, and establish real
runtime object ownership plus actual Unity 2020.3.30f1 Android execution.
The source-informed `VirtualButtonState::button_long_down(frame,time,interval)`
now implements the original one-frame long-press state transition without using
an IL2CPP managed object or accessing the original Unity class. It rejects
NaN/infinite clocks and negative/invalid intervals as extra safety checks; those
are **not asserted as original binary semantics**. CTest checks threshold
crossing, one-frame latch, repeat query, release/reset/repress, invalid input,
and zero-threshold behavior. JNI and Unity sample APIs remain unchanged.
This PR only supplies a well-bounded first piece; it does not clear G3 or G4.
