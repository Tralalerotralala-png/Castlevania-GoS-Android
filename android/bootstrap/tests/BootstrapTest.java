package org.gosrecomp.bootstrap;

import java.io.ByteArrayInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.InterruptedIOException;
import java.nio.channels.FileChannel;
import java.nio.channels.FileLock;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.StandardOpenOption;
import java.util.Arrays;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

/** Executes real filesystem/ZIP/hash/lock failures with entirely synthetic bytes. */
public final class BootstrapTest {
    interface Checked { void run() throws Exception; }
    private static int passed;
    private static Path root;
    private static final byte[] IMAGE = "synthetic image".getBytes(StandardCharsets.US_ASCII);
    private static final byte[] ASSET = "synthetic asset".getBytes(StandardCharsets.US_ASCII);

    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    private static void test(String name, Checked action) throws Exception {
        action.run();
        passed++;
        System.out.println("PASS " + name);
    }

    private static void fails(Class<? extends Throwable> kind, Checked action) throws Exception {
        try { action.run(); }
        catch (Throwable failure) {
            if (kind.isInstance(failure)) return;
            throw new AssertionError("Expected " + kind.getName() + " but got " + failure, failure);
        }
        throw new AssertionError("Expected failure: " + kind.getName());
    }

    private static String hash(byte[] bytes) throws IOException {
        return AssetBootstrap.hash(new ByteArrayInputStream(bytes), null, bytes.length, AssetBootstrap.NEVER_CANCELLED);
    }

    private static LinkedHashMap<String, byte[]> payload() {
        LinkedHashMap<String, byte[]> values = new LinkedHashMap<String, byte[]>();
        values.put("UnityFramework", IMAGE);
        values.put("ab/a.ab", ASSET);
        return values;
    }

    private static byte[] indexBytes(Map<String, byte[]> values) throws IOException {
        StringBuilder value = new StringBuilder().append(values.size()).append('\n');
        for (Map.Entry<String, byte[]> entry : values.entrySet()) {
            value.append(hash(entry.getValue())).append('\t').append(entry.getValue().length).append('\t').append(entry.getKey()).append('\n');
        }
        return value.toString().getBytes(StandardCharsets.US_ASCII);
    }

    private static AssetIndex index(Map<String, byte[]> values) throws IOException {
        return AssetIndex.read(new ByteArrayInputStream(indexBytes(values)));
    }

    private static Path directory(String name) throws IOException { return Files.createDirectory(root.resolve(name)); }

    private static void modifyAsset(Path file, byte[] data) throws IOException {
        long stamp = Files.getLastModifiedTime(file).toMillis();
        Files.write(file, data);
        Files.setLastModifiedTime(file, java.nio.file.attribute.FileTime.fromMillis(stamp + 5000L));
    }

    private static AssetBootstrap.Result install(Path base, Map<String, byte[]> manifest, Map<String, byte[]> source) throws IOException {
        return AssetBootstrap.install(base.resolve("private"), base.resolve("external"), index(manifest),
                name -> new ByteArrayInputStream(source.get(name)), AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS);
    }

    private static Path apk(Path base, Map<String, byte[]> manifest, Map<String, byte[]> packaged) throws IOException {
        Path file = base.resolve("synthetic.apk");
        try (ZipOutputStream zip = new ZipOutputStream(Files.newOutputStream(file))) {
            zip.putNextEntry(new ZipEntry(ApkPayloadSource.INDEX));
            zip.write(indexBytes(manifest));
            zip.closeEntry();
            for (Map.Entry<String, byte[]> entry : packaged.entrySet()) {
                zip.putNextEntry(new ZipEntry(ApkPayloadSource.PREFIX + entry.getKey()));
                zip.write(entry.getValue());
                zip.closeEntry();
            }
        }
        return file;
    }

