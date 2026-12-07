package org.gosrecomp.bootstrap;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.security.DigestInputStream;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.regex.Pattern;

/** Bounded parser for the exact assets/gos-index.tsv format used by the packager. */
public final class AssetIndex {
    public static final int MAX_ENTRIES = 30000;
    public static final long MAX_FILE_BYTES = 2L * 1024 * 1024 * 1024;
    public static final long MAX_TOTAL_BYTES = 8L * 1024 * 1024 * 1024;
    private static final int MAX_LINE_BYTES = 700;
    private static final Pattern HASH = Pattern.compile("[0-9a-f]{64}");
    private static final Pattern SIZE = Pattern.compile("(?:0|[1-9][0-9]{0,10})");
    private static final Pattern ASSET_PATH = Pattern.compile("(?:ab|Movie)/[A-Za-z0-9_. /-]+");

    public static final class Entry {
        public final String path;
        public final String sha256;
        public final long bytes;

        private Entry(String path, long bytes, String sha256) {
            this.path = path;
            this.bytes = bytes;
            this.sha256 = sha256;
        }

        public boolean isGameImage() { return "UnityFramework".equals(path); }
    }

    public final List<Entry> entries;
    public final long totalBytes;
    /** SHA-256 of the exact index bytes, used to invalidate payload stamps. */
    public final String id;

    private AssetIndex(List<Entry> entries, long totalBytes, String id) {
        this.entries = Collections.unmodifiableList(entries);
        this.totalBytes = totalBytes;
        this.id = id;
    }

    /** Requires one internal game image and a nonempty external asset set. */
    public static AssetIndex read(InputStream input) throws IOException {
        if (input == null) throw new IOException("Missing game file index.");
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            try (InputStream in = new BufferedInputStream(new DigestInputStream(input, digest))) {
            String first = line(in);
            if (first == null || !first.matches("[1-9][0-9]{0,4}")) {
                throw new IOException("Invalid game file count.");
            }
            int expected = Integer.parseInt(first);
            if (expected < 2 || expected > MAX_ENTRIES) throw new IOException("Unsupported game file count.");
            List<Entry> entries = new ArrayList<Entry>(expected);
            Set<String> names = new HashSet<String>();
            long total = 0;
            int images = 0;
            String row;
            while ((row = line(in)) != null) {
                if (entries.size() == expected) throw new IOException("Extra game file index row.");
                String[] fields = row.split("\t", -1);
                if (fields.length != 3 || !HASH.matcher(fields[0]).matches()
                        || !SIZE.matcher(fields[1]).matches() || !validPath(fields[2])) {
                    throw new IOException("Invalid game file index row.");
                }
                String key = fields[2].toLowerCase(Locale.ROOT);
                if (!names.add(key)) throw new IOException("Duplicate game file path.");
                long bytes = Long.parseLong(fields[1]);
                if (bytes > MAX_FILE_BYTES || bytes > MAX_TOTAL_BYTES - total) {
                    throw new IOException("Game file size limit exceeded.");
                }
                if ("UnityFramework".equals(fields[2])) {
                    if (bytes == 0) throw new IOException("Empty game image.");
                    images++;
                }
                total += bytes;
                entries.add(new Entry(fields[2], bytes, fields[0]));
            }
            if (entries.size() != expected || images != 1) throw new IOException("Incomplete game file index.");
            for (String name : names) {
                for (int cut = name.indexOf('/'); cut >= 0; cut = name.indexOf('/', cut + 1)) {
                    if (names.contains(name.substring(0, cut))) throw new IOException("File/directory path collision.");
                }
            }
                return new AssetIndex(entries, total, hex(digest.digest()));
            }
        } catch (NoSuchAlgorithmException impossible) {
            throw new IOException("SHA-256 is unavailable.", impossible);
        }
    }

    private static String hex(byte[] bytes) {
        char[] result = new char[bytes.length * 2];
        char[] digits = "0123456789abcdef".toCharArray();
        for (int i = 0; i < bytes.length; i++) {
            result[i * 2] = digits[(bytes[i] & 255) >>> 4];
            result[i * 2 + 1] = digits[bytes[i] & 15];
        }
        return new String(result);
    }

    public static boolean validPath(String path) {
        if ("UnityFramework".equals(path)) return true;
        if (path == null || path.length() > 512 || !ASSET_PATH.matcher(path).matches()) return false;
        for (String part : path.split("/", -1)) {
            if (part.length() == 0 || part.equals(".") || part.equals("..")
                    || part.endsWith(".") || part.endsWith(" ") || part.toLowerCase(Locale.ROOT).startsWith(".gos-")) return false;
        }
        return true;
    }

    private static String line(InputStream in) throws IOException {
        ByteArrayOutputStream buffer = new ByteArrayOutputStream(128);
        int value;
        boolean any = false;
        while ((value = in.read()) != -1) {
            any = true;
            if (value == '\n') break;
            if (value > 127 || value == 0) throw new IOException("Game file index must be ASCII.");
            if (buffer.size() == MAX_LINE_BYTES) throw new IOException("Game file index line is too long.");
            buffer.write(value);
        }
        if (!any) return null;
        byte[] bytes = buffer.toByteArray();
        int length = bytes.length;
        if (length > 0 && bytes[length - 1] == '\r') length--;
        for (int i = 0; i < length; i++) if (bytes[i] == '\r') throw new IOException("Invalid line ending.");
        return new String(bytes, 0, length, StandardCharsets.US_ASCII);
    }
}
