# Android controller input bridge

The iOS 1.4.2 runtime uses Unity's Android activity as its input boundary. The
release runtime forwards controller events before the normal activity dispatch:

```java
int source = event.getSource();
if ((source & InputDevice.SOURCE_GAMEPAD) != 0
        || (source & InputDevice.SOURCE_JOYSTICK) != 0
        || event.getAction() == KeyEvent.ACTION_MULTIPLE) {
    return mUnityPlayer.injectEvent(event);
}
return super.dispatchKeyEvent(event);
```

It also forwards `dispatchGenericMotionEvent` to `mUnityPlayer.injectEvent`
for gamepad/joystick sources. This preserves ordinary Android navigation while
making standard buttons (`BUTTON_A`, `BUTTON_B`, shoulders, D-pad) and axes
visible to Unity's legacy input layer. The bridge is included in the refreshed
`v1.1.1` runtime; it does not include copyrighted game data or controller
profiles.

### Native mapping fix

The clean-room provider now has an iOS 1.4.2-only validator at
`tools/local_checkpoint/ios142_controller.py`. It checks the six current
`gsJoystick`/remap symbols from the owner-supplied iOS 1.4.2 `script.json` and
emits a private native hook that reads Unity Input System `Gamepad` controls
(`buttonSouth`/`buttonEast`, shoulders, triggers, sticks and d-pad) and maps
them back to the game's default trigger table. The generated C++ stays outside
Git with the donor-derived runtime; only the validator and Android event
contract are public. This prevents accidentally applying old donor addresses.

Run the provider-side preparation with:

```powershell
python tools/local_checkpoint/ios142_controller.py C:\path\to\script.json --emit C:\private\controller_hooks_android_ios142.cpp
```

### Remaining verification

The current public runtime still shows blank button labels in the game's
**Gamepad Info** screen. That is not caused by missing Java event dispatch. The
native `gsJoystick` layer must be rebuilt with the generated hook and tested
with a physical pad before the Android build can claim controller support. No
generated game C++ or donor offsets are published here. Until a physical pad
shows labels and remapping survives restart, this project does not claim
controller compatibility.
