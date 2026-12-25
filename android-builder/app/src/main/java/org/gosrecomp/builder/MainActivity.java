package org.gosrecomp.builder;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.content.pm.SigningInfo;
import android.database.Cursor;
import android.graphics.Color;
import android.graphics.Typeface;
import android.graphics.drawable.GradientDrawable;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.provider.OpenableColumns;
import android.provider.Settings;
import android.util.Log;
import android.view.Gravity;
import android.view.WindowManager;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.ProgressBar;
import android.widget.ScrollView;
import android.widget.TextView;
import androidx.core.content.FileProvider;
import com.chaquo.python.PyObject;
import com.chaquo.python.Python;
import com.chaquo.python.android.AndroidPlatform;
import java.io.File;
import java.io.FileOutputStream;
import java.io.InputStream;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

public class MainActivity extends Activity {
    private static final String TAG = "GoSBuilder";
    private static final int REQ_PICK_IPA = 1001;
    private static final String RUNTIME_ASSET = "runtime/android-runtime.zip";
    private static final String GAME = "org.gosrecomp.android";

    private final ExecutorService executor = Executors.newSingleThreadExecutor();
    private Uri selectedIpaUri;
    private File builtApkFile;
    private volatile boolean busy = false;

    private TextView ipaLabel;
    private TextView statusLabel;
    private ProgressBar progressBar;
    private Button pickButton;
    private android.widget.CheckBox skipSplash;
    private android.widget.CheckBox skipOpening;
    private Button buildButton;
    private Button installButton;

    public interface ProgressCallback {
        void onProgress(double fraction, String message);
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        if (!Python.isStarted()) {
            Python.start(new AndroidPlatform(this));
        }

        buildUi();
        checkBuiltApk();
        runStartupSelfCheck();

        String testIpa = BuildConfig.DEBUG && getIntent() != null ? getIntent().getStringExtra("test_ipa_path") : null;
        if (testIpa != null && !testIpa.isEmpty()) {
            File f = new File(testIpa);
            if (f.isFile()) {
                ipaLabel.setText("Selected: " + f.getName());
                runBuildPipeline(f);
            } else {
                Log.e(TAG, "TEST_BUILD_ERROR missing file: " + testIpa);
            }
        }
    }

