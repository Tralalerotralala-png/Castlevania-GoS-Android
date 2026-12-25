package org.gosrecomp.bootstrap;

import android.system.Os;
import android.system.OsConstants;
import java.io.FileDescriptor;

/** Run with app_process on x86_64 Android. Uses no game binaries or assets. */
public final class NativeBridgeLayoutTest {
    private static final long MIB = 1L << 20;
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("Unexpected native bridge mapping");
    }
    private static long map(long bytes) throws Exception {
        return Os.mmap(0, bytes, 0 /* PROT_NONE */, NativeBridgeLayout.ANONYMOUS |
                OsConstants.MAP_PRIVATE, new FileDescriptor(), 0);
    }
    public static void main(String[] args) throws Exception {
        long size = NativeBridgeLayout.probeSize(430 * MIB);
        check(size >= 432 * MIB && size < 480 * MIB);
        check(NativeBridgeLayout.probeSize(0) == 0);
        check(NativeBridgeLayout.probeSize(Long.MAX_VALUE) == 0);
        check(NativeBridgeLayout.overlaps((8L << 32) - 176 * MIB, size));
        check(NativeBridgeLayout.overlaps((8L << 32) + 48 * MIB, size));
        check(!NativeBridgeLayout.overlaps((8L << 32) + 256 * MIB, size));
        check(!NativeBridgeLayout.overlaps((8L << 32) - size, size));
        check(!NativeBridgeLayout.overlaps(48 * MIB, size));
        check("x86_64".equals(Os.uname().machine));
        long probe = map(size);
        Os.munmap(probe, size);
        check(NativeBridgeLayout.reserve(size) == NativeBridgeLayout.overlaps(probe, size));
        NativeBridgeLayout.release();
        long first = map(size);
        Os.munmap(first, size);
        // Model a native linker allocation spanning the 32-bit boundary.
        // The optional spacer is inaccessible and has no committed pages.
        long pad = (first + size - 128 * MIB) & 0xffffffffL;
        long spacer = pad == 0 ? 0 : map(pad);
        try {
            long before = map(size);
            Os.munmap(before, size);
            check(NativeBridgeLayout.overlaps(before, size));
            check(NativeBridgeLayout.reserve(size));
            check(NativeBridgeLayout.reserve(size));
            long actual = map(432 * MIB);
            try {
                check(!NativeBridgeLayout.overlaps(actual, 432 * MIB));
            } finally { Os.munmap(actual, 432 * MIB); }
        } finally {
            NativeBridgeLayout.release();
            NativeBridgeLayout.release();
            if (spacer != 0) Os.munmap(spacer, pad);
        }
        System.out.println("PASS translated runtime layout, actual mmap placement and release");
    }
}
