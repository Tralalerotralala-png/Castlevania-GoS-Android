package org.gosrecomp.local;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.util.Log;
import android.view.Gravity;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.TextView;
import java.io.*;
import java.lang.ref.WeakReference;
import org.gosrecomp.bootstrap.AssetIndex;
import org.gosrecomp.bootstrap.GameRuntimePolicy;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.util.*;
import java.util.concurrent.CopyOnWriteArrayList;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

public final class PrepareActivity extends Activity {
    private static final ExecutorService WORK = Executors.newSingleThreadExecutor();
    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final String TAG = "GoSAssets";
    private static final String PREFIX = "assets/gos-payload/";
    private static Preparation current;
    private TextView status;
    private ProgressBar progress;
    private Button retry;
    private Preparation preparation;
    private boolean resumed;
    private boolean launched;

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        LinearLayout layout = new LinearLayout(this);
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setGravity(Gravity.CENTER);
        int inset = Math.round(28 * getResources().getDisplayMetrics().density);
        layout.setPadding(inset, inset, inset, inset);
        status = new TextView(this);
        status.setTextSize(20);
        progress = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        retry = new Button(this);
        retry.setText("Retry");
        retry.setOnClickListener(v -> prepare(true));
        layout.addView(status);
        layout.addView(progress, -1, -2);
        layout.addView(retry);
        setContentView(layout);
        prepare(false);
    }

    private void prepare(boolean retryRequested) {
        if (launched || isDestroyed() || isFinishing()) return;
        if (preparation != null) preparation.forget(this);
        synchronized (PrepareActivity.class) {
            if (current == null || current.claimed.get()
                    || (retryRequested && current.finished && current.failed)) {
                current = new Preparation(getApplicationContext());
                Preparation started = current;
                WORK.execute(started::run);
            }
            preparation = current;
        }
        preparation.observe(this);
        render();
    }
    @Override protected void onStart() {
        super.onStart();
        if (preparation != null) preparation.observe(this);
        render();
    }
    @Override protected void onResume() { super.onResume(); resumed = true; render(); }
    @Override protected void onPause() { resumed = false; super.onPause(); }
    @Override protected void onStop() {
        if (preparation != null) preparation.forget(this);
        super.onStop();
    }
    @Override protected void onDestroy() {
        if (preparation != null) preparation.forget(this);
        GameApplication.setPreparing(this, false);
        super.onDestroy();
    }
    @Override public void onWindowFocusChanged(boolean focused) {
        super.onWindowFocusChanged(focused);
        if (focused) render();
    }

    private void render() {
        if (preparation == null || status == null || isDestroyed() || isFinishing()) return;
        boolean running = !preparation.finished;
        GameApplication.setPreparing(this, running);
        retry.setVisibility(preparation.failed ? android.view.View.VISIBLE : android.view.View.GONE);
        progress.setVisibility(running ? android.view.View.VISIBLE : android.view.View.GONE);
        progress.setIndeterminate(running && preparation.total == 0);
        if (preparation.total > 0) {
            progress.setMax(preparation.total);
            progress.setProgress(preparation.done);
        }
        status.setText(preparation.text);
        if (running || preparation.failed || launched || !resumed || !hasWindowFocus()) return;
        File frameworkImage = new File(getFilesDir(), "UnityFramework");
        if (!frameworkImage.isFile() || frameworkImage.length() <= 0L) {
            preparation.failed = true;
            preparation.text = "Game executable (UnityFramework) is missing or empty. Please retry preparation.";
            GameRuntimePolicy.stage("missing_game_image");
            preparation.publish();
            return;
        }
        if (!preparation.claimed.compareAndSet(false, true)) { finish(); return; }
        try {
            GameRuntimePolicy.handoffBegin();
            startActivity(new Intent().setClassName(this, "com.unity3d.player.UnityPlayerActivity")
                    .addFlags(Intent.FLAG_ACTIVITY_REORDER_TO_FRONT | Intent.FLAG_ACTIVITY_SINGLE_TOP));
            GameRuntimePolicy.stage("unity_handoff_returned");
            launched = true;
            finish();
        } catch (RuntimeException failure) {
            preparation.claimed.set(false);
            preparation.failed = true;
            preparation.text = "Game files are ready, but the game could not start. Please retry.";
            preparation.publish();
            GameRuntimePolicy.handoffFailed();
            Log.e(TAG, "Game activity could not start", failure);
        }
    }

    private static final class Preparation {
        final Context app;
        final AtomicBoolean claimed = new AtomicBoolean();
        final AtomicBoolean pendingUpdate = new AtomicBoolean();
        final CopyOnWriteArrayList<WeakReference<PrepareActivity>> observers = new CopyOnWriteArrayList<>();
        volatile boolean finished, failed;
        volatile int done, total;
        volatile String text = "Checking game files…";

        Preparation(Context app) { this.app = app; }
        void observe(PrepareActivity activity) { forget(activity); observers.add(new WeakReference<>(activity)); }
        void forget(PrepareActivity activity) {
            for (WeakReference<PrepareActivity> ref : observers) {
                if (ref.get() == null || ref.get() == activity) observers.remove(ref);
            }
        }
        void publish() {
            if (!pendingUpdate.compareAndSet(false, true)) return;
            MAIN.post(() -> {
                pendingUpdate.set(false);
                for (WeakReference<PrepareActivity> ref : observers) {
                    PrepareActivity activity = ref.get();
                    if (activity == null) observers.remove(ref);
                    else if (activity.preparation == this) activity.render();
                }
            });
        }
        void run() {
            long started = SystemClock.elapsedRealtime();
            GameRuntimePolicy.stage("preparation_begin");
            try {
                File external = app.getExternalFilesDir(null);
                if (external == null) throw new IOException("Game storage is unavailable.");
                Result result = installAssets(app.getFilesDir().getCanonicalFile(), external.getCanonicalFile(),
                        new File(app.getApplicationInfo().sourceDir), (completed, count) -> {
                            done = completed; total = count;
                            text = "Preparing game files  " + completed + " / " + count;
                            publish();
                        });
                Log.i(TAG, "Prepared: files=" + result.files + " copied=" + result.copied + " hashed=" + result.hashed
                        + " bytesCopied=" + result.bytesCopied + " bytesHashed=" + result.bytesHashed
                        + " metadataReads=" + result.metadataReads + " elapsedMs=" + (SystemClock.elapsedRealtime() - started)
                        + " startedMs=" + started);
                if (!result.cacheStored) Log.w(TAG, "Verification cache unavailable; next launch will recheck game files");
                GameRuntimePolicy.stage("preparation_complete");
                text = "Game files ready. Starting…";
            } catch (StorageShortfallException spaceError) {
                failed = true;
                text = spaceError.getMessage();
                GameRuntimePolicy.stage("preparation_failed_storage");
                Log.e(TAG, "Game file preparation failed: storage", spaceError);
            } catch (Exception failure) {
                failed = true;
                String detail = failure.getMessage();
                text = "Couldn't prepare game files"
                        + (detail != null && !detail.trim().isEmpty() ? " (" + detail.trim() + ")" : "")
                        + ". Check storage and this build, then retry.";
                GameRuntimePolicy.stage("preparation_failed");
                Log.e(TAG, "Game file preparation failed", failure);
            }
            finished = true;
            publish();
        }
    }

    interface Progress { void changed(int done, int total); }
    static final class StorageShortfallException extends IOException {
        StorageShortfallException(String message) { super(message); }
    }
    static final class Result {
        int files, copied, hashed, metadataReads;
        long bytesCopied, bytesHashed;
        boolean cacheStored;
    }
    private static byte[] digest(InputStream src, OutputStream dest, byte[] buffer, long expected) throws Exception {
        MessageDigest hash = MessageDigest.getInstance("SHA-256");
        long count = 0;
        for (int n; (n = src.read(buffer)) != -1; ) {
            if (n == 0) continue;
            if (n > expected - count) throw new IOException("Game file exceeds its declared size.");
            count += n;
            hash.update(buffer, 0, n);
            if (dest != null) dest.write(buffer, 0, n);
        }
        if (count != expected) throw new IOException("Game file is incomplete.");
        return hash.digest();
    }
    private static String hex(byte[] bytes) {
        char[] chars = new char[bytes.length * 2];
        String digits = "0123456789abcdef";
        for (int i = 0; i < bytes.length; i++) {
            chars[2*i] = digits.charAt((bytes[i] & 255) >>> 4);
            chars[2*i+1] = digits.charAt(bytes[i] & 15);
        }
        return new String(chars);
    }
    private static long[] readStamp(Path stamp, String id, int count) {
        try {
            BasicFileAttributes attrs = Files.readAttributes(stamp, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            if (!attrs.isRegularFile() || attrs.size() != 66L + count * 8L) return null;
            try (DataInputStream in = new DataInputStream(new BufferedInputStream(Files.newInputStream(stamp, LinkOption.NOFOLLOW_LINKS)))) {
                if (!id.equals(in.readUTF())) return null;
                long[] times = new long[count];
                for (int i = 0; i < count; i++) times[i] = in.readLong();
                return in.read() == -1 ? times : null;
            }
        } catch (IOException ignored) { return null; }
    }
    private static BasicFileAttributes metadata(Path file, Result result) throws IOException {
        result.metadataReads++;
        try {
            BasicFileAttributes attrs = Files.readAttributes(file, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            if (!attrs.isRegularFile()) throw new IOException("Game asset is not a regular file.");
            return attrs;
        } catch (NoSuchFileException absent) { return null; }
    }
    private static boolean sameFile(BasicFileAttributes a, BasicFileAttributes b) {
        return b != null && a.size() == b.size() && a.lastModifiedTime().equals(b.lastModifiedTime())
                && Objects.equals(a.fileKey(), b.fileKey());
    }
    private static void checkParents(Path file, Set<Path> checked) throws IOException {
        for (Path parent = file.getParent(); parent != null; parent = parent.getParent()) {
            if (checked.contains(parent)) break;
            if (Files.isSymbolicLink(parent)) throw new IOException("Linked game storage is unsupported.");
            checked.add(parent);
        }
    }
    static Result installAssets(File internalDirectory, File externalDirectory, File installedApk, Progress progress) throws Exception {
        Path internal = internalDirectory.toPath();
        Path cache = externalDirectory.toPath().resolve("data/cache");
        Path stamp = internal.resolve("gos-payload.stamp");
        Path nextStamp = internal.resolve("gos-payload.next");
        byte[] buffer = new byte[128 * 1024];
        Result result = new Result();
        try (ZipFile apk = new ZipFile(installedApk)) {
            ZipEntry index = apk.getEntry("assets/gos-index.tsv");
            if (index == null || index.getSize() < 1 || index.getSize() > 21L * 1024 * 1024) throw new IOException("Missing or invalid game index.");
            MessageDigest indexHash = MessageDigest.getInstance("SHA-256");
            AssetIndex parsed;
            try (InputStream rows = new DigestInputStream(apk.getInputStream(index), indexHash)) {
                parsed = AssetIndex.read(rows);
            }
            List<AssetIndex.Entry> entries = parsed.entries;
            result.files = entries.size();
            String indexId = hex(indexHash.digest());
            long[] prior = readStamp(stamp, indexId, result.files);
            long[] times = new long[result.files];
            Set<Path> checkedParents = new HashSet<>();
            long lastProgress = 0;
            // Preflight missing bytes against internal/external free space before copying.
            long missingInternal = 0L;
            long missingExternal = 0L;
            boolean[] needsCopy = new boolean[entries.size()];
            BasicFileAttributes[] cachedAttrs = new BasicFileAttributes[entries.size()];
            for (int i = 0; i < entries.size(); i++) {
                AssetIndex.Entry entry = entries.get(i);
                Path out = (entry.path.equals("UnityFramework") ? internal : cache).resolve(entry.path);
                checkParents(out, checkedParents);
                BasicFileAttributes attrs = metadata(out, result);
                boolean valid = attrs != null && attrs.size() == entry.bytes;
                if (valid && (prior == null || attrs.lastModifiedTime().toMillis() != prior[i])) {
                    try (InputStream src = Files.newInputStream(out, LinkOption.NOFOLLOW_LINKS)) {
                        valid = entry.sha256.equals(hex(digest(src, null, buffer, entry.bytes)));
                    }
                    BasicFileAttributes after = metadata(out, result);
                    if (!sameFile(attrs, after)) throw new IOException("Game file changed during verification.");
                    attrs = after;
                    result.hashed++;
                    result.bytesHashed += entry.bytes;
                }
                if (!valid) {
                    needsCopy[i] = true;
                    if (entry.path.equals("UnityFramework")) missingInternal += entry.bytes;
                    else missingExternal += entry.bytes;
                } else {
                    cachedAttrs[i] = attrs;
                }
            }
            if (missingInternal > 0L || missingExternal > 0L) {
                Files.createDirectories(cache);
                long reserve = 16L * 1024L * 1024L;
                // Android disallows Files.getFileStore(); use File.getUsableSpace instead.
                // Budget both destinations together when both need data: emulated storage
                // may share the internal disk despite presenting a different mount.
                long internalAvailable = internal.toFile().getUsableSpace();
                long externalAvailable = cache.toFile().getUsableSpace();
                if (missingInternal > 0L && missingExternal > 0L) {
                    long needed = missingInternal + missingExternal + reserve;
                    long avail = Math.min(internalAvailable, externalAvailable);
                    if (avail < needed) {
                        throw new StorageShortfallException("Not enough free storage: need " + ((needed + 1048575L) / 1048576L)
                                + " MB, available " + (avail / 1048576L) + " MB.");
                    }
                } else {
                    if (missingInternal > 0L && internalAvailable < missingInternal + reserve) {
                        throw new StorageShortfallException("Not enough internal storage for UnityFramework.");
                    }
                    if (missingExternal > 0L && externalAvailable < missingExternal + reserve) {
                        throw new StorageShortfallException("Not enough storage for game assets.");
                    }
                }
            }
            for (int i = 0; i < entries.size(); i++) {
                AssetIndex.Entry entry = entries.get(i);
                Path out = (entry.path.equals("UnityFramework") ? internal : cache).resolve(entry.path);
                BasicFileAttributes attrs = cachedAttrs[i];
                if (needsCopy[i]) {
                    checkParents(out, new HashSet<Path>());
                    Files.createDirectories(out.getParent());
                    Path stage = out.resolveSibling(".gos-import-part");
                    ZipEntry member = apk.getEntry(PREFIX + entry.path);
                    if (member == null || member.getSize() != entry.bytes) throw new IOException("Missing packaged game asset: " + entry.path);
                    try {
                        try (InputStream src = apk.getInputStream(member);
                                OutputStream dest = Files.newOutputStream(stage, StandardOpenOption.CREATE,
                                        StandardOpenOption.TRUNCATE_EXISTING, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)) {
                            if (!entry.sha256.equals(hex(digest(src, dest, buffer, entry.bytes)))) throw new IOException("Damaged packaged game asset: " + entry.path);
                        }
                        Files.move(stage, out, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
                    } finally { Files.deleteIfExists(stage); }
                    attrs = metadata(out, result);
                    if (attrs == null || attrs.size() != entry.bytes) throw new IOException("Installed game asset is incomplete: " + entry.path);
                    result.copied++;
                    result.bytesCopied += entry.bytes;
                }
                times[i] = attrs.lastModifiedTime().toMillis();
                long now = System.nanoTime();
                if (i == 0 || i + 1 == result.files || now - lastProgress >= 100_000_000L) {
                    progress.changed(i + 1, result.files);
                    lastProgress = now;
                }
            }
            if (prior != null && Arrays.equals(prior, times)) {
                result.cacheStored = true;
            } else {
                try {
                    try (DataOutputStream next = new DataOutputStream(new BufferedOutputStream(Files.newOutputStream(nextStamp,
                            StandardOpenOption.CREATE, StandardOpenOption.TRUNCATE_EXISTING, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)))) {
                        next.writeUTF(indexId);
                        for (long time : times) next.writeLong(time);
                    }
                    Files.move(nextStamp, stamp, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
                    result.cacheStored = true;
                } catch (IOException cacheUnavailable) {
                    try { Files.deleteIfExists(nextStamp); } catch (IOException ignored) { }
                }
            }
        }
        return result;
    }
}