    public static void main(String[] args) throws Exception {
        check(GamepadKeys.translate(4, true) == 109, "gamepad View");
        check(GamepadKeys.translate(4, false) == 4, "system Back");
        check(GamepadKeys.translate(96, true) == 96, "gamepad A");
        root = Files.createTempDirectory("gos-bootstrap-test-");
        try {
            test("save format matches Windows and rejects damaged or incomplete backups", () -> {
                Path dir = directory("archive");
                Files.write(dir.resolve(SaveArchive.NAMES[0]), new byte[]{'S'});
                Files.write(dir.resolve(SaveArchive.NAMES[1]), new byte[]{'T'});
                Files.write(dir.resolve(SaveArchive.NAMES[2]), new byte[]{'P'});
                SaveArchive profile = SaveArchive.snapshot(dir);
                byte[] data = profile.encode();
                check(profile.backupId().equals("2DE404AEB343"), "Windows backup ID must match");
                check(hash(data).equals("2de404aeb34301505b011383a77c366976d9f6b353e868952048d927b66d7bca"), "format drift");
                check(profile.same(SaveArchive.read(new ByteArrayInputStream(data), false)), "round trip");
                fails(IOException.class, () -> SaveArchive.read(new ByteArrayInputStream(Arrays.copyOf(data, data.length+1)), false));
                data[12] ^= 1;
                fails(IOException.class, () -> SaveArchive.read(new ByteArrayInputStream(data), false));
                Files.write(dir.resolve(SaveArchive.NAMES[5]), ASSET);
                fails(IOException.class, () -> SaveArchive.snapshot(dir).checkPlayableSet());
                Files.write(dir.resolve("gdUserSaveData99.json"), ASSET);
                fails(IOException.class, () -> SaveArchive.snapshot(dir));
            });
            test("save restore swaps only slots and settings, refuses stale confirmation and supports undo", () -> {
                Path dir = directory("slots"), internal = directory("journal");
                Path unrelated = Files.write(dir.resolve("other"), ASSET);
                Files.write(dir.resolve(SaveArchive.NAMES[0]), IMAGE);
                Files.write(dir.resolve(SaveArchive.NAMES[1]), ASSET);
                Path first = Files.write(dir.resolve(SaveArchive.NAMES[2]), ASSET);
                SaveArchive old = SaveArchive.snapshot(dir);
                Files.move(first, dir.resolve(SaveArchive.NAMES[4]));
                SaveArchive changed = SaveArchive.snapshot(dir);
                fails(IOException.class, () -> SaveArchive.restore(dir, internal, old, changed));
                check(SaveArchive.snapshot(dir).same(changed), "stale confirmation");
                SaveArchive.restore(dir, internal, changed, old);
                check(SaveArchive.snapshot(dir).same(old), "restore");
                SaveArchive.restore(dir, internal, old, SaveArchive.readFile(internal.resolve("save-undo.gosbak"), true));
                check(SaveArchive.snapshot(dir).same(changed), "undo");
                check(Arrays.equals(Files.readAllBytes(unrelated), ASSET), "unrelated file");
            });
            test("interrupted restore recovers before launch, including a previously empty profile", () -> {
                Path dir = directory("partial"), internal = directory("interrupted");
                SaveArchive blank = SaveArchive.snapshot(dir);
                fails(IOException.class, () -> SaveArchive.read(new ByteArrayInputStream(blank.encode()), false));
                Path pending = Files.write(internal.resolve("save-restore.pending"), blank.encode());
                Files.write(dir.resolve(SaveArchive.NAMES[2]), ASSET);
                SaveArchive.recover(dir, internal);
                check(blank.same(SaveArchive.snapshot(dir)) && !Files.exists(pending), "recovered");
                Files.write(pending, ASSET);
                fails(IOException.class, () -> SaveArchive.recover(dir, internal));
                check(Files.exists(pending), "failed recovery must retain journal");
            });
            test("handoff watchdog reports only the current outstanding attempt", () -> {
                ResumeWatchdog watch = new ResumeWatchdog();
                long first = watch.begin();
                watch.complete();
                check(watch.timeout(first) == null, "completed handoff cannot time out");
                long second = watch.begin();
                watch.observe(ResumeWatchdog.Phase.CREATE_BEGIN);
                long third = watch.begin();
                check(watch.timeout(second) == null, "stale timer cannot report on a new handoff");
                check(watch.timeout(third) == ResumeWatchdog.Phase.HANDOFF, "new attempt resets phase");
                check(watch.timeout(third) == null, "warning emitted at most once");
                long fourth = watch.begin();
                watch.observe(ResumeWatchdog.Phase.CREATE_CALLBACK);
                check(watch.timeout(fourth) == ResumeWatchdog.Phase.CREATE_CALLBACK,
                        "distinguish create callback from return");
                long fifth = watch.begin();
                watch.observe(ResumeWatchdog.Phase.RESUME_CALLBACK);
                watch.observe(ResumeWatchdog.Phase.START_RETURNED);
                check(watch.timeout(fifth) == ResumeWatchdog.Phase.RESUME_CALLBACK,
                        "early resume callback does not prove return; retain high-water mark");
                long sixth = watch.begin();
                watch.observe(ResumeWatchdog.Phase.RESUME_CALLBACK);
                watch.complete();
                check(watch.timeout(sixth) == null, "failed or returned handoff cancels warning");
            });
            test("valid index and CRLF", () -> {
                AssetIndex parsed = index(payload());
                check(parsed.entries.size() == 2, "count");
                check(parsed.totalBytes == IMAGE.length + ASSET.length, "bytes");
                String text = new String(indexBytes(payload()), StandardCharsets.US_ASCII).replace("\n", "\r\n");
                check(AssetIndex.read(new ByteArrayInputStream(text.getBytes(StandardCharsets.US_ASCII))).entries.size() == 2, "CRLF");
            });
            test("index count missing extra and invalid", () -> {
                for (String text : Arrays.asList("0\n", "30001\n", "2\n", "-1\n", "2\n\n")) {
                    fails(IOException.class, () -> AssetIndex.read(new ByteArrayInputStream(text.getBytes(StandardCharsets.US_ASCII))));
                }
                byte[] valid = indexBytes(payload());
                fails(IOException.class, () -> AssetIndex.read(new ByteArrayInputStream(new String(valid, StandardCharsets.US_ASCII).replaceFirst("2", "3").getBytes(StandardCharsets.US_ASCII))));
                fails(IOException.class, () -> AssetIndex.read(new ByteArrayInputStream((new String(valid, StandardCharsets.US_ASCII) + "extra\n").getBytes(StandardCharsets.US_ASCII))));
            });
            test("bounded line and non-ASCII", () -> {
                byte[] huge = new byte[2048]; Arrays.fill(huge, (byte) '1');
                fails(IOException.class, () -> AssetIndex.read(new ByteArrayInputStream(huge)));
                fails(IOException.class, () -> AssetIndex.read(new ByteArrayInputStream(new byte[]{'2','\n',(byte) 255})));
            });
            test("traversal and absolute paths rejected", () -> {
                for (String bad : Arrays.asList("ab/../save", "ab//a", "ab/./a", "/ab/a", "ab/a\\b", "ab/a:", "ab/a ", "ab/.gos-private", "Movie")) {
                    LinkedHashMap<String, byte[]> values = payload(); values.remove("ab/a.ab"); values.put(bad, ASSET);
                    fails(IOException.class, () -> index(values));
                }
            });
            test("case aliases and file-directory aliases rejected", () -> {
                LinkedHashMap<String, byte[]> values = payload(); values.put("ab/A.ab", ASSET);
                fails(IOException.class, () -> index(values));
                values.remove("ab/A.ab"); values.put("ab/a.ab/child", ASSET);
                fails(IOException.class, () -> index(values));
            });
            test("missing or empty original image rejected", () -> {
                LinkedHashMap<String, byte[]> values = payload(); values.remove("UnityFramework"); values.put("Movie/a", ASSET);
                fails(IOException.class, () -> index(values));
                values.put("UnityFramework", new byte[0]);
                fails(IOException.class, () -> index(values));
            });
            test("large image and bundle declarations accepted within limits", () -> {
                String digest = hash(IMAGE);
                String text = "2\n" + digest + "\t100663296\tUnityFramework\n"
                        + digest + "\t33554432\tab/large.ab\n";
                AssetIndex parsed = AssetIndex.read(new ByteArrayInputStream(text.getBytes(StandardCharsets.US_ASCII)));
                check(parsed.entries.get(0).bytes == 96L * 1024 * 1024, "large original image accepted");
                check(parsed.entries.get(1).bytes == 32L * 1024 * 1024, "large bundle accepted");
                check(parsed.totalBytes == 128L * 1024 * 1024, "correct total");
                String maximum = "2\n" + digest + "\t2147483648\tUnityFramework\n" + digest + "\t1\tab/a.ab\n";
                check(AssetIndex.read(new ByteArrayInputStream(maximum.getBytes(StandardCharsets.US_ASCII))).entries.get(0).bytes
                        == AssetIndex.MAX_FILE_BYTES, "maximum file accepted");
            });
            test("declared huge size rejected", () -> {
                String text = new String(indexBytes(payload()), StandardCharsets.US_ASCII).replace("\t" + IMAGE.length + "\tUnityFramework", "\t2147483649\tUnityFramework");
                fails(IOException.class, () -> AssetIndex.read(new ByteArrayInputStream(text.getBytes(StandardCharsets.US_ASCII))));
            });
            test("fresh import correct routing and save preservation", () -> {
                Path base = directory("fresh");
                Files.createDirectories(base.resolve("private"));
                Files.write(base.resolve("private/save.dat"), new byte[]{7});
                AssetBootstrap.Result result = install(base, payload(), payload());
                check(result.copied == 2 && result.reused == 0, "counts");
                check(Arrays.equals(Files.readAllBytes(base.resolve("private/UnityFramework")), IMAGE), "image route");
                check(Arrays.equals(Files.readAllBytes(base.resolve("external/ab/a.ab")), ASSET), "asset route");
                check(Files.readAllBytes(base.resolve("private/save.dat"))[0] == 7, "save untouched");
            });
            test("stream scratch buffer is reused within preparation, not across preparations", () -> {
                byte[] longAsset = new byte[128 * 1024 + 7];
                Arrays.fill(longAsset, (byte) 31);
                LinkedHashMap<String, byte[]> values = payload();
                values.put("ab/long.ab", longAsset);
                final byte[][] prior = new byte[1][];
                for (int attempt = 0; attempt < 2; attempt++) {
                    Path base = directory("scratch-" + attempt);
                    final byte[][] current = new byte[1][];
                    AtomicInteger opened = new AtomicInteger();
                    AssetBootstrap.Result result = AssetBootstrap.install(base.resolve("private"), base.resolve("external"), index(values),
                            name -> {
                                opened.incrementAndGet();
                                return new ByteArrayInputStream(values.get(name)) {
                                    @Override public synchronized int read(byte[] bytes, int offset, int count) {
                                        if (current[0] == null) current[0] = bytes;
                                        check(current[0] == bytes, "one scratch buffer across streams");
                                        check(prior[0] != bytes, "scratch buffer must belong to this preparation");
                                        return super.read(bytes, offset, count);
                                    }
                                };
                            }, AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS);
                    check(result.copied == values.size() && opened.get() == values.size(), "all entries copied");
                    check(result.bytesCopied == IMAGE.length + ASSET.length + longAsset.length, "all bytes counted");
                    check(Arrays.equals(longAsset, Files.readAllBytes(base.resolve("external/ab/long.ab"))), "multi-chunk asset intact");
                    prior[0] = current[0];
                }
            });
            test("repeat import verifies without reopening packaged payload", () -> {
                Path base = directory("repeat"); install(base, payload(), payload());
                AssetBootstrap.Result result = AssetBootstrap.install(base.resolve("private"), base.resolve("external"), index(payload()),
                        name -> { throw new AssertionError("Existing file should be reused"); }, AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS);
                check(result.copied == 0 && result.reused == 2 && result.hashed == 0, "repeat stamp skips hashing");
            });
            test("stamp metadata changes fall back to hashing", () -> {
                Path base = directory("stamp-metadata"); install(base, payload(), payload());
                Path asset = base.resolve("external/ab/a.ab");
                Files.setLastModifiedTime(asset, java.nio.file.attribute.FileTime.fromMillis(
                        Files.getLastModifiedTime(asset).toMillis() + 1000L));
                AssetBootstrap.Result result = AssetBootstrap.install(base.resolve("private"), base.resolve("external"), index(payload()),
                        name -> { throw new AssertionError("Valid existing payload must not be copied"); }, AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS);
                check(result.copied == 0 && result.hashed == 1, "touched asset was rehashed");
                // Advance from the verified stamp, even on Android filesystems with coarse timestamps.
                byte[] changed = ASSET.clone(); changed[0] ^= 1;
                modifyAsset(asset, changed);
                fails(AssetBootstrap.ExistingDataException.class, () -> AssetBootstrap.install(
                        base.resolve("private"), base.resolve("external"), index(payload()),
                        name -> { throw new AssertionError("Corrupt existing payload must not be copied"); },
                        AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS));
            });
            test("index change invalidates payload stamp", () -> {
                Path base = directory("stamp-index"); install(base, payload(), payload());
                LinkedHashMap<String, byte[]> changed = payload();
                changed.put("ab/new.ab", "new asset".getBytes(StandardCharsets.US_ASCII));
                AssetBootstrap.Result result = install(base, changed, changed);
                check(result.copied == 1 && result.hashed == 2, "changed index rechecks old files and imports new file");
            });
            test("upgrade refreshes only changed indexed cache entries", () -> {
                Path base = directory("asset-upgrade"); install(base, payload(), payload());
                Path save = base.resolve("external/gdUserSaveData01.json");
                Files.write(save, ASSET);
                LinkedHashMap<String, byte[]> changed = payload();
                changed.put("ab/a.ab", new byte[] {5,6,7});
                AssetBootstrap.Result result = install(base, changed, changed);
                check(result.copied == 1 && Files.size(base.resolve("external/ab/a.ab")) == 3, "changed cache");
                check(Arrays.equals(ASSET, Files.readAllBytes(save)), "save preserved");
                check(install(base, changed, changed).copied == 0, "repeat launch");
            });
            test("upgrade rechecks a transient cache timestamp once and still rejects persistent drift", () -> {
                for (boolean persistent : new boolean[]{false, true}) {
                    Path base = directory("upgrade-retry-" + persistent);
                    install(base, payload(), payload());
                    Path asset = base.resolve("external/ab/a.ab");
                    LinkedHashMap<String, byte[]> changed = payload();
                    changed.put("ab/a.ab", new byte[]{7});
                    AtomicInteger counter = new AtomicInteger();
                    java.io.File updated = apk(base, changed, changed).toFile();
                    Checked prepare = () -> BootstrapGate.prepare(base.resolve("private"), base.resolve("external"),
                            updated, AssetBootstrap.NEVER_CANCELLED, (phase, done, count) -> {
                                if (phase.equals("checking") && done == count && (counter.incrementAndGet() == 1 || persistent)) {
                                    try { modifyAsset(asset, ASSET); }
                                    catch (IOException e) { throw new AssertionError(e); }
                                }
                            });
                    if (persistent) fails(AssetBootstrap.ExistingDataException.class, prepare);
                    else prepare.run();
                    check(counter.get() == 2, "exactly one recheck");
                    check(Arrays.equals(Files.readAllBytes(asset), persistent ? ASSET : new byte[]{7}), "cache contents");
                }
            });
            test("all existing files preflight before any new writes", () -> {
                Path base = directory("mismatch"); Files.createDirectories(base.resolve("external/ab"));
                Files.write(base.resolve("external/ab/a.ab"), new byte[]{9});
                fails(AssetBootstrap.ExistingDataException.class, () -> install(base, payload(), payload()));
                check(!Files.exists(base.resolve("private/UnityFramework")), "no earlier new writes");
                check(Files.readAllBytes(base.resolve("external/ab/a.ab"))[0] == 9, "mismatch not overwritten");
            });
            test("same-size modified asset is rehashed", () -> {
                Path base = directory("rehash"); install(base, payload(), payload());
                byte[] changed = ASSET.clone(); changed[0] ^= 1;
                modifyAsset(base.resolve("external/ab/a.ab"), changed);
                fails(AssetBootstrap.ExistingDataException.class, () -> install(base, payload(), payload()));
                check(Arrays.equals(Files.readAllBytes(base.resolve("external/ab/a.ab")), changed), "preserved changed asset");
            });
            test("removed index row stays and original payload retries", () -> {
                Path base = directory("index-transition");
                LinkedHashMap<String, byte[]> previous = payload();
                previous.put("ab/retired.ab", ASSET);
                install(base, previous, previous);
                AssetBootstrap.Result reused = install(base, payload(), payload());
                check(reused.copied == 0 && reused.reused == 2, "unchanged rows reused");
                check(Arrays.equals(Files.readAllBytes(base.resolve("external/ab/retired.ab")), ASSET), "removed index row remains");
                byte[] changed = ASSET.clone(); changed[0] ^= 1;
                modifyAsset(base.resolve("external/ab/a.ab"), changed);
                fails(AssetBootstrap.ExistingDataException.class, () -> install(base, payload(), payload()));
                check(Arrays.equals(Files.readAllBytes(base.resolve("external/ab/a.ab")), changed), "rejected before overwrite");
                check(Arrays.equals(Files.readAllBytes(base.resolve("external/ab/retired.ab")), ASSET), "retired row still present");
                Files.write(base.resolve("external/ab/a.ab"), ASSET);
                AssetBootstrap.Result retry = install(base, payload(), payload());
                check(retry.copied == 0 && retry.reused == 2, "original index retries without rewriting");
            });
            test("truncated oversized and wrong hash payloads rejected", () -> {
                int sequence = 0;
                for (byte[] bad : Arrays.asList(new byte[1], new byte[100], new byte[IMAGE.length])) {
                    Path base = directory("bad-payload-" + sequence++);
                    LinkedHashMap<String, byte[]> values = payload(); values.put("UnityFramework", bad);
                    fails(IOException.class, () -> install(base, payload(), values));
                    check(!Files.exists(base.resolve("private/UnityFramework")), "no invalid image committed");
                    try (java.util.stream.Stream<Path> paths = Files.list(base.resolve("private"))) {
                        check(!paths.findAny().isPresent(), "temporary files removed");
                    }
                }
            });
            test("resume after later corrupted payload", () -> {
                Path base = directory("resume"); LinkedHashMap<String, byte[]> bad = payload(); bad.put("ab/a.ab", new byte[ASSET.length]);
                fails(IOException.class, () -> install(base, payload(), bad));
                check(Files.exists(base.resolve("private/UnityFramework")), "previous verified image remains");
                AssetBootstrap.Result result = install(base, payload(), payload());
                check(result.copied == 1 && result.reused == 1, "resume installs only missing file");
            });
            test("cancellation before work preserves data", () -> {
                Path base = directory("cancel-early");
                fails(InterruptedIOException.class, () -> AssetBootstrap.install(base.resolve("private"), base.resolve("external"), index(payload()),
                        name -> new ByteArrayInputStream(payload().get(name)), () -> true, AssetBootstrap.NO_PROGRESS));
                check(!Files.exists(base.resolve("private/UnityFramework")), "no image");
            });
            test("cancellation during stream does not commit partial file", () -> {
                Path base = directory("cancel-stream"); AtomicBoolean cancelled = new AtomicBoolean();
                fails(InterruptedIOException.class, () -> AssetBootstrap.install(base.resolve("private"), base.resolve("external"), index(payload()),
                        name -> new ByteArrayInputStream(payload().get(name)) {
                            @Override public synchronized int read(byte[] bytes, int offset, int count) {
                                int result = super.read(bytes, offset, count); cancelled.set(true); return result;
                            }
                        }, cancelled::get, AssetBootstrap.NO_PROGRESS));
                check(!Files.exists(base.resolve("private/UnityFramework")), "partial file not committed");
                check(install(base, payload(), payload()).copied == 2, "resumes cleanly");
            });
            test("orphan reserved partial staging file is recovered", () -> {
                Path base = directory("orphan"); Files.createDirectories(base.resolve("private"));
                Path partial = base.resolve("private/.gos-import-" + hash(IMAGE) + ".part"); Files.write(partial, new byte[]{1});
                check(install(base, payload(), payload()).copied == 2, "recovered");
                check(!Files.exists(partial), "partial removed");
            });
            test("symlinked asset path refused", () -> {
                Path base = directory("link"); Path outside = directory("outside"); Files.createDirectories(base.resolve("external"));
                try {
                    Files.createSymbolicLink(base.resolve("external/ab"), outside);
                } catch (java.nio.file.FileSystemException | UnsupportedOperationException osRestricted) {
                    if (System.getProperty("os.name", "").toLowerCase().contains("win")) {
                        System.out.println("SKIP symlinked asset path refused (" + osRestricted.getClass().getSimpleName() + ")");
                        return;
                    }
                    throw osRestricted;
                }
                fails(IOException.class, () -> install(base, payload(), payload()));
                check(!Files.exists(outside.resolve("a.ab")), "outside untouched");
            });
            test("overlapping roots refused", () -> {
                Path base = directory("overlap");
                fails(IOException.class, () -> AssetBootstrap.install(base, base.resolve("child"), index(payload()),
                        name -> new ByteArrayInputStream(payload().get(name)), AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS));
            });
            test("race-created destination not replaced", () -> {
                Path base = directory("race");
                fails(AssetBootstrap.ExistingDataException.class, () -> AssetBootstrap.install(base.resolve("private"), base.resolve("external"), index(payload()),
                        name -> { Files.write(base.resolve("private/UnityFramework"), new byte[]{42}); return new ByteArrayInputStream(IMAGE); },
                        AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS));
                check(Files.readAllBytes(base.resolve("private/UnityFramework"))[0] == 42, "race target unchanged");
            });
            test("insufficient disk checked before payload writes", () -> {
                Path base = directory("space"); AtomicInteger opened = new AtomicInteger();
                AssetBootstrap.Space empty = new AssetBootstrap.Space() {
                    public long available(Path path) { return 0; }
                    public boolean same(Path a, Path b) { return false; }
                };
                fails(AssetBootstrap.StorageException.class, () -> AssetBootstrap.install(base.resolve("private"), base.resolve("external"), index(payload()),
                        name -> { opened.incrementAndGet(); return new ByteArrayInputStream(IMAGE); },
                        AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS, empty));
                check(opened.get() == 0, "no payload reads");
            });
            test("shared filesystem combines required room", () -> {
                Path base = directory("combined-space");
                AssetBootstrap.Space narrow = new AssetBootstrap.Space() {
                    public long available(Path path) { return 16L * 1024 * 1024 + Math.max(IMAGE.length, ASSET.length); }
                    public boolean same(Path a, Path b) { return true; }
                };
                fails(AssetBootstrap.StorageException.class, () -> AssetBootstrap.install(base.resolve("private"), base.resolve("external"), index(payload()),
                        name -> new ByteArrayInputStream(payload().get(name)), AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS, narrow));
            });
            test("single-root retry never queries unrelated storage or shared-mount identity", () -> {
                for (boolean missingImage : new boolean[]{true, false}) {
                    Path base = directory("single-root-" + missingImage);
                    Path internal = Files.createDirectories(base.resolve("private"));
                    Path external = Files.createDirectories(base.resolve("external/ab")).getParent();
                    if (missingImage) Files.write(external.resolve("ab/a.ab"), ASSET);
                    else Files.write(internal.resolve("UnityFramework"), IMAGE);
                    Path needed = missingImage ? internal : external;
                    AtomicInteger calls = new AtomicInteger();
                    AssetBootstrap.Space space = new AssetBootstrap.Space() {
                        public long available(Path path) {
                            check(path.equals(needed), "only destination requiring writes should be probed");
                            calls.incrementAndGet();
                            return 16L * 1024 * 1024 + IMAGE.length + ASSET.length;
                        }
                        public boolean same(Path a, Path b) { throw new SecurityException("mount lookup unavailable"); }
                    };
                    AssetBootstrap.Result result = AssetBootstrap.install(internal, external, index(payload()),
                            name -> new ByteArrayInputStream(payload().get(name)), AssetBootstrap.NEVER_CANCELLED,
                            AssetBootstrap.NO_PROGRESS, space);
                    check(result.copied == 1 && result.reused == 1 && calls.get() == 1, "single missing asset recovered");
                }
            });
            test("bulk ZIP copy serializes duplicate staging names and reports exact progress", () -> {
                Path dir = directory("bulk");
                LinkedHashMap<String, byte[]> data = payload();
                for (int i = 0; i < 96; i++) data.put("ab/sub/" + i, new byte[] {(byte) (i % 17)});
                Path zip = apk(dir, data, data);
                AtomicInteger done = new AtomicInteger();
                AssetBootstrap.Result result = BootstrapGate.prepare(dir.resolve("private"), dir.resolve("external"),
                        zip.toFile(), AssetBootstrap.NEVER_CANCELLED, (phase, n, size) -> {
                            if (phase.equals("preparing")) check(done.incrementAndGet() == n && size == data.size(), "progress");
                        });
                check(result.copied == data.size() && result.bytesCopied == index(data).totalBytes
                        && done.get() == data.size(), "totals");
                for (int i = 0; i < 96; i++) check(Arrays.equals(data.get("ab/sub/" + i),
                        Files.readAllBytes(dir.resolve("external/ab/sub/" + i))), "verified contents");
            });
            test("bulk ZIP cancellation and errors drain workers before retry", () -> {
                for (boolean cancel : new boolean[]{true, false}) {
                    Path dir = directory("bulk-failure-" + cancel);
                    Path internal = dir.resolve("private"), external = dir.resolve("external");
                    LinkedHashMap<String, byte[]> data = payload();
                    for (int i = 0; i < 90; i++) data.put("ab/" + i, new byte[] {(byte) i});
                    Map<String, byte[]> supplied = new LinkedHashMap<>(data);
                    if (!cancel) supplied.put("ab/7", new byte[] {0});
                    Path zip = apk(dir, data, supplied);
                    AtomicBoolean stop = new AtomicBoolean();
                    fails(cancel ? InterruptedIOException.class : IOException.class, () ->
                            BootstrapGate.prepare(internal, external, zip.toFile(), stop::get, (phase, n, size) -> {
                                if (cancel && phase.equals("preparing") && n == 4) stop.set(true);
                            }));
                    check(!Files.exists(PayloadStamp.path(internal)), "no partial success stamp");
                    try (java.util.stream.Stream<Path> paths = Files.walk(dir)) {
                        check(paths.noneMatch(p -> p.toString().endsWith(".part")), "no abandoned writes");
                    }
                    Files.delete(zip);
                    Path retry = apk(dir, data, data);
                    AssetBootstrap.Result completed = BootstrapGate.prepare(internal, external,
                            retry.toFile(), AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS);
                    check(completed.copied + completed.reused == data.size(), "retry recovered all entries");
                }
            });
            test("real ZIP gate imports and releases resources", () -> {
                Path base = directory("zip"); Path file = apk(base, payload(), payload());
                check(BootstrapGate.prepare(base.resolve("private"), base.resolve("external"), file.toFile(), AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS).copied == 2, "ZIP import");
                check(BootstrapGate.prepare(base.resolve("private"), base.resolve("external"), file.toFile(), AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS).copied == 0, "ZIP repeat");
                Files.delete(file);
            });
            test("ZIP missing and extra assets rejected before writes", () -> {
                Path missing = directory("zip-missing"); LinkedHashMap<String, byte[]> values = payload(); values.remove("ab/a.ab");
                Path file = apk(missing, payload(), values);
                fails(IOException.class, () -> new ApkPayloadSource(file.toFile()));
                Path extra = directory("zip-extra"); values = payload(); values.put("ab/extra.ab", ASSET);
                Path other = apk(extra, payload(), values);
                fails(IOException.class, () -> new ApkPayloadSource(other.toFile()));
            });
            test("ZIP case duplicates and traversal rejected", () -> {
                Path casePath = directory("zip-case"); LinkedHashMap<String, byte[]> values = payload(); values.put("ab/A.ab", ASSET);
                Path file = apk(casePath, payload(), values);
                fails(IOException.class, () -> new ApkPayloadSource(file.toFile()));
                Path traversal = directory("zip-traversal"); values = payload(); values.put("ab/../save", ASSET);
                Path other = apk(traversal, payload(), values);
                fails(IOException.class, () -> new ApkPayloadSource(other.toFile()));
            });
            test("concurrent gate lock refuses duplicate importer", () -> {
                Path base = directory("locked"); Path file = apk(base, payload(), payload()); Files.createDirectories(base.resolve("private"));
                try (FileChannel channel = FileChannel.open(base.resolve("private/.gos-bootstrap.lock"), StandardOpenOption.CREATE, StandardOpenOption.WRITE);
                        FileLock held = channel.lock()) {
                    fails(IOException.class, () -> BootstrapGate.prepare(base.resolve("private"), base.resolve("external"), file.toFile(), AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS));
                    check(!Files.exists(base.resolve("private/UnityFramework")), "no concurrent writes");
                }
                check(BootstrapGate.prepare(base.resolve("private"), base.resolve("external"), file.toFile(), AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS).copied == 2, "lock released");
            });
            test("symlinked lock does not touch outside file", () -> {
                Path base = directory("lock-link"); Path file = apk(base, payload(), payload()); Files.createDirectories(base.resolve("private"));
                Path outside = root.resolve("private-save"); Files.write(outside, new byte[]{6});
                try {
                    Files.createSymbolicLink(base.resolve("private/.gos-bootstrap.lock"), outside);
                } catch (java.nio.file.FileSystemException | UnsupportedOperationException osRestricted) {
                    if (System.getProperty("os.name", "").toLowerCase().contains("win")) {
                        System.out.println("SKIP symlinked lock does not touch outside file (" + osRestricted.getClass().getSimpleName() + ")");
                        return;
                    }
                    throw osRestricted;
                }
                fails(IOException.class, () -> BootstrapGate.prepare(base.resolve("private"), base.resolve("external"), file.toFile(), AssetBootstrap.NEVER_CANCELLED, AssetBootstrap.NO_PROGRESS));
                check(Files.readAllBytes(outside)[0] == 6, "outside preserved");
            });
            System.out.println("PASS " + passed + " bootstrap host checks (synthetic data only; no Android lifecycle/device test)");
        } finally {
            try (java.util.stream.Stream<Path> paths = Files.walk(root)) {
                paths.sorted(java.util.Comparator.reverseOrder()).forEach(path -> { try { Files.deleteIfExists(path); } catch (IOException ignored) { } });
            }
        }
    }
}