    private void buildUi() {
        int bg = Color.parseColor("#12101A");
        int cardBg = Color.parseColor("#211C2D");
        int gold = Color.parseColor("#D4AF37");
        int crimson = Color.parseColor("#8B1E2D");
        int emerald = Color.parseColor("#2A7B52");
        int text = Color.parseColor("#F2ECE1");
        int muted = Color.parseColor("#A79FB5");

        ScrollView scroll = new ScrollView(this);
        scroll.setBackgroundColor(bg);
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setPadding(dp(20), dp(28), dp(20), dp(28));
        scroll.addView(root);

        TextView title = new TextView(this);
        title.setText("GoSRecomp · Android Builder");
        title.setTextColor(gold);
        title.setTextSize(22);
        title.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        title.setGravity(Gravity.CENTER_HORIZONTAL);
        root.addView(title);

        TextView version = new TextView(this);
        version.setText("BUILDER VERSION  " + BuildConfig.VERSION_NAME);
        version.setTextColor(gold);
        version.setTextSize(11);
        version.setTypeface(Typeface.MONOSPACE, Typeface.BOLD);
        version.setGravity(Gravity.CENTER_HORIZONTAL);
        version.setPadding(0, dp(4), 0, 0);
        root.addView(version);

        TextView subtitle = new TextView(this);
        subtitle.setText("On-Device iOS 1.4.2 -> Android ARM64 APK Builder");
        subtitle.setTextColor(muted);
        subtitle.setTextSize(13);
        subtitle.setGravity(Gravity.CENTER_HORIZONTAL);
        subtitle.setPadding(0, dp(4), 0, dp(20));
        root.addView(subtitle);

        LinearLayout card = new LinearLayout(this);
        card.setOrientation(LinearLayout.VERTICAL);
        card.setPadding(dp(16), dp(16), dp(16), dp(16));
        GradientDrawable cardDrawable = new GradientDrawable();
        cardDrawable.setColor(cardBg);
        cardDrawable.setCornerRadius(dp(8));
        cardDrawable.setStroke(dp(1), gold);
        card.setBackground(cardDrawable);
        root.addView(card);

        ipaLabel = new TextView(this);
        ipaLabel.setText("Step 1: Select your unmodified iOS 1.4.2 .ipa file.");
        ipaLabel.setTextColor(text);
        ipaLabel.setTextSize(14);
        ipaLabel.setPadding(0, 0, 0, dp(12));
        card.addView(ipaLabel);

        pickButton = makeButton("1. Select iOS 1.4.2 .ipa", Color.parseColor("#352E47"), gold);
        pickButton.setOnClickListener(v -> pickIpa());
        card.addView(pickButton);
        skipSplash = new android.widget.CheckBox(this);
        skipSplash.setText("Skip Apple Arcade startup splash");
        skipSplash.setTextColor(gold);
        skipSplash.setChecked(false);
        skipSplash.setSaveEnabled(false);
        skipSplash.setTooltipText("Replaces the intro logos with a brief blank clip. Keeps all story movies.");
        card.addView(skipSplash);
        skipOpening = new android.widget.CheckBox(this);
        skipOpening.setText("Skip opening video");
        skipOpening.setTextColor(gold);
        skipOpening.setSaveEnabled(false);
        skipOpening.setTooltipText("Use a brief blank clip if the opening video fails to play. Story movies stay unchanged.");
        card.addView(skipOpening);

        progressBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progressBar.setMax(1000);
        progressBar.setProgress(0);
        LinearLayout.LayoutParams pbLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(18)
        );
        pbLp.setMargins(0, dp(16), 0, dp(8));
        progressBar.setLayoutParams(pbLp);
        card.addView(progressBar);

        statusLabel = new TextView(this);
        statusLabel.setText("Ready. Select an iOS 1.4.2 .ipa to begin.");
        statusLabel.setTextColor(muted);
        statusLabel.setTextSize(13);
        statusLabel.setPadding(0, 0, 0, dp(16));
        card.addView(statusLabel);

        buildButton = makeButton("2. Build GoSRecomp.apk", crimson, text);
        buildButton.setEnabled(false);
        buildButton.setOnClickListener(v -> startBuild());
        card.addView(buildButton);

