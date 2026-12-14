package org.gosrecomp.builder;

import android.app.Activity;
import android.content.Intent;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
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

    @Override
    protected void onDestroy() {
        super.onDestroy();
        if (executor != null) {
            executor.shutdownNow();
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

        progressBar = new ProgressBar(this, null, android.R.attr.progressBarStyleHorizontal);
        progressBar.setMax(1000);
        progressBar.setProgress(0);
        LinearLayout.LayoutParams pbLp = new LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT, dp(18)
        );
        pbLp.setMargins(0, dp(16), 0, dp(8));
        progressBar.setLayoutParams(pbLp);
    }

    private Button makeButton(String text, int bgCol, int textCol) {
        Button b = new Button(this);
        b.setText(text);
        b.setTextColor(textCol);
        GradientDrawable d = new GradientDrawable();
        d.setColor(bgCol);
        d.setCornerRadius(dp(6));
        b.setBackground(d);
        b.setPadding(dp(12), dp(12), dp(12), dp(12));
        return b;
    }

    private int dp(int val) {
        return (int) (val * getResources().getDisplayMetrics().density);
    }

    private void pickIpa() {
        if (busy) return;
        Intent intent = new Intent(Intent.ACTION_GET_CONTENT);
        intent.setType("application/octet-stream");
        startActivityForResult(Intent.createChooser(intent, "Select iOS 1.4.2 .ipa"), REQ_PICK_IPA);
    }

    private void checkBuiltApk() {
        builtApkFile = new File(getExternalFilesDir(null), "GoSRecomp.apk");
    }

    private void runStartupSelfCheck() {
        executor.execute(() -> {
            try {
                LocalApkSigner.selfTest(this);
            } catch (Exception e) {
                Log.w(TAG, "Startup self test note: " + e.getMessage());
            }
        });
    }

    private void runBuildPipeline(File ipaFile) {
        // Build pipeline implementation
    }
}
