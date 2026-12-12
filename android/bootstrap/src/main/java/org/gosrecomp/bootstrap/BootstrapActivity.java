package org.gosrecomp.bootstrap;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.system.Os;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import java.io.File;
import java.io.IOException;
import java.io.InterruptedIOException;
import java.lang.ref.WeakReference;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;

/** Opt-in first-launch gate for an APK with locally prepared, indexed game payloads. */
public final class BootstrapActivity extends Activity {
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final ExecutorService WORK = Executors.newSingleThreadExecutor();
    private static Job current;
    private static boolean unityStarted;
    private static int launchers;
    private boolean registered;

    static boolean gameActive() { return unityStarted || launchers > 0; }
    private TextView message;
    private ProgressBar progress;
    private Button retry;
    private Button cancel;
    private Job job;
    private boolean resumed;
    private boolean launched;

    @Override public void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (SaveActivity.open || SaveActivity.writing) {
            android.widget.Toast.makeText(this, "Close the save manager first.", android.widget.Toast.LENGTH_LONG).show();
            finish();
            return;
        }
        registered = true;
        launchers++;
        GameRuntimePolicy.install(getApplication());
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setGravity(Gravity.CENTER);
        int inset = Math.round(28 * getResources().getDisplayMetrics().density);
        layout.setPadding(inset, inset, inset, inset);
        TextView title = new TextView(this);
        title.setText("Preparing your game");
        title.setTextSize(24);
        message = new TextView(this);
        message.setTextSize(16);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        retry = new Button(this);
        retry.setText("Retry");
        retry.setOnClickListener(view -> attachJob(true));
        cancel = new Button(this);
        cancel.setText("Cancel");
        cancel.setOnClickListener(view -> cancelPreparation());
        layout.addView(title);
        layout.addView(message);
        layout.addView(progress, LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        layout.addView(retry);
        layout.addView(cancel);
        setContentView(layout);
        attachJob(false);
    }

    @Override protected void onStart() {
        super.onStart();
        if (job != null) job.observe(this);
        render();
    }
    @Override protected void onResume() { super.onResume(); resumed = true; render(); }
    @Override protected void onPause() { resumed = false; super.onPause(); }
    @Override protected void onStop() { if (job != null) job.forget(this); super.onStop(); }
    @Override protected void onDestroy() {
        if (registered) launchers--;
        if (job != null) job.forget(this);
        super.onDestroy();
    }
    @Override public void onWindowFocusChanged(boolean focused) { super.onWindowFocusChanged(focused); if (focused) render(); }

    private void attachJob(boolean retryRequested) {
        if (launched || isDestroyed()) return;
        if (job != null) job.forget(this);
        synchronized (BootstrapActivity.class) {
            if (current == null || current.claimed.get()
                    || (retryRequested && current.state != State.RUNNING)) {
                current = new Job(getApplicationContext());
                final Job started = current;
                WORK.execute(started::run);
            }
            job = current;
        }
        job.observe(this);
        render();
    }

    private void cancelPreparation() {
        if (job == null || job.state != State.RUNNING) return;
        job.cancelled.set(true);
        cancel.setEnabled(false);
        message.setText("Stopping safely… You can resume next time.");
    }

