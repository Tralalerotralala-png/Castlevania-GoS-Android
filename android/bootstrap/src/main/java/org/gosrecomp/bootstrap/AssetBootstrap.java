package org.gosrecomp.bootstrap;

import java.io.IOException;
import java.io.InputStream;
import java.io.InterruptedIOException;
import java.io.OutputStream;
import java.nio.channels.Channels;
import java.nio.channels.FileChannel;
import java.nio.file.FileAlreadyExistsException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.nio.file.StandardCopyOption;
import java.nio.file.attribute.BasicFileAttributes;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.concurrent.atomic.AtomicReference;

/** Streaming importer. Invoke while holding BootstrapGate's lock. */
public final class AssetBootstrap {
    public interface Source { InputStream open(String path) throws IOException; }
    public interface Cancellation { boolean isCancelled(); }
    public interface Progress { void changed(String phase, int completed, int total); }
    interface Space {
        long available(Path path) throws IOException;
        boolean same(Path first, Path second) throws IOException;
    }
    public static final Cancellation NEVER_CANCELLED = () -> false;
    public static final Progress NO_PROGRESS = (phase, completed, total) -> { };
    private static final long STORAGE_RESERVE = 16L * 1024 * 1024;
    // A larger shared buffer reduces read/write syscalls during first-launch
    // preparation without increasing per-file memory use.
    private static final int HASH_BUFFER_SIZE = 1024 * 1024;

    public static final class ExistingDataException extends IOException {
        ExistingDataException() { super("Existing game files belong to a different build. Your files were preserved."); }
    }
    public static final class StorageException extends IOException {
        StorageException() { super("There is not enough free storage to prepare this game."); }
    }
    public static final class Result {
        public final int files, copied, reused;
        public int hashed;
        public final long bytesCopied;
        Result(int files, int copied, long bytesCopied, int hashed) {
            this.files = files;
            this.copied = copied;
            this.reused = files - copied;
            this.bytesCopied = bytesCopied;
            this.hashed = hashed;
        }
    }

    private static final Space REAL_SPACE = new Space() {
        @Override public long available(Path root) throws IOException {
            // Android's Files.getFileStore() always throws SecurityException.
            return root.toFile().getUsableSpace();
        }
        @Override public boolean same(Path first, Path second) {
            // Emulated external storage may share internal storage even across mount IDs.
            // Conservatively budget both writes together when both roots need data.
            return true;
        }
    };

    public static Result install(Path internalDirectory, Path externalCache, AssetIndex index,
            Source source, Cancellation cancellation, Progress progress) throws IOException {
        return install(internalDirectory, externalCache, index, source, cancellation, progress, REAL_SPACE);
    }

