package org.gosrecomp.bootstrap;

import android.app.Activity;
import android.app.Application;
import android.os.Build;
import android.os.Bundle;
import android.os.SystemClock;
import android.util.Log;
import android.view.SurfaceView;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewTreeObserver;
import android.view.Window;
import java.lang.ref.WeakReference;
import java.util.Map;
import java.util.WeakHashMap;
import java.util.concurrent.Executors;
import java.util.concurrent.ScheduledExecutorService;
import java.util.concurrent.TimeUnit;

/** Shared foreground-only screen and preparation policy. All entry points use the main thread. */
public final class GameRuntimePolicy implements Application.ActivityLifecycleCallbacks {
    private static final String UNITY_ACTIVITY = "com.unity3d.player.UnityPlayerActivity";
    private static GameRuntimePolicy installed;
    private static final ResumeWatchdog RESUME = new ResumeWatchdog();
    private static final ScheduledExecutorService WATCH = Executors.newSingleThreadScheduledExecutor(r -> {
        Thread t = new Thread(r, "gos-startup-watch");
        t.setDaemon(true);
        return t;
    });
    private final Application app;
    private final Map<Activity, Boolean> preparing = new WeakHashMap<Activity, Boolean>();
    private final Map<Activity, Boolean> resumed = new WeakHashMap<Activity, Boolean>();
    private final Map<Activity, Boolean> originalScreenRequest = new WeakHashMap<Activity, Boolean>();
    private boolean loadingHintKnown;
    private boolean lastLoadingHint;
    private boolean loadingHintsUnavailable;

    private GameRuntimePolicy(Application app) { this.app = app; }

    /** Fixed stage markers only; no private paths or device identifiers. */
    public static void stage(String stage) {
        Log.i("GoSStartup", stage + " elapsedRealtimeMs=" + SystemClock.elapsedRealtime());
    }

    /** A background timer can report missing callbacks even if the main thread is blocked. */
    public static void handoffBegin() {
        stage("unity_handoff_begin");
        long attempt = RESUME.begin();
        WATCH.schedule(() -> {
            ResumeWatchdog.Phase phase = RESUME.timeout(attempt);
            if (phase != null) {
                String marker = phase == ResumeWatchdog.Phase.RESUME_CALLBACK
                        ? "unity_post_resume_not_observed_30s" : "unity_resume_not_observed_30s";
                stage(marker + " lastPhase=" + phase.name());
            }
        }, 30, TimeUnit.SECONDS);
    }

    public static void handoffFailed() {
        RESUME.complete();
        stage("unity_handoff_failed");
    }

    public static void install(Application app) {
        if (installed != null) return;
        installed = new GameRuntimePolicy(app);
        app.registerActivityLifecycleCallbacks(installed);
        stage("lifecycle_observer_installed");
    }

    public static void setPreparing(Activity activity, boolean active) {
        install(activity.getApplication());
        if (active) installed.preparing.put(activity, Boolean.TRUE);
        else installed.preparing.remove(activity);
        installed.updateScreen(activity);
        installed.updateLoadingHint();
    }

    private static boolean isGame(Activity activity) {
        for (Class<?> type = activity.getClass(); type != null; type = type.getSuperclass()) {
            if (UNITY_ACTIVITY.equals(type.getName())) return true;
        }
        return false;
    }

    private void updateScreen(Activity activity) {
        Window window = activity.getWindow();
        if (window != null) {
            boolean awake = resumed.containsKey(activity)
                    && (isGame(activity) || preparing.containsKey(activity));
            if (awake) {
                if (!originalScreenRequest.containsKey(activity)) {
                    originalScreenRequest.put(activity, window.getDecorView().getKeepScreenOn());
                }
                window.getDecorView().setKeepScreenOn(true);
            } else if (originalScreenRequest.containsKey(activity)) {
                window.getDecorView().setKeepScreenOn(originalScreenRequest.remove(activity));
            }
        }
    }

    private void updateLoadingHint() {
        boolean loading = false;
        for (Activity activity : preparing.keySet()) {
            if (resumed.containsKey(activity)) { loading = true; break; }
        }
        if (Build.VERSION.SDK_INT < 33 || loadingHintsUnavailable
                || (loadingHintKnown && lastLoadingHint == loading)
                || (!loadingHintKnown && !loading)) return;
        try {
            Object manager = app.getSystemService("game");
            if (manager == null) return;
            Class<?> stateClass = Class.forName("android.app.GameState");
            Object state = stateClass.getConstructor(boolean.class, int.class)
                    .newInstance(loading, 0);
            Class.forName("android.app.GameManager").getMethod("setGameState", stateClass)
                    .invoke(manager, state);
            loadingHintKnown = true;
            lastLoadingHint = loading;
        } catch (ReflectiveOperationException | RuntimeException | LinkageError unavailable) {
            loadingHintsUnavailable = true;
            Log.i("GoSLifecycle", "Game loading hints are unavailable on this device.");
        }
    }

