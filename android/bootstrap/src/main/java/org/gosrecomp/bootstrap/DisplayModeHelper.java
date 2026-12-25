package org.gosrecomp.bootstrap;

import android.app.Activity;
import android.os.Build;
import android.view.Display;
import android.view.Window;
import android.view.WindowManager;

/** Requests a 60 Hz-compatible mode without requiring it on older devices. */
public final class DisplayModeHelper {
    private DisplayModeHelper() { }

    public static int preferredDisplayModeId(Activity activity) {
        if (activity == null || Build.VERSION.SDK_INT < 23) return 0;
        Display display = activity.getWindowManager().getDefaultDisplay();
        Display.Mode current = display.getMode();
        Display.Mode selected = null;
        for (Display.Mode mode : display.getSupportedModes()) {
            if (mode.getPhysicalWidth() != current.getPhysicalWidth()
                    || mode.getPhysicalHeight() != current.getPhysicalHeight()) {
                continue;
            }
            if (mode.getRefreshRate() < 59.0f) continue;
            if (selected == null || closerToSixty(mode, selected)) selected = mode;
        }
        return selected != null ? selected.getModeId() : current.getModeId();
    }

    private static boolean closerToSixty(Display.Mode candidate, Display.Mode selected) {
        float candidateDelta = Math.abs(candidate.getRefreshRate() - 60.0f);
        float selectedDelta = Math.abs(selected.getRefreshRate() - 60.0f);
        if (candidateDelta < selectedDelta) return true;
        return candidateDelta == selectedDelta && candidate.getRefreshRate() < selected.getRefreshRate();
    }

    public static void apply(Activity activity) {
        if (activity == null) return;
        Window window = activity.getWindow();
        if (Build.VERSION.SDK_INT >= 23) {
            WindowManager.LayoutParams params = window.getAttributes();
            params.preferredDisplayModeId = preferredDisplayModeId(activity);
            params.preferredRefreshRate = 60.0f;
            window.setAttributes(params);
        }
        // preferredRefreshRate is the portable WindowManager contract. A
        // provider may additionally apply Surface.setFrameRate() when it owns
        // the actual rendering Surface; the bootstrap does not.
    }
}
