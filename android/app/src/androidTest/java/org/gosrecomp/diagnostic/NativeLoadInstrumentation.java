package org.gosrecomp.diagnostic;

import android.app.Activity;
import android.app.Instrumentation;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.widget.TextView;
import org.gosrecomp.unitybridge.NativeBridge;

/** Real Android JNI test; verifies touch state, including rejected events. No Unity engine. */
public final class NativeLoadInstrumentation extends Instrumentation {
    @Override public void onCreate(Bundle arguments) {
        super.onCreate(arguments);
        start();
    }
    @Override public void onStart() {
        super.onStart();
        Bundle result = new Bundle();
        Activity activity = null;
        int resultCode = Activity.RESULT_CANCELED;
        try {
            if (!java.util.Arrays.asList(Build.SUPPORTED_ABIS).contains("arm64-v8a"))
                throw new AssertionError("ARM64 device required");
            Intent intent = getTargetContext().getPackageManager()
                .getLaunchIntentForPackage(getTargetContext().getPackageName());
            if (intent == null) throw new AssertionError("Missing launch activity");
            intent.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK);
            activity = startActivitySync(intent);
            if (!(activity instanceof MainActivity)) throw new AssertionError("Wrong activity");
            TextView status = findText(activity.getWindow().getDecorView());
            if (status == null) throw new AssertionError("Missing status TextView");
            final String[] observed = new String[1];
            runOnMainSync(() -> observed[0] = status.getText().toString());
            if (!observed[0].contains("JNI loaded: ARM64; parser linked"))
                throw new AssertionError("Native preflight missing: " + observed[0]);
            if (NativeBridge.nativeAbiVersion() != 1 || NativeBridge.nativeGameReady()
                    || NativeBridge.nativeTouchContractVersion() != 1)
                throw new AssertionError("Bridge ABI or touch contract version mismatch");
            if (!observed[0].contains("Touch contract: 1")
                    || !observed[0].contains("gameReady=false"))
                throw new AssertionError("Native touch UI not initialized");
            long[] before = NativeBridge.nativeTouchSnapshot();
            if (before.length != 8 || before[5] != -1)
                throw new AssertionError("Native touch state not idle");
            if (!NativeBridge.nativeRecordTouch(0, 7, 10.25f, 20.5f))
                throw new AssertionError("Touch DOWN failed");
            if (NativeBridge.nativeRecordTouch(0, 7, 10.25f, 20.5f))
                throw new AssertionError("Duplicate DOWN incorrectly accepted");
            if (NativeBridge.nativeRecordTouch(2, 8, 11f, 22f))
                throw new AssertionError("Wrong-pointer MOVE incorrectly accepted");
            if (!NativeBridge.nativeRecordTouch(2, 7, 11f, 22f))
                throw new AssertionError("Touch MOVE failed");
            if (!NativeBridge.nativeRecordTouch(1, 7, 12f, 23f))
                throw new AssertionError("Touch UP failed");
            if (NativeBridge.nativeRecordTouch(0, 7, Float.NaN, 3f))
                throw new AssertionError("NaN coordinates incorrectly accepted");
            long[] after = NativeBridge.nativeTouchSnapshot();
            if (after[0] != before[0] + 1 || after[1] != before[1] + 1
                    || after[2] != before[2] + 1 || after[3] != before[3]
                    || after[4] != before[4] + 3 || after[5] != -1
                    || after[6] != 12000 || after[7] != 23000)
                throw new AssertionError("Incorrect native touch snapshot");
            result.putString("result", "ARM64 JNI touch: DOWN/MOVE/UP and fail-closed validation passed; gameReady=false");
            resultCode = Activity.RESULT_OK;
        } catch (Throwable failure) {
            result.putString("failure", failure.toString());
            resultCode = Activity.RESULT_CANCELED;
        } finally {
            if (activity != null) {
                final Activity launched = activity;
                try { runOnMainSync(launched::finish); }
                catch (Throwable cleanupFailure) {
                    result.putString("failure", "Activity cleanup: " + cleanupFailure);
                    resultCode = Activity.RESULT_CANCELED;
                }
            }
            finish(resultCode, result);
        }
    }
    private static TextView findText(android.view.View view) {
        if (view instanceof TextView) return (TextView) view;
        if (view instanceof android.view.ViewGroup) {
            android.view.ViewGroup group = (android.view.ViewGroup) view;
            for (int i = 0; i < group.getChildCount(); i++) {
                TextView match = findText(group.getChildAt(i));
                if (match != null) return match;
            }
        }
        return null;
    }
}
