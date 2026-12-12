package org.gosrecomp.bootstrap;

import java.io.File;
import java.io.IOException;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.channels.OverlappingFileLockException;
import java.nio.file.LinkOption;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;

/** One process-independent lock for index validation, preflight and extraction. */
public final class BootstrapGate {
    public static AssetBootstrap.Result prepare(Path internalDirectory, Path externalCache, File installedApk,
            AssetBootstrap.Cancellation cancellation, AssetBootstrap.Progress progress) throws IOException {
        Path internal = AssetBootstrap.root(internalDirectory);
        Path lock = internal.resolve(".gos-bootstrap.lock");
        AssetBootstrap.checkAncestors(lock);
        try (FileChannel channel = FileChannel.open(lock, StandardOpenOption.CREATE, StandardOpenOption.WRITE, LinkOption.NOFOLLOW_LINKS)) {
            FileLock acquired;
            try { acquired = channel.tryLock(); }
            catch (OverlappingFileLockException busy) { throw new IOException("Game preparation is already running.", busy); }
            if (acquired == null) throw new IOException("Game preparation is already running.");
            try (FileLock held = acquired; ApkPayloadSource source = new ApkPayloadSource(installedApk)) {
                AssetBootstrap.checkCancelled(cancellation);
                try {
                    return AssetBootstrap.install(internal, externalCache, source.index, source, cancellation, progress);
                } catch (AssetBootstrap.ExistingDataException mismatch) {
                    // A transient cache mismatch can clear on a full recheck after upgrade.
                    // Require the old stamp and repeat all checks once under the same lock.
                    if (!PayloadStamp.previousIndex(internal, source.index.id)) throw mismatch;
                    AssetBootstrap.checkCancelled(cancellation);
                    return AssetBootstrap.install(internal, externalCache, source.index, source, cancellation, progress);
                }
            }
        }
    }

    private BootstrapGate() { }
}
