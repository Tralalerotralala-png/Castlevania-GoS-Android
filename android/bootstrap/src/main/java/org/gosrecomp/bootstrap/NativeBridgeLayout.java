package org.gosrecomp.bootstrap;

import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import java.io.BufferedReader;
import java.io.File;
import java.io.FileReader;
import java.io.IOException;
import java.io.FileDescriptor;

/** Keep large translated library mappings away from the emulator's low ARM code window. */
final class NativeBridgeLayout {
    // Linux x86_64 UAPI. Android 9 omits MAP_ANONYMOUS from OsConstants.
    static final int ANONYMOUS = 0x20;
    private static final long MIB = 1L << 20;
    private static final long WINDOW = 1L << 32;
    private static final long LOW_CODE = 256 * MIB;
    private static boolean observing;
    private static long held;
    private static long length;

    private NativeBridgeLayout() { }

    static boolean overlaps(long start, long bytes) {
        // A high mapping can alias low ARM instructions when a translated
        // return drops its upper word. A genuine low mapping isn't an alias.
        if (start < WINDOW || bytes <= 0) return false;
        long low = start & (WINDOW - 1);
        return low < LOW_CODE || bytes > WINDOW - low;
    }

    static long probeSize(long fileBytes) {
        if (fileBytes < 256 * MIB || fileBytes > 768 * MIB) return 0;
        // Include zero-filled data, linker alignment and a small placement margin.
        return (fileBytes + 24 * MIB - 1) & ~(16 * MIB - 1);
    }

    static void prepare(String nativeDir) {
        if (nativeDir == null || !nativeDir.endsWith("/arm64")) return;
        try {
            if (!"x86_64".equals(Os.uname().machine)) return;
            long size = probeSize(new File(nativeDir, "libil2cpp.so").length());
            if (size == 0) return;
            observing = true;
            boolean kept = reserve(size);
            GameRuntimePolicy.stage(kept ? "bridge_layout_reserved" : "bridge_layout_clear");
        } catch (ErrnoException | RuntimeException unavailable) {
            GameRuntimePolicy.stage("bridge_layout_unavailable");
        }
    }

    static synchronized boolean reserve(long size) throws ErrnoException {
        if (held != 0) return true;
        // An anonymous, inaccessible range uses virtual space only. Never fix
        // an address, replace an existing mapping or change code permissions.
        long candidate = Os.mmap(0, size, 0 /* PROT_NONE */,
                ANONYMOUS | OsConstants.MAP_PRIVATE, new FileDescriptor(), 0);
        if (!overlaps(candidate, size)) {
            Os.munmap(candidate, size);
            return false;
        }
        held = candidate;
        length = size;
        return true;
    }

    static void loaded() {
        if (!observing) return;
        observing = false;
        release();
        // Record the outcome, never a process address or installation path.
        try (BufferedReader reader = new BufferedReader(new FileReader("/proc/self/maps"))) {
            String line;
            while ((line = reader.readLine()) != null) {
                if (!line.endsWith("/libil2cpp.so") || !line.contains(" r-x")) continue;
                int dash = line.indexOf('-');
                long start = Long.parseLong(line.substring(0, dash), 16);
                long end = Long.parseLong(line.substring(dash + 1, line.indexOf(' ')), 16);
                GameRuntimePolicy.stage(overlaps(start, end - start)
                        ? "bridge_runtime_overlap" : "bridge_runtime_separate");
                return;
            }
        } catch (IOException | RuntimeException ignored) {
            // Some Android devices restrict process metadata.
        }
        GameRuntimePolicy.stage("bridge_runtime_unconfirmed");
    }

    static synchronized void release() {
        if (held == 0) return;
        try {
            Os.munmap(held, length);
            held = 0;
            length = 0;
        } catch (ErrnoException unavailable) {
            GameRuntimePolicy.stage("bridge_layout_release_failed");
        }
    }
}