        LinearLayout.LayoutParams instLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT
        );
        instLp.setMargins(0, dp(12), 0, 0);
        installButton = makeButton("3. Install GoSRecomp.apk", emerald, text);
        installButton.setLayoutParams(instLp);
        installButton.setEnabled(false);
        installButton.setOnClickListener(v -> installBuiltApk());
        card.addView(installButton);
        Button saves = makeButton("Back up or restore saves", emerald, text);
        saves.setOnClickListener(v -> {
            try {
                startActivity(new Intent().setClassName(GAME, "org.gosrecomp.bootstrap.SaveActivity"));
            } catch (android.content.ActivityNotFoundException | SecurityException unavailable) {
                statusLabel.setText("Requires an updated game. For older versions use USB backup in the Windows builder. Do not uninstall.");
            }
        });
        card.addView(saves);

        TextView note = new TextView(this);
        note.setText("Runs completely offline on your phone. Requires ~5 GB free space during conversion.");
        note.setTextColor(muted);
        note.setTextSize(12);
        note.setGravity(Gravity.CENTER_HORIZONTAL);
        note.setPadding(0, dp(18), 0, 0);
        root.addView(note);

        setContentView(scroll);
    }

    private Button makeButton(String label, int bg, int fg) {
        Button b = new Button(this);
        b.setText(label);
        b.setTextColor(fg);
        b.setAllCaps(false);
        b.setTypeface(Typeface.DEFAULT_BOLD);
        GradientDrawable gd = new GradientDrawable();
        gd.setColor(bg);
        gd.setCornerRadius(dp(6));
        b.setBackground(gd);
        b.setPadding(dp(14), dp(12), dp(14), dp(12));
        return b;
    }

    private int dp(int v) {
        return Math.round(v * getResources().getDisplayMetrics().density);
    }

    private void runStartupSelfCheck() {
        executor.execute(() -> {
            try {
                PyObject mod = Python.getInstance().getModule("gos_android_ondevice");
                String res = mod.callAttr("self_check").toString();
                Log.i(TAG, "python_self_check=" + res);
                String signerRes = LocalApkSigner.selfTest(this);
                Log.i(TAG, "signer_self_check=" + signerRes);
            } catch (Throwable t) {
                Log.e(TAG, "startup self_check failed", t);
                runOnUiThread(() -> statusLabel.setText("Startup error: " + t.getMessage()));
            }
        });
    }

    private File outputApkPath() {
        File dir = getExternalFilesDir(null);
        if (dir == null) {
            dir = getFilesDir();
        }
        return new File(dir, "GoSRecomp.apk");
    }

    private void checkBuiltApk() {
        File candidate = outputApkPath();
        PackageInfo info = archiveInfo(getPackageManager(), candidate.getPath());
        if (isCurrentGame(info)) {
            builtApkFile = candidate;
            installButton.setEnabled(true);
        }
    }

    private void pickIpa() {
        if (busy) return;
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType("*/*");
        startActivityForResult(intent, REQ_PICK_IPA);
    }

    @Override
    protected void onActivityResult(int requestCode, int resultCode, Intent data) {
        super.onActivityResult(requestCode, resultCode, data);
        if (requestCode == REQ_PICK_IPA && resultCode == RESULT_OK && data != null && data.getData() != null) {
            selectedIpaUri = data.getData();
            String name = displayName(selectedIpaUri);
            ipaLabel.setText("Selected: " + name);
            buildButton.setEnabled(true);
            statusLabel.setText("IPA selected. Tap Build GoSRecomp.apk (4-8 min).");
        }
    }

    private String displayName(Uri uri) {
        try (Cursor c = getContentResolver().query(uri, null, null, null, null)) {
            if (c != null && c.moveToFirst()) {
                int idx = c.getColumnIndex(OpenableColumns.DISPLAY_NAME);
                if (idx >= 0) return c.getString(idx);
            }
        } catch (Throwable ignored) {}
        return uri.getLastPathSegment();
    }

    private void setBusy(boolean active) {
        busy = active;
        runOnUiThread(() -> {
            pickButton.setEnabled(!active);
            skipSplash.setEnabled(!active);
            skipOpening.setEnabled(!active);
            buildButton.setEnabled(!active && selectedIpaUri != null);
            installButton.setEnabled(!active && builtApkFile != null && builtApkFile.isFile());
            if (active) {
                getWindow().addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            } else {
                getWindow().clearFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON);
            }
        });
    }

    private void startBuild() {
        if (busy || selectedIpaUri == null) return;
        runBuildPipeline(null);
    }

    private void runBuildPipeline(File directIpaFile) {
        if (busy) return;
        if (directIpaFile == null && selectedIpaUri == null) return;
        final boolean skipStartupSplash = skipSplash.isChecked();
        final boolean skipOpeningVideo = skipOpening.isChecked();
        setBusy(true);
        progressBar.setProgress(10);
        statusLabel.setText("Preparing local workspace…");

        executor.execute(() -> {
            File donorCopy = null;
            boolean deleteDonorCopy = false;
            try {
                File runtimeFile = extractRuntimeAssetIfNeeded();
                if (directIpaFile != null) {
                    donorCopy = directIpaFile;
                } else {
                    donorCopy = copyUriToCache(selectedIpaUri);
                    deleteDonorCopy = true;
                }
                File unsignedApk = new File(getCacheDir(), "game-unsigned.apk");
                File signedApk = outputApkPath();

                PyObject mod = Python.getInstance().getModule("gos_android_ondevice");
                final boolean text310 = TextShaderProbe.supported();
                Log.i(TAG, text310 ? "Text shaders ES 3.1" : "Text shaders ES 3.0");
                ProgressCallback cb = (fraction, message) -> runOnUiThread(() -> {
                    progressBar.setProgress(Math.max(0, Math.min(1000, (int) Math.round(fraction * 1000.0))));
                    statusLabel.setText(message);
                });

                // Every generation must carry a higher versionCode than the installed one,
                // or OEM installers refuse to replace it and users have to uninstall first (#17).
                int nextVersionCode = 120;
                try {
                    PackageInfo installed = getPackageManager().getPackageInfo(GAME, 0);
                    long installedCode = Build.VERSION.SDK_INT >= 28
                            ? installed.getLongVersionCode() : installed.versionCode;
                    if (installedCode >= Integer.MAX_VALUE) {
                        throw new IllegalStateException("Installed version exceeds the supported upgrade range");
                    }
                    nextVersionCode = Math.max(nextVersionCode, (int) installedCode + 1);
                } catch (android.content.pm.PackageManager.NameNotFoundException e) {
                    // Fresh install; the default identity is fine.
                }

                mod.callAttr(
                        "build_from_ipa",
                        donorCopy.getAbsolutePath(),
                        runtimeFile.getAbsolutePath(),
                        new File(getFilesDir(), "work").getAbsolutePath(),
                        unsignedApk.getAbsolutePath(),
                        cb, skipStartupSplash, text310, skipOpeningVideo, nextVersionCode
                );

                if (deleteDonorCopy) {
                    donorCopy.delete();
                }
                runOnUiThread(() -> {
                    progressBar.setProgress(960);
                    statusLabel.setText("Signing GoSRecomp.apk with your persistent local key…");
                });
                LocalApkSigner.sign(this, unsignedApk, signedApk);
                unsignedApk.delete();

                builtApkFile = signedApk;
                Log.i(TAG, "TEST_BUILD_DONE apk=" + signedApk.getAbsolutePath() + " bytes=" + signedApk.length());
                runOnUiThread(() -> {
                    progressBar.setProgress(1000);
                    statusLabel.setText("GoSRecomp.apk signed. Text mode: ES " +
                            (text310 ? "3.1" : "3.0") + ". Tap Step 3 to install.");
                });
            } catch (Throwable t) {
                Log.e(TAG, "TEST_BUILD_ERROR " + t.getMessage(), t);
                runOnUiThread(() -> statusLabel.setText("Build error: " + t.getMessage()));
            } finally {
                if (deleteDonorCopy && donorCopy != null) {
                    donorCopy.delete();
                }
                setBusy(false);
            }
        });
    }

    private File extractRuntimeAssetIfNeeded() throws Exception {
        File out = new File(getFilesDir(), "runtime/android-runtime.zip");
        out.getParentFile().mkdirs();
        // Re-extract once per build. An update may replace the runtime with one of identical size.
        runOnUiThread(() -> statusLabel.setText("Unpacking bundled Android runtime…"));
        File tmp = new File(out.getParentFile(), "android-runtime.zip.tmp");
        try (InputStream in = getAssets().open(RUNTIME_ASSET);
             FileOutputStream fos = new FileOutputStream(tmp)) {
            byte[] buf = new byte[1024 * 1024];
            int n;
            while ((n = in.read(buf)) > 0) {
                fos.write(buf, 0, n);
            }
        }
        java.nio.file.Files.move(tmp.toPath(), out.toPath(), java.nio.file.StandardCopyOption.ATOMIC_MOVE,
                java.nio.file.StandardCopyOption.REPLACE_EXISTING);
        return out;
    }

    private File copyUriToCache(Uri uri) throws Exception {
        runOnUiThread(() -> statusLabel.setText("Copying selected IPA into app cache…"));
        File dst = new File(getCacheDir(), "donor.ipa");
        try (InputStream in = getContentResolver().openInputStream(uri);
             FileOutputStream fos = new FileOutputStream(dst)) {
            if (in == null) throw new IllegalStateException("Cannot open selected IPA.");
            byte[] buf = new byte[1024 * 1024];
            int n;
            while ((n = in.read(buf)) > 0) {
                fos.write(buf, 0, n);
            }
        }
        return dst;
    }

    private static boolean isCurrentGame(PackageInfo info) {
        return info != null && GAME.equals(info.packageName) && versionCode(info) >= 120
                && "1.4.2-recompv20".equals(info.versionName);
    }

    private static long versionCode(PackageInfo info) {
        return Build.VERSION.SDK_INT >= 28 ? info.getLongVersionCode() : info.versionCode;
    }

    private static PackageInfo archiveInfo(PackageManager pm, String path) {
        PackageInfo info = pm.getPackageArchiveInfo(path, 0);
        if (info != null && info.applicationInfo != null) {
            info.applicationInfo.sourceDir = path;
            info.applicationInfo.publicSourceDir = path;
        }
        return info;
    }

    private static byte[] installedSigner(PackageManager pm) throws PackageManager.NameNotFoundException {
        if (Build.VERSION.SDK_INT >= 28) {
            PackageInfo installed = pm.getPackageInfo(GAME, PackageManager.GET_SIGNING_CERTIFICATES);
            SigningInfo signing = installed.signingInfo;
            if (signing == null) return null;
            Signature[] signatures = signing.getApkContentsSigners();
            if (signatures == null || signatures.length != 1) return null;
            return signatures[0].toByteArray();
        }
        PackageInfo installed = pm.getPackageInfo(GAME, PackageManager.GET_SIGNATURES);
        if (installed.signatures == null || installed.signatures.length != 1) return null;
        return installed.signatures[0].toByteArray();
    }

    private void installBuiltApk() {
        if (busy || builtApkFile == null) return;
        setBusy(true);
        statusLabel.setText("Checking the APK and your current installation…");
        executor.execute(() -> {
            try {
                PackageManager pm = getPackageManager();
                PackageInfo next = archiveInfo(pm, builtApkFile.getPath());
                if (!isCurrentGame(next)) throw new IllegalStateException("Rebuild the game with this builder first.");
                byte[] signer = LocalApkSigner.verify(this, builtApkFile);
                try {
                    byte[] installedSigner = installedSigner(pm);
                    if (installedSigner == null || !java.util.Arrays.equals(signer, installedSigner)) {
                        throw new IllegalStateException("This game uses another signing key. Use the original builder and device. Back up saves before switching. Do not uninstall.");
                    }
                    PackageInfo installed = pm.getPackageInfo(GAME, 0);
                    if (versionCode(installed) > versionCode(next))
                        throw new IllegalStateException("A newer game is installed. Downgrade stopped.");
                } catch (PackageManager.NameNotFoundException freshInstall) {
                    // No existing installation.
                }
                runOnUiThread(() -> { setBusy(false); requestInstall(); });
            } catch (Exception error) {
                runOnUiThread(() -> { setBusy(false); statusLabel.setText("Install stopped. " + error.getMessage()); });
            }
        });
    }

    private void requestInstall() {
        if (builtApkFile == null || !builtApkFile.isFile()) return;
        if (Build.VERSION.SDK_INT >= 26 && !getPackageManager().canRequestPackageInstalls()) {
            Intent perm = new Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                    Uri.parse("package:" + getPackageName()));
            startActivity(perm);
            statusLabel.setText("Allow unknown app installs for GoSRecomp Builder, then tap Step 3 again.");
            return;
        }
        Uri apkUri = FileProvider.getUriForFile(this, getPackageName() + ".fileprovider", builtApkFile);
        Intent intent = new Intent(Intent.ACTION_VIEW);
        intent.setDataAndType(apkUri, "application/vnd.android.package-archive");
        intent.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION | Intent.FLAG_ACTIVITY_NEW_TASK);
        startActivity(intent);
    }

    @Override
    protected void onDestroy() {
        super.onDestroy();
        executor.shutdownNow();
    }
}