    private void render() {
        if (job == null || message == null || isDestroyed() || isFinishing()) return;
        boolean running = job.state == State.RUNNING;
        GameRuntimePolicy.setPreparing(this, running);
        progress.setVisibility(running ? View.VISIBLE : View.GONE);
        progress.setIndeterminate(running && job.total == 0);
        if (job.total > 0) { progress.setMax(job.total); progress.setProgress(job.done); }
        retry.setVisibility(job.state == State.FAILED || job.state == State.CANCELLED ? View.VISIBLE : View.GONE);
        retry.setText(job.state == State.CANCELLED ? "Resume preparation" : "Retry");
        cancel.setVisibility(running ? View.VISIBLE : View.GONE);
        cancel.setEnabled(running && !job.cancelled.get());
        message.setText(job.text);
        if (job.state == State.READY && resumed && hasWindowFocus() && !launched && job.claimed.compareAndSet(false, true)) {
            try {
                File image = new File(getFilesDir(), "UnityFramework");
                if (!image.isFile() || image.length() <= 0L) {
                    GameRuntimePolicy.stage("missing_game_image");
                    throw new IOException("Missing or empty UnityFramework game image.");
                }
                Os.setenv("GOSR_GAME_IMAGE", image.getAbsolutePath(), true);
                Intent intent = new Intent().setClassName(getPackageName(), "com.unity3d.player.UnityPlayerActivity")
                        .addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT | Intent.FLAG_ACTIVITY_SINGLE_TOP);
                NativeBridgeLayout.prepare(getApplicationInfo().nativeLibraryDir);
                GameRuntimePolicy.handoffBegin();
                startActivity(intent);
                unityStarted = true;
                GameRuntimePolicy.stage("unity_handoff_returned");
                launched = true;
                finish();
            } catch (Exception failure) {
                NativeBridgeLayout.release();
                GameRuntimePolicy.handoffFailed();
                job.claimed.set(false);
                job.text = "Game files are ready, but the game could not start. Check this build’s launcher integration.";
                job.state = State.FAILED;
                job.publish();
            }
        }
    }

    private enum State { RUNNING, READY, FAILED, CANCELLED }

    /** Holds Application only; configuration changes attach to one existing worker. */
    private static final class Job {
        final Context app;
        final AtomicBoolean cancelled = new AtomicBoolean();
        final AtomicBoolean claimed = new AtomicBoolean();
        final CopyOnWriteArrayList<WeakReference<BootstrapActivity>> observers = new CopyOnWriteArrayList<WeakReference<BootstrapActivity>>();
        volatile State state = State.RUNNING;
        volatile String text = "Checking packaged game data…";
        volatile int done;
        volatile int total;

        Job(Context app) { this.app = app; }

        void observe(BootstrapActivity activity) {
            forget(activity);
            observers.add(new WeakReference<BootstrapActivity>(activity));
        }
        void forget(BootstrapActivity activity) {
            for (WeakReference<BootstrapActivity> reference : observers) {
                BootstrapActivity existing = reference.get();
                if (existing == null || existing == activity) observers.remove(reference);
            }
        }
        void publish() {
            MAIN.post(() -> {
                for (WeakReference<BootstrapActivity> reference : observers) {
                    BootstrapActivity activity = reference.get();
                    if (activity == null) observers.remove(reference);
                    else if (activity.job == this) activity.render();
                }
            });
        }
        void run() {
            GameRuntimePolicy.stage("preparation_begin");
            try {
                File external = app.getExternalFilesDir(null);
                if (external == null) throw new IOException("Game storage is unavailable.");
                SaveArchive.recover(external.toPath(), app.getFilesDir().toPath());
                AssetBootstrap.Result result = BootstrapGate.prepare(app.getFilesDir().getCanonicalFile().toPath(),
                        // Resolve the OS-provided storage root, then check every app-owned descendant.
                        new File(external.getCanonicalFile(), "data/cache").toPath(),
                        new File(app.getApplicationInfo().sourceDir), cancelled::get,
                        (phase, completed, count) -> {
                            done = completed;
                            total = count;
                            text = (phase.equals("checking") ? "Checking game files  " : "Preparing game files  ") + completed + " / " + count;
                            if (completed == 1 || completed % 25 == 0 || completed == count) publish();
                        });
                if (cancelled.get()) throw new InterruptedIOException();
                text = "Game files verified. Starting…";
                GameRuntimePolicy.stage("preparation_complete hashed=" + result.hashed
                        + " copied=" + result.copied + " reused=" + result.reused);
                state = State.READY;
            } catch (InterruptedIOException cancelledWork) {
                text = "Preparation paused. Verified files were kept; resume when ready.";
                GameRuntimePolicy.stage("preparation_cancelled");
                state = State.CANCELLED;
            } catch (AssetBootstrap.ExistingDataException differentBuild) {
                text = "Existing game files belong to a different build. Preparation stopped to preserve your data.";
                GameRuntimePolicy.stage("preparation_failed");
                state = State.FAILED;
            } catch (AssetBootstrap.StorageException noSpace) {
                text = "There is not enough free storage. Free some space, then retry.";
                GameRuntimePolicy.stage("preparation_failed");
                state = State.FAILED;
            } catch (Exception failure) {
                // Report only a bounded failure category, not paths or raw exception messages.
                String reason = failure instanceof SecurityException ? "storage-access"
                        : failure instanceof IOException ? "file-io" : "unexpected";
                text = "Game data could not be verified (" + reason + "). Existing files were preserved. Check the APK and available storage, then retry.";
                GameRuntimePolicy.stage("preparation_failed_" + reason);
                state = State.FAILED;
            }
            publish();
        }
    }
}
