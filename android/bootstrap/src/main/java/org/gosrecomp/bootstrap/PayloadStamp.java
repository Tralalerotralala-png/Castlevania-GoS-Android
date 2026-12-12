package org.gosrecomp.bootstrap;

import java.io.BufferedInputStream;
import java.io.BufferedOutputStream;
import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardCopyOption;
import java.nio.file.StandardOpenOption;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.Objects;
import java.util.List;

/** Metadata-only cache for already verified payload files. */
final class PayloadStamp {
    private static final String STAMP = "gos-payload.stamp";
    private static final String NEXT = "gos-payload.next";

    private PayloadStamp() { }

    static final class Stamp {
        final long[] sizes;
        final long[] times;
        Stamp(long[] sizes, long[] times) { this.sizes = sizes; this.times = times; }
    }

    static Path path(Path internal) { return internal.resolve(STAMP); }

    static boolean previousIndex(Path internal, String indexId) {
        Path stamp = path(internal);
        if (!Files.isRegularFile(stamp, LinkOption.NOFOLLOW_LINKS)) return false;
        try (DataInputStream input = new DataInputStream(Files.newInputStream(stamp, LinkOption.NOFOLLOW_LINKS))) {
            long size = Files.size(stamp);
            String old = input.readUTF();
            return size >= 98 && (size - 66) % 16 == 0 && old.matches("[0-9a-f]{64}") && !old.equals(indexId);
        } catch (IOException unreadable) { return false; }
    }

    static Stamp read(Path internal, String indexId, List<AssetIndex.Entry> entries) {
        int count = entries.size();
        Path stamp = path(internal);
        try {
            BasicFileAttributes attrs = Files.readAttributes(stamp, BasicFileAttributes.class, LinkOption.NOFOLLOW_LINKS);
            if (!attrs.isRegularFile() || attrs.size() != 66L + count * 16L) return null;
            try (DataInputStream input = new DataInputStream(new BufferedInputStream(
                    Files.newInputStream(stamp, LinkOption.NOFOLLOW_LINKS)))) {
                if (!indexId.equals(input.readUTF())) return null;
                long[] sizes = new long[count], times = new long[count];
                for (int i = 0; i < count; i++) {
                    sizes[i] = input.readLong();
                    times[i] = input.readLong();
                    if (sizes[i] != entries.get(i).bytes) return null;
                }
                return input.read() == -1 ? new Stamp(sizes, times) : null;
            }
        } catch (IOException ignored) {
            return null;
        }
    }

    static boolean sameFile(BasicFileAttributes first, BasicFileAttributes second) {
        return second != null && first.size() == second.size()
                && first.lastModifiedTime().equals(second.lastModifiedTime())
                && Objects.equals(first.fileKey(), second.fileKey());
    }

    static void write(Path internal, String indexId, List<AssetIndex.Entry> entries, long[] times) throws IOException {
        Path next = internal.resolve(NEXT);
        try {
            try (DataOutputStream output = new DataOutputStream(new BufferedOutputStream(
                    Files.newOutputStream(next, StandardOpenOption.CREATE,
                            StandardOpenOption.TRUNCATE_EXISTING, StandardOpenOption.WRITE,
                            LinkOption.NOFOLLOW_LINKS)))) {
                output.writeUTF(indexId);
                for (int i = 0; i < times.length; i++) {
                    output.writeLong(entries.get(i).bytes);
                    output.writeLong(times[i]);
                }
            }
            try {
                Files.move(next, path(internal), StandardCopyOption.ATOMIC_MOVE,
                        StandardCopyOption.REPLACE_EXISTING);
            } catch (java.nio.file.AtomicMoveNotSupportedException unsupported) {
                Files.move(next, path(internal), StandardCopyOption.REPLACE_EXISTING);
            }
        } finally {
            Files.deleteIfExists(next);
        }
    }
}
