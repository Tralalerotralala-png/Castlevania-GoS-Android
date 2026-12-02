package org.gosrecomp.bootstrap;

import java.io.Closeable;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.util.Enumeration;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

/** Reads only the installed base APK, whose signature Android checked on install. */
public final class ApkPayloadSource implements AssetBootstrap.Source, Closeable {
    public static final String INDEX = "assets/gos-index.tsv";
    public static final String PREFIX = "assets/gos-payload/";
    private final ZipFile apk;
    private final Map<String, ZipEntry> payload = new HashMap<String, ZipEntry>();
    public final AssetIndex index;

    public ApkPayloadSource(File baseApk) throws IOException {
        apk = new ZipFile(baseApk);
        try {
            ZipEntry indexEntry = null;
            Set<String> seen = new HashSet<String>();
            int count = 0;
            Enumeration<? extends ZipEntry> entries = apk.entries();
            while (entries.hasMoreElements()) {
                if (++count > 100000) throw new IOException("APK entry limit exceeded.");
                ZipEntry entry = entries.nextElement();
                String name = entry.getName();
                String lower = name.toLowerCase(Locale.ROOT);
                boolean relevant = lower.equals(INDEX) || lower.startsWith(PREFIX);
                if (!relevant) continue;
                if (!seen.add(lower)) throw new IOException("Duplicate packaged game file.");
                if (name.equals(INDEX)) {
                    if (entry.isDirectory() || entry.getSize() < 1 || entry.getSize() > 21L * 1024 * 1024) {
                        throw new IOException("Invalid packaged game index.");
                    }
                    indexEntry = entry;
                } else if (name.startsWith(PREFIX)) {
                    String relative = name.substring(PREFIX.length());
                    if (entry.isDirectory()) {
                        if (relative.length() != 0 && !AssetIndex.validPath(relative.substring(0, relative.length() - 1))) {
                            // ab/ and Movie/ themselves are permitted directory records.
                            if (!relative.equals("ab/") && !relative.equals("Movie/")) throw new IOException("Invalid payload directory.");
                        }
                        continue;
                    }
                    if (!AssetIndex.validPath(relative)) throw new IOException("Invalid packaged game path.");
                    payload.put(relative, entry);
                } else {
                    throw new IOException("Noncanonical packaged game path.");
                }
            }
            if (indexEntry == null) throw new IOException("This APK has no packaged game data.");
            index = AssetIndex.read(apk.getInputStream(indexEntry));
            if (payload.size() != index.entries.size()) throw new IOException("Packaged game file count differs.");
            for (AssetIndex.Entry entry : index.entries) {
                ZipEntry packaged = payload.get(entry.path);
                if (packaged == null || packaged.getSize() != entry.bytes) throw new IOException("Packaged game file is missing or has the wrong size.");
            }
        } catch (IOException | RuntimeException failure) {
            try { apk.close(); } catch (IOException closeFailure) { failure.addSuppressed(closeFailure); }
            throw failure;
        }
    }

    @Override public InputStream open(String name) throws IOException {
        ZipEntry entry = payload.get(name);
        if (entry == null) throw new IOException("Packaged game file is missing.");
        return apk.getInputStream(entry);
    }

    @Override public void close() throws IOException { apk.close(); }
}
