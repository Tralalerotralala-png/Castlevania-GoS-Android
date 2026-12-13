package org.gosrecomp.bootstrap;

import android.view.InputDevice;
import android.view.KeyEvent;
import android.view.MotionEvent;

/**
 * Small, optional bridge used by the generated iOS 1.4.2 runtime activity.
 *
 * The public bootstrap does not contain the game runtime.  The methods fail
 * closed when the private native provider has not linked the matching native
 * exports, while a provider-built runtime can use the same class to forward
 * Android's standard gamepad events into its native gsJoystick hook.
 */
public final class AndroidControllerBridge {
    private static volatile boolean nativeChecked;
    private static volatile boolean nativeAvailable;

    private AndroidControllerBridge() {}

    private static native boolean nativeKey(int keyCode, boolean down);
    private static native boolean nativeAxis(float lx, float ly, float rx, float ry,
            float lt, float rt, int dpadMask);

    private static boolean available() {
        if (!nativeChecked) {
            synchronized (AndroidControllerBridge.class) {
                if (!nativeChecked) {
                    try {
                        // libil2cpp is loaded by Unity before the game activity
                        // receives input. Do not load any game library here.
                        nativeAvailable = true;
                        nativeKey(-1, false); // harmless capability probe
                    } catch (UnsatisfiedLinkError | SecurityException ignored) {
                        nativeAvailable = false;
                    }
                    nativeChecked = true;
                }
            }
        }
        return nativeAvailable;
    }

    /** Forward one Android key transition; returns true only when consumed. */
    public static boolean dispatchKeyEvent(KeyEvent event) {
        if (event == null || !isController(event.getSource())) return false;
        final int action = event.getAction();
        if (action != KeyEvent.ACTION_DOWN && action != KeyEvent.ACTION_UP) return false;
        if (action == KeyEvent.ACTION_DOWN && event.getRepeatCount() != 0) return false;
        int key = GamepadKeys.translate(event.getKeyCode(), event.isFromSource(InputDevice.SOURCE_GAMEPAD));
        return available() && nativeKey(key, action == KeyEvent.ACTION_DOWN);
    }

    /** Forward current standard axes and d-pad state; returns true when consumed. */
    public static boolean dispatchMotionEvent(MotionEvent event) {
        if (event == null || !isController(event.getSource())) return false;
        final int action = event.getActionMasked();
        if (action != MotionEvent.ACTION_MOVE && action != MotionEvent.ACTION_DOWN) return false;
        InputDevice device = event.getDevice();
        if (device == null) return false;
        float lx = axis(event, device, MotionEvent.AXIS_X);
        float ly = axis(event, device, MotionEvent.AXIS_Y);
        float rx = axis(event, device, MotionEvent.AXIS_Z);
        float ry = axis(event, device, MotionEvent.AXIS_RZ);
        float lt = Math.max(axis(event, device, MotionEvent.AXIS_LTRIGGER),
                axis(event, device, MotionEvent.AXIS_BRAKE));
        float rt = Math.max(axis(event, device, MotionEvent.AXIS_RTRIGGER),
                axis(event, device, MotionEvent.AXIS_GAS));
        int dpad = 0;
        if (axis(event, device, MotionEvent.AXIS_HAT_Y) < -0.5f) dpad |= 1;
        if (axis(event, device, MotionEvent.AXIS_HAT_X) > 0.5f) dpad |= 2;
        if (axis(event, device, MotionEvent.AXIS_HAT_Y) > 0.5f) dpad |= 4;
        if (axis(event, device, MotionEvent.AXIS_HAT_X) < -0.5f) dpad |= 8;
        return available() && nativeAxis(lx, ly, rx, ry, lt, rt, dpad);
    }

    private static float axis(MotionEvent event, InputDevice device, int axis) {
        InputDevice.MotionRange range = device.getMotionRange(axis, event.getSource());
        if (range == null) return 0f;
        return event.getAxisValue(axis);
    }

    private static boolean isController(int source) {
        return (source & InputDevice.SOURCE_GAMEPAD) == InputDevice.SOURCE_GAMEPAD
                || (source & InputDevice.SOURCE_JOYSTICK) == InputDevice.SOURCE_JOYSTICK;
    }
}
