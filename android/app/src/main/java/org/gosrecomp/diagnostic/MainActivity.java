package org.gosrecomp.diagnostic;

import android.app.Activity;
import android.os.Bundle;
import android.view.MotionEvent;
import android.widget.TextView;
import org.gosrecomp.unitybridge.NativeBridge;

/** Interactive Android -> JNI -> native ARM64 touch diagnostic. NOT a Unity player/game. */
public final class MainActivity extends Activity {
    static { System.loadLibrary("gos_preflight"); }
    private static native String nativeStatus();
    private TextView status;

    private void redraw() {
        long[] s = NativeBridge.nativeTouchSnapshot();
        String message = "Diagnostic only — no game code or assets.\n" + nativeStatus()
            + "\nUnity bridge ABI: " + NativeBridge.nativeAbiVersion()
            + "; gameReady=" + NativeBridge.nativeGameReady()
            + "\nTouch contract: " + NativeBridge.nativeTouchContractVersion()
            + "\n\nTap or drag here to test Android → ARM64 JNI input."
            + "\nDOWN=" + s[0] + "  UP=" + s[1] + "  MOVE=" + s[2]
            + "  CANCEL=" + s[3] + "  rejected=" + s[4]
            + "\nactivePointer=" + s[5] + "  lastX=" + s[6] + "milli  lastY=" + s[7] + "milli"
            + "\n\nNo Unity player or gameplay.";
        status.setText(message);
    }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        status = new TextView(this);
        status.setPadding(32, 48, 32, 32);
        status.setTextSize(16);
        status.setClickable(true);
        status.setOnTouchListener((view, event) -> {
            int phase = event.getActionMasked();
            // A deliberately single-touch probe. Ignore extra fingers without resetting primary.
            if (phase == MotionEvent.ACTION_POINTER_DOWN || phase == MotionEvent.ACTION_POINTER_UP) return true;
            if (phase == MotionEvent.ACTION_DOWN || phase == MotionEvent.ACTION_MOVE
                    || phase == MotionEvent.ACTION_UP || phase == MotionEvent.ACTION_CANCEL) {
                int index = 0;
                int pointer = event.getPointerCount() > 0 ? event.getPointerId(index) : -1;
                float x = event.getPointerCount() > 0 ? event.getX(index) : 0;
                float y = event.getPointerCount() > 0 ? event.getY(index) : 0;
                NativeBridge.nativeRecordTouch(phase, pointer, x, y);
                redraw();
            }
            return true;
        });
        setContentView(status);
        redraw();
    }
}
