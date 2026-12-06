package org.gosrecomp.bootstrap;

import android.media.AudioDeviceCallback;
import android.media.AudioDeviceInfo;
import android.media.AudioManager;
import android.os.Handler;
import android.os.Looper;

/**
 * Clean-room route-change helper. The provider supplies a control-thread reset
 * callback; no game or engine symbols are embedded in this class.
 */
public final class BluetoothAudioWatchdog {
    private static final long DEBOUNCE_MS = 350L;
    private final Handler handler;
    private final Runnable reset;
    private final AudioDeviceCallback callback = new AudioDeviceCallback() {
        @Override public void onAudioDevicesAdded(AudioDeviceInfo[] devices) { schedule(); }
        @Override public void onAudioDevicesRemoved(AudioDeviceInfo[] devices) { schedule(); }
    };

    public BluetoothAudioWatchdog(Runnable reset) {
        if (reset == null) throw new IllegalArgumentException("reset callback required");
        this.handler = new Handler(Looper.getMainLooper());
        this.reset = reset;
    }

    private void schedule() {
        handler.removeCallbacks(reset);
        handler.postDelayed(reset, DEBOUNCE_MS);
    }

    public void start(AudioManager audioManager) {
        if (audioManager == null) throw new IllegalArgumentException("audio manager required");
        audioManager.registerAudioDeviceCallback(callback, handler);
    }

    public void stop(AudioManager audioManager) {
        if (audioManager != null) audioManager.unregisterAudioDeviceCallback(callback);
        handler.removeCallbacks(reset);
    }
}
