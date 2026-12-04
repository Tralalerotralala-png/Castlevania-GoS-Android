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
profiles. The in-game **Gamepad Info** screen remains the authoritative check
for a particular vendor's layout, and remapping still needs physical-device
coverage.
