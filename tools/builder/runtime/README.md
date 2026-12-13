# Rebuild the Android launcher

Use JDK 17 and the Unity AndroidPlayer directory with SDK 30 and build tools 30.0.2. Run from the repository root with your private runtime's existing merged DEX.

```
python tools/builder/runtime/rebuild_launcher.py <AndroidPlayer> <previous.dex> <new.dex>
```

Replace `classes.dex` in a **local copy** of the provider runtime and regenerate the provider checksums. Rebuild the Android template from that same runtime. Keep private inputs and outputs outside Git.

The player sends keys directly to Unity. The new activity translates gamepad Back to Select before forwarding the event. The original activity name remains a launch alias. Older runtimes still use their original activity.

## Emulator checks

Use background ADB with an explicit emulator target. Disable desktop shortcuts before any install. Upgrade existing packages in place, keeping the same signing identity.

Compile the two files in `tests/` with the production `GamePlayerActivity` and `GamepadKeys` against Android SDK 30. Convert them to a separate test DEX using D8. The test receiver replaces Unity only in this probe. Run with Android's `app_process`, passing the synthetic clip as the first argument.

```
CLASSPATH=/data/local/tmp/probe.dex app_process /system/bin org.gosrecomp.bootstrap.PlayerInputTest /data/local/tmp/clip.mp4
```

Expect 16 key-event checks and one decoded frame followed by end of stream. Verify real menu behavior separately. Never package the test receiver with the game.