    @Override public void onActivityResumed(Activity activity) {
        if (isGame(activity)) {
            RESUME.observe(ResumeWatchdog.Phase.RESUME_CALLBACK);
            stage("unity_activity_resumed");
            DisplayModeHelper.apply(activity);
            observeUnityViewLifecycle(activity);
            // Before API 29 there is no post-resume lifecycle callback.
            if (Build.VERSION.SDK_INT < 29) RESUME.complete();
        }
        resumed.put(activity, Boolean.TRUE);
        updateScreen(activity);
        updateLoadingHint();
    }

    private static boolean hasSurfaceView(View root) {
        if (root instanceof SurfaceView) return true;
        if (root instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) root;
            for (int i = 0; i < group.getChildCount(); i++) {
                if (hasSurfaceView(group.getChildAt(i))) return true;
            }
        }
        return false;
    }

    private void observeUnityViewLifecycle(Activity activity) {
        Window window = activity.getWindow();
        if (window == null) return;
        final View decor = window.getDecorView();
        if (decor == null) return;
        if (hasSurfaceView(decor)) {
            stage("unity_surface_attached");
        }
        final WeakReference<Activity> ref = new WeakReference<Activity>(activity);
        final ViewTreeObserver observer = decor.getViewTreeObserver();
        if (observer.isAlive()) {
            observer.addOnDrawListener(new ViewTreeObserver.OnDrawListener() {
                private boolean reported;
                @Override public void onDraw() {
                    if (reported) return;
                    reported = true;
                    stage("unity_decor_first_draw");
                    if (hasSurfaceView(decor)) stage("unity_surface_attached");
                    decor.post(() -> {
                        ViewTreeObserver current = decor.getViewTreeObserver();
                        if (current.isAlive()) current.removeOnDrawListener(this);
                    });
                }
            });
        }
        WATCH.schedule(() -> {
            Activity target = ref.get();
            if (target == null || target.isFinishing() || target.isDestroyed()) return;
            target.runOnUiThread(() -> {
                if (target.isFinishing() || target.isDestroyed()) return;
                Window w = target.getWindow();
                View v = w != null ? w.getDecorView() : null;
                if (v == null || !hasSurfaceView(v)) {
                    stage("unity_surface_not_observed_15s");
                }
            });
        }, 15, TimeUnit.SECONDS);
    }
    @Override public void onActivityPreResumed(Activity activity) {
        if (isGame(activity)) {
            RESUME.observe(ResumeWatchdog.Phase.RESUME_BEGIN);
            stage("unity_activity_resume_begin");
        }
    }
    @Override public void onActivityPostResumed(Activity activity) {
        if (isGame(activity)) {
            RESUME.complete();
            stage("unity_activity_resume_returned");
        }
    }
    @Override public void onActivityPaused(Activity activity) {
        resumed.remove(activity);
        updateScreen(activity);
        updateLoadingHint();
    }
    @Override public void onActivityStopped(Activity activity) {
        resumed.remove(activity);
        updateScreen(activity);
        updateLoadingHint();
    }
    @Override public void onActivityDestroyed(Activity activity) {
        if (isGame(activity)) stage("unity_activity_destroyed");
        preparing.remove(activity);
        resumed.remove(activity);
        updateScreen(activity);
        updateLoadingHint();
    }
    // Pre-create is dispatched on Android 10+; never label an Activity callback as a rendered frame.
    @Override public void onActivityPreCreated(Activity activity, Bundle state) {
        if (isGame(activity)) {
            RESUME.observe(ResumeWatchdog.Phase.CREATE_BEGIN);
            stage("unity_activity_create_begin");
        }
    }
    @Override public void onActivityCreated(Activity activity, Bundle state) {
        if (isGame(activity)) {
            RESUME.observe(ResumeWatchdog.Phase.CREATE_CALLBACK);
            stage("unity_activity_created");
        }
    }
    @Override public void onActivityPostCreated(Activity activity, Bundle state) {
        if (isGame(activity)) {
            RESUME.observe(ResumeWatchdog.Phase.CREATE_RETURNED);
            stage("unity_activity_create_returned");
        }
    }
    @Override public void onActivityStarted(Activity activity) {
        if (isGame(activity)) {
            RESUME.observe(ResumeWatchdog.Phase.START_CALLBACK);
            NativeBridgeLayout.loaded();
            stage("unity_activity_started");
        }
    }
    @Override public void onActivityPostStarted(Activity activity) {
        if (isGame(activity)) {
            RESUME.observe(ResumeWatchdog.Phase.START_RETURNED);
            stage("unity_activity_start_returned");
        }
    }
    @Override public void onActivitySaveInstanceState(Activity activity, Bundle state) { }
}