    static Result install(Path internalDirectory, Path externalCache, AssetIndex index,
            Source source, Cancellation cancellation, Progress progress, Space space) throws IOException {
        if (source == null || index == null || cancellation == null || progress == null || space == null) {
            throw new IOException("Missing asset preparation configuration.");
        }
        Path internal = root(internalDirectory), external = root(externalCache);
        if (internal.equals(external) || internal.startsWith(external) || external.startsWith(internal)) {
            throw new IOException("Game storage roots must be separate.");
        }
        // Confined to this preparation call: reuse scratch space across thousands of files.
        byte[] hashBuffer = new byte[HASH_BUFFER_SIZE];
        List<Integer> missing = new ArrayList<Integer>();
        long internalBytes = 0, externalBytes = 0;
        int checked = 0;
        int hashed = 0;
        PayloadStamp.Stamp prior = PayloadStamp.read(internal, index.id, index.entries);
        boolean upgrade = prior == null && PayloadStamp.previousIndex(internal, index.id);
        BasicFileAttributes[] replacing = new BasicFileAttributes[index.entries.size()];
        long[] times = new long[index.entries.size()];
        // Complete existing-file verification before writing any new game file.
        for (int i = 0; i < index.entries.size(); i++) {
            AssetIndex.Entry entry = index.entries.get(i);
            checkCancelled(cancellation);
            Path target = target(internal, external, entry);
            BasicFileAttributes before;
            try {
                before = Files.readAttributes(target, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            } catch (java.nio.file.NoSuchFileException absent) {
                before = null;
            }
            if (before != null) {
                boolean trusted = prior != null && before.isRegularFile() && before.size() == prior.sizes[i]
                        && before.lastModifiedTime().toMillis() == prior.times[i];
                if (trusted) {
                    BasicFileAttributes after = Files.readAttributes(target, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
                    if (!PayloadStamp.sameFile(before, after)) trusted = false;
                    else times[i] = after.lastModifiedTime().toMillis();
                }
                if (!trusted) {
                    BasicFileAttributes after;
                    try {
                        after = verifyStable(target, entry, cancellation, hashBuffer, before);
                    } catch (ExistingDataException mismatch) {
                        // Only a previously prepared, different index may update the managed cache.
                        // Never migrate the executable, saves, links or unindexed files.
                        if (!upgrade || entry.isGameImage() || !before.isRegularFile()) throw mismatch;
                        replacing[i] = before;
                        missing.add(i);
                        externalBytes += entry.bytes;
                        progress.changed("checking", ++checked, index.entries.size());
                        continue;
                    }
                    times[i] = after.lastModifiedTime().toMillis();
                    hashed++;
                }
            } else {
                missing.add(i);
                if (entry.isGameImage()) internalBytes += entry.bytes;
                else externalBytes += entry.bytes;
            }
            progress.changed("checking", ++checked, index.entries.size());
        }
        if (!missing.isEmpty()) {
            // Only reserved staging names are cleaned; asset and save files are never removed.
            for (int i : missing) {
                AssetIndex.Entry entry = index.entries.get(i);
                checkCancelled(cancellation);
                Path target = target(internal, external, entry);
                Path stage = temporary(internal, external, entry);
                if (Files.exists(stage, LinkOption.NOFOLLOW_LINKS)) {
                    if (!Files.isRegularFile(stage, LinkOption.NOFOLLOW_LINKS)) throw new IOException("Unsafe interrupted import file.");
                    Files.delete(stage);
                }
            }
            if (internalBytes > 0 && externalBytes > 0 && space.same(internal, external)) {
                long available = Math.min(space.available(internal), space.available(external));
                if (available < internalBytes + externalBytes + STORAGE_RESERVE) throw new StorageException();
            } else if ((internalBytes > 0 && space.available(internal) < internalBytes + STORAGE_RESERVE)
                    || (externalBytes > 0 && space.available(external) < externalBytes + STORAGE_RESERVE)) {
                throw new StorageException();
            }
        }
        // A ZipFile supports independent streams. Custom sources and upgrades
        // retain their original serial ordering. No task outlives the APK lock.
        int workers = source instanceof ApkPayloadSource && !upgrade && missing.size() >= 64
                ? Math.min(4, Runtime.getRuntime().availableProcessors()) : 1;
        CopyProgress totals = new CopyProgress(progress, missing.size());
        if (workers == 1) {
            for (int i : missing) {
                boolean copied = copyOne(internal, external, index, source, cancellation,
                        hashBuffer, replacing, times, i);
                totals.complete(copied, index.entries.get(i).bytes);
            }
        } else {
            List<List<Integer>> parts = new ArrayList<>();
            for (int w = 0; w < workers; w++) parts.add(new ArrayList<>());
            for (int i : missing) {
                // Identical content shares a staging name in a directory.
                int key = index.entries.get(i).sha256.hashCode() & Integer.MAX_VALUE;
                parts.get(key % workers).add(i);
            }
            AtomicReference<Throwable> failure = new AtomicReference<>();
            Cancellation stop = () -> failure.get() != null || cancellation.isCancelled();
            List<Thread> threads = new ArrayList<>();
            try {
                for (List<Integer> part : parts) {
                    Thread thread = new Thread(() -> {
                        try {
                            byte[] buffer = new byte[HASH_BUFFER_SIZE];
                            for (int i : part) {
                                boolean copied = copyOne(internal, external, index, source, stop,
                                        buffer, replacing, times, i);
                                totals.complete(copied, index.entries.get(i).bytes);
                            }
                        } catch (Throwable t) {
                            failure.compareAndSet(null, t);
                        }
                    }, "gos-payload-copy");
                    threads.add(thread);
                    thread.start();
                }
            } finally {
                boolean interrupted = false;
                for (Thread thread : threads) {
                    while (thread.isAlive()) {
                        try { thread.join(); }
                        catch (InterruptedException e) {
                            interrupted = true;
                            failure.compareAndSet(null, new InterruptedIOException("Game preparation was cancelled."));
                        }
                    }
                }
                if (interrupted) Thread.currentThread().interrupt();
            }
            Throwable t = failure.get();
            if (t instanceof IOException) throw (IOException) t;
            if (t instanceof RuntimeException) throw (RuntimeException) t;
            if (t instanceof Error) throw (Error) t;
            if (t != null) throw new IOException(t);
        }
        checkCancelled(cancellation);
        if (prior == null || !Arrays.equals(prior.times, times)) {
            try { PayloadStamp.write(internal, index.id, index.entries, times); }
            catch (IOException ignored) { /* cache failure must not block a verified install */ }
        }
        return new Result(index.entries.size(), totals.written, totals.bytesWritten, hashed);
    }

    private static final class CopyProgress {
        final Progress progress;
        final int total;
        int processed, written;
        long bytesWritten;
        CopyProgress(Progress progress, int total) { this.progress = progress; this.total = total; }
        synchronized void complete(boolean copied, long bytes) {
            if (copied) { written++; bytesWritten += bytes; }
            progress.changed("preparing", ++processed, total);
        }
    }

    private static boolean copyOne(Path internal, Path external, AssetIndex index, Source source,
            Cancellation cancellation, byte[] hashBuffer, BasicFileAttributes[] replacing,
            long[] times, int i) throws IOException {
        AssetIndex.Entry entry = index.entries.get(i);
        checkCancelled(cancellation);
        Path target = target(internal, external, entry);
        if (!Files.isDirectory(target.getParent(), LinkOption.NOFOLLOW_LINKS)) Files.createDirectories(target.getParent());
        Path stage = temporary(internal, external, entry);
        // CREATE_NEW prevents following or truncating an unexpected staging path.
        FileChannel opened = FileChannel.open(stage, StandardOpenOption.CREATE_NEW,
                StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS);
        boolean copied = false;
        try {
            try (FileChannel channel = opened;
                    InputStream input = source.open(entry.path)) {
                OutputStream output = Channels.newOutputStream(channel);
                if (input == null || !hash(input, output, entry.bytes, cancellation, hashBuffer).equals(entry.sha256)) {
                    throw new IOException("Packaged game data is damaged.");
                }
                output.flush();
                channel.force(true);
            }
            checkCancelled(cancellation);
            // hash(...) authenticated the source bytes while writing the
            // newly-created, digest-named staging file. Re-hashing that
            // private staging file here only doubled first-launch I/O;
            // the destination is still fully verified after the move.
            if (!Files.isRegularFile(stage, LinkOption.NOFOLLOW_LINKS)
                    || Files.size(stage) != entry.bytes) {
                throw new IOException("Packaged game data was truncated while staging.");
            }
            // Re-check parents before committing. Files.move handles the leaf
            // without replacing it, unless the upgrade identity is unchanged.
            checkAncestors(target.getParent());
            if (replacing[i] != null) {
                BasicFileAttributes now = Files.readAttributes(target, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
                if (!now.isRegularFile() || !PayloadStamp.sameFile(replacing[i], now)) throw new ExistingDataException();
                Files.move(stage, target, StandardCopyOption.ATOMIC_MOVE, StandardCopyOption.REPLACE_EXISTING);
                copied = true;
            } else try {
                // Never overwrite a file that appeared after the missing-file preflight.
                Files.move(stage, target);
                copied = true;
            } catch (FileAlreadyExistsException alreadyCreated) {
                // Validate the winning file below.
            }
            verify(target, entry, cancellation, hashBuffer);
            BasicFileAttributes attrs = Files.readAttributes(target, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            times[i] = attrs.lastModifiedTime().toMillis();
            return copied;
        } finally {
            if (!copied) Files.deleteIfExists(stage);
        }
    }

    static Path root(Path requested) throws IOException {
        if (requested == null) throw new IOException("Game storage is unavailable.");
        Path root = requested.toAbsolutePath().normalize();
        checkAncestors(root);
        Files.createDirectories(root);
        if (!Files.isDirectory(root, LinkOption.NOFOLLOW_LINKS)) throw new IOException("Invalid game storage directory.");
        return root;
    }

    static void checkAncestors(Path path) throws IOException {
        for (Path ancestor = path; ancestor != null; ancestor = ancestor.getParent()) {
            BasicFileAttributes attrs;
            try {
                attrs = Files.readAttributes(ancestor, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            } catch (java.nio.file.NoSuchFileException absent) {
                continue;
            }
            if (attrs.isSymbolicLink()) throw new IOException("Symbolic links are not allowed in game storage.");
            if (!ancestor.equals(path) && !attrs.isDirectory()) throw new IOException("Game storage parent is not a directory.");
        }
    }

    private static Path target(Path internal, Path external, AssetIndex.Entry entry) throws IOException {
        if (!AssetIndex.validPath(entry.path)) throw new IOException("Invalid game asset path.");
        Path base = entry.isGameImage() ? internal : external;
        Path target = base.resolve(entry.path).normalize();
        if (!target.startsWith(base) || target.equals(base)) throw new IOException("Game asset path escapes storage.");
        checkAncestors(target);
        return target;
    }

    private static Path temporary(Path internal, Path external, AssetIndex.Entry entry) {
        // On emulated storage a negative lookup can scan the entire directory.
        // Keep scratch files in the small cache root, on the same filesystem.
        return (entry.isGameImage() ? internal : external).resolve(".gos-import-" + entry.sha256 + ".part");
    }

    private static void verify(Path path, AssetIndex.Entry entry, Cancellation cancellation, byte[] hashBuffer) throws IOException {
        if (!Files.isRegularFile(path, LinkOption.NOFOLLOW_LINKS) || Files.size(path) != entry.bytes) throw new ExistingDataException();
        try (InputStream input = Files.newInputStream(path, LinkOption.NOFOLLOW_LINKS)) {
            if (!hash(input, null, entry.bytes, cancellation, hashBuffer).equals(entry.sha256)) throw new ExistingDataException();
        }
    }

    private static BasicFileAttributes verifyStable(Path path, AssetIndex.Entry entry,
            Cancellation cancellation, byte[] hashBuffer, BasicFileAttributes before) throws IOException {
        verify(path, entry, cancellation, hashBuffer);
        BasicFileAttributes after = Files.readAttributes(path, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
        if (!PayloadStamp.sameFile(before, after)) throw new ExistingDataException();
        return after;
    }

    static String hash(InputStream input, OutputStream output, long expected, Cancellation cancellation) throws IOException {
        return hash(input, output, expected, cancellation, new byte[HASH_BUFFER_SIZE]);
    }

    private static String hash(InputStream input, OutputStream output, long expected, Cancellation cancellation, byte[] buffer) throws IOException {
        try {
            MessageDigest digest = MessageDigest.getInstance("SHA-256");
            long count = 0;
            int bytes;
            while (true) {
                checkCancelled(cancellation);
                bytes = input.read(buffer);
                if (bytes == -1) break;
                if (bytes == 0) continue;
                if (bytes > expected - count) throw new IOException("Packaged game data exceeds its declared size.");
                count += bytes;
                digest.update(buffer, 0, bytes);
                if (output != null) output.write(buffer, 0, bytes);
            }
            if (count != expected) throw new IOException("Packaged game data is truncated.");
            byte[] hash = digest.digest();
            char[] result = new char[hash.length * 2];
            char[] digits = "0123456789abcdef".toCharArray();
            for (int i = 0; i < hash.length; i++) {
                result[2 * i] = digits[(hash[i] & 255) >>> 4];
                result[2 * i + 1] = digits[hash[i] & 15];
            }
            return new String(result);
        } catch (NoSuchAlgorithmException impossible) { throw new IOException("SHA-256 is unavailable.", impossible); }
    }

    static void checkCancelled(Cancellation cancellation) throws InterruptedIOException {
        if (cancellation.isCancelled() || Thread.currentThread().isInterrupted()) throw new InterruptedIOException("Game preparation was cancelled.");
    }

    private AssetBootstrap() { }
}
