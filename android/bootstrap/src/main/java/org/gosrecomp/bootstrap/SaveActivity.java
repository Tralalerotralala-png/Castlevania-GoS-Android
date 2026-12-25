package org.gosrecomp.bootstrap;

import android.app.Activity;
import android.app.AlertDialog;
import android.content.Intent;
import android.net.Uri;
import android.os.Bundle;
import android.widget.*;
import java.io.*;
import java.nio.file.*;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;

/** The game owns its files. An external caller may open this screen, never authorize a write. */
public final class SaveActivity extends Activity {
    private static final int EXPORT = 1, IMPORT = 2;
    private static final ExecutorService WORK = Executors.newSingleThreadExecutor();
    static boolean open;
    static volatile boolean writing;
    private boolean owner, busy;
    private TextView status;
    private Path root, internal;
    private interface Task { void run() throws Exception; }

    @Override public void onCreate(Bundle state) {
        super.onCreate(state);
        if (open || writing || BootstrapActivity.gameActive()) {
            Toast.makeText(this, "Close the game fully before managing saves.", Toast.LENGTH_LONG).show();
            finish();
            return;
        }
        File external = getExternalFilesDir(null);
        if (external == null) { finish(); return; }
        owner = open = true;
        root = external.toPath();
        internal = getFilesDir().toPath();
        ScrollView scroll = new ScrollView(this);
        LinearLayout panel = new LinearLayout(this);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setPadding(32, 24, 32, 24);
        scroll.addView(panel);
        status = new TextView(this);
        status.setTextSize(18);
        panel.addView(status);
        button(panel, "Back up saves", () -> pick(EXPORT));
        button(panel, "Restore from file", () -> pick(IMPORT));
        button(panel, "Review Windows backup", () -> work(() -> preview(
                SaveArchive.readFile(root.resolve("gos-incoming.gosbak"), false))));
        button(panel, "Undo last restore", () -> work(() -> preview(
                SaveArchive.readFile(internal.resolve("save-undo.gosbak"), true))));
        button(panel, "Close", this::finish);
        setContentView(scroll);
        work(() -> show("Save manager  •  Slot IDs: " + SaveArchive.snapshot(root).slots()));
    }

    private void button(LinearLayout panel, String title, Runnable action) {
        Button button = new Button(this);
        button.setText(title);
        button.setAllCaps(false);
        button.setFilterTouchesWhenObscured(true);
        button.setOnClickListener(view -> { if (!busy) action.run(); });
        panel.addView(button);
    }

    private void show(String message) { runOnUiThread(() -> status.setText(message)); }

    private void work(Task task) {
        busy = true;
        status.setText("Checking saves…");
        WORK.execute(() -> {
            try {
                SaveArchive.recover(root, internal);
                task.run();
            } catch (NoSuchFileException missing) {
                show("No backup found here. Choose a file or send a backup from Windows first.");
            } catch (Exception failure) {
                show("Could not verify or complete the operation. Check the backup and available storage, then retry.");
            } finally {
                writing = false;
                runOnUiThread(() -> busy = false);
            }
        });
    }

    private void pick(int request) {
        Intent intent = new Intent(request == EXPORT ? Intent.ACTION_CREATE_DOCUMENT : Intent.ACTION_OPEN_DOCUMENT);
        intent.addCategory(Intent.CATEGORY_OPENABLE);
        intent.setType(request == EXPORT ? "application/octet-stream" : "*/*");
        if (request == EXPORT) intent.putExtra(Intent.EXTRA_TITLE, "GoS-saves.gosbak");
        try { startActivityForResult(intent, request); }
        catch (android.content.ActivityNotFoundException e) { show("No file picker available. Use the Windows builder."); }
    }

    @Override protected void onActivityResult(int request, int result, Intent data) {
        super.onActivityResult(request, result, data);
        if (result != RESULT_OK || data == null || data.getData() == null) return;
        Uri uri = data.getData();
        if (!"content".equals(uri.getScheme())) { show("Choose a document from the file picker."); return; }
        if (request == IMPORT) work(() -> {
            try (InputStream in = getContentResolver().openInputStream(uri)) {
                preview(SaveArchive.read(in, false));
            }
        });
        if (request == EXPORT) work(() -> {
            SaveArchive snapshot = SaveArchive.snapshot(root);
            snapshot.checkPlayableSet();
            try (OutputStream out = getContentResolver().openOutputStream(uri, "wt")) {
                if (out == null) throw new IOException();
                out.write(snapshot.encode());
            }
            try (InputStream in = getContentResolver().openInputStream(uri)) {
                if (!snapshot.same(SaveArchive.read(in, false))) throw new IOException();
            }
            show("Backup verified. ID " + snapshot.backupId() + "  •  Slot IDs: " + snapshot.slots());
        });
    }

    private void preview(SaveArchive incoming) throws IOException {
        SaveArchive before = SaveArchive.snapshot(root);
        String currentId = before.backupId();
        String backupId = incoming.backupId();
        runOnUiThread(() -> {
            if (isFinishing() || isDestroyed()) return;
            status.setText("Backup verified. No changes yet.");
            AlertDialog dialog = new AlertDialog.Builder(this)
                    .setTitle("Replace all saves?")
                    .setMessage("Current slot IDs: " + before.slots() + "  •  ID " + currentId
                            + "\nBackup slot IDs: " + incoming.slots() + "  •  ID " + backupId
                            + (before.same(incoming) ? "\nThis backup matches your current saves." : "")
                            + "\nAll slots and saved game settings will be replaced. Only restore your own trusted backup. You can undo the last restore.")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Replace saves", (d, which) -> {
                        writing = true;
                        work(() -> {
                            SaveArchive.restore(root, internal, before, incoming);
                            show("Restore verified. ID " + backupId + "  •  Slot IDs: " + incoming.slots());
                        });
                    }).show();
            dialog.getButton(AlertDialog.BUTTON_POSITIVE).setFilterTouchesWhenObscured(true);
        });
    }

    @Override protected void onDestroy() {
        if (owner) open = false;
        super.onDestroy();
    }
}
