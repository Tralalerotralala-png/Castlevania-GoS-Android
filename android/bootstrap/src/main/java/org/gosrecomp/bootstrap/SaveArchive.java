package org.gosrecomp.bootstrap;

import java.io.*;
import java.nio.channels.FileChannel;
import java.nio.file.*;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;

/** Fixed-order, path-free save envelope shared with installer/gos_setup/saves.py. */
final class SaveArchive {
    static final String[] NAMES = {
        "gdUserSaveDataSystem.json", "title.json",
        "gdUserSaveData00.json", "gdUserSaveData00_backup.json",
        "gdUserSaveData01.json", "gdUserSaveData01_backup.json",
        "gdUserSaveData02.json", "gdUserSaveData02_backup.json",
        "gdUserSaveData03.json", "gdUserSaveData03_backup.json"
    };
    static final int LIMIT = 4 * 1024 * 1024;
    static final int TOTAL = 16 * 1024 * 1024;
    private static final long MAGIC = 0x474f535341564501L; // GOSSAVE + format 1
    private final byte[][] files = new byte[NAMES.length][];

    private static void require(boolean ok) throws IOException {
        if (!ok) throw new IOException("Incomplete, damaged or unsupported save backup.");
    }

    private static byte[] digest(byte[] input) {
        try { return MessageDigest.getInstance("SHA-256").digest(input); }
        catch (NoSuchAlgorithmException impossible) { throw new AssertionError(impossible); }
    }

    static SaveArchive snapshot(Path root) throws IOException {
        SaveArchive profile = new SaveArchive();
        int total = 0;
        try (DirectoryStream<Path> paths = Files.newDirectoryStream(root)) {
            for (Path path : paths) {
                String name = path.getFileName().toString();
                if (!name.startsWith("gdUserSaveData") && !name.equals("title.json")) continue;
                int i = Arrays.asList(NAMES).indexOf(name);
                require(i >= 0 && Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS));
                long size = Files.size(path);
                require(size > 0 && size <= LIMIT && total + size <= TOTAL);
                total += (int) size;
                profile.files[i] = new byte[(int) size];
                try (DataInputStream in = new DataInputStream(Files.newInputStream(path, LinkOption.NOFOLLOW_LINKS))) {
                    in.readFully(profile.files[i]);
                    require(in.read() == -1);
                }
            }
        }
        return profile;
    }

    String slots() {
        StringBuilder result = new StringBuilder();
        for (int i = 2; i < NAMES.length; i += 2) {
            if (files[i] != null) {
                if (result.length() > 0) result.append(", ");
                result.append(NAMES[i].substring("gdUserSaveData".length(), "gdUserSaveData".length()+2));
            }
        }
        return result.length() == 0 ? "none" : result.toString();
    }

    void checkPlayableSet() throws IOException {
        require(files[0] != null && files[1] != null && !"none".equals(slots()));
        for (int i = 2; i < files.length; i += 2) require(files[i+1] == null || files[i] != null);
    }

    byte[] encode() throws IOException {
        ByteArrayOutputStream bytes = new ByteArrayOutputStream();
        DataOutputStream out = new DataOutputStream(bytes);
        out.writeLong(MAGIC);
        for (byte[] data : files) {
            out.writeInt(data == null ? 0 : data.length);
            if (data != null) out.write(data);
        }
        out.write(digest(bytes.toByteArray()));
        return bytes.toByteArray();
    }

    static SaveArchive read(InputStream stream, boolean localRollback) throws IOException {
        if (stream == null) throw new IOException("Backup is unavailable.");
        DataInputStream in = new DataInputStream(new BufferedInputStream(stream));
        require(in.readLong() == MAGIC);
        SaveArchive profile = new SaveArchive();
        int total = 0;
        for (int i = 0; i < profile.files.length; i++) {
            int size = in.readInt();
            require(size >= 0 && size <= LIMIT && total + size <= TOTAL);
            total += size;
            if (size > 0) {
                profile.files[i] = new byte[size];
                in.readFully(profile.files[i]);
            }
        }
        byte[] hash = new byte[32];
        in.readFully(hash);
        byte[] canonical = profile.encode();
        require(in.read() == -1 && MessageDigest.isEqual(hash,
                Arrays.copyOfRange(canonical, canonical.length - 32, canonical.length)));
        if (!localRollback) profile.checkPlayableSet();
        return profile;
    }

    static SaveArchive readFile(Path path, boolean localRollback) throws IOException {
        try (InputStream stream = Files.newInputStream(path, LinkOption.NOFOLLOW_LINKS)) {
            return read(stream, localRollback);
        }
    }

    boolean same(SaveArchive other) { return Arrays.deepEquals(files, other.files); }

    // Short display label only. Import still verifies the full archive checksum.
    String backupId() throws IOException {
        byte[] hash = digest(encode());
        StringBuilder label = new StringBuilder(12);
        for (int i = 0; i < 6; i++) {
            label.append("0123456789ABCDEF".charAt((hash[i] & 255) >>> 4));
            label.append("0123456789ABCDEF".charAt(hash[i] & 15));
        }
        return label.toString();
    }

    private static void replace(Path target, byte[] data) throws IOException {
        Path temp = Files.createTempFile(target.getParent(), ".gos-save-", ".part");
        try {
            try (FileChannel file = FileChannel.open(temp, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)) {
                java.nio.ByteBuffer buffer = java.nio.ByteBuffer.wrap(data);
                while (buffer.hasRemaining()) file.write(buffer);
                file.force(true);
            }
            Files.move(temp, target, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } finally { Files.deleteIfExists(temp); }
    }

    private void apply(Path root) throws IOException {
        for (int i = 0; i < files.length; i++) {
            Path target = root.resolve(NAMES[i]);
            if (files[i] != null) replace(target, files[i]);
            else Files.deleteIfExists(target);
        }
        require(same(snapshot(root)));
    }

    // A pending journal is always the prior profile. Recover it before allowing gameplay.
    static synchronized void recover(Path root, Path internal) throws IOException {
        Path pending = internal.resolve("save-restore.pending");
        if (Files.notExists(pending)) return;
        readFile(pending, true).apply(root);
        Files.delete(pending);
    }

    synchronized static void restore(Path root, Path internal, SaveArchive before, SaveArchive after)
            throws IOException {
        recover(root, internal);
        require(before.same(snapshot(root)));
        Path pending = internal.resolve("save-restore.pending");
        Path undo = internal.resolve("save-undo.gosbak");
        replace(pending, before.encode());
        require(before.same(readFile(pending, true)));
        try {
            after.apply(root);
            Files.move(pending, undo, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
        } catch (IOException failure) {
            recover(root, internal);
            throw failure;
        }
    }
}
