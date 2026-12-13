package org.gosrecomp.bootstrap;

import android.view.InputDevice;
import android.view.KeyEvent;
import com.unity3d.player.UnityPlayerActivity;

/** The packaged player injects keys directly, bypassing the optional native bridge. */
public final class GamePlayerActivity extends UnityPlayerActivity {
    @Override public boolean dispatchKeyEvent(KeyEvent event) {
        int key = GamepadKeys.translate(event.getKeyCode(), event.isFromSource(InputDevice.SOURCE_GAMEPAD));
        if (key == event.getKeyCode()) return super.dispatchKeyEvent(event);
        KeyEvent mapped = new KeyEvent(event.getDownTime(), event.getEventTime(),
                event.getAction(), key, event.getRepeatCount(), event.getMetaState(),
                event.getDeviceId(), event.getScanCode(), event.getFlags(), event.getSource());
        return super.dispatchKeyEvent(mapped);
    }
}
