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

### Known iOS 1.4.2 limitation

The current runtime still shows blank button labels in the game's **Gamepad
Info** screen. That is not caused by missing Java event dispatch. The native
`gsJoystick` layer must populate the game's action table and remap state before
the labels can be rendered. The next fix therefore belongs in the private
iOS 1.4.2 native translation/provider and must be generated from the owner's
authorized donor inputs; no generated game C++ or donor offsets are published
here. Until a physical pad shows labels and remapping survives restart, this
project does not claim controller compatibility.
