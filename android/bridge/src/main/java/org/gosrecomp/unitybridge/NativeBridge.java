package org.gosrecomp.unitybridge;
/** ABI and one-pointer input bridge; NOT a Unity game runtime. */
public final class NativeBridge {
    static { System.loadLibrary("gos_unity_bridge"); }
    private NativeBridge() {}
    public static native int nativeAbiVersion();
    public static native boolean nativeGameReady();
    public static native int nativeTouchContractVersion();
    /** Android MotionEvent phase: DOWN=0 UP=1 MOVE=2 CANCEL=3. */
    public static native boolean nativeRecordTouch(int phase, int pointerId, float x, float y);
    /** [down, up, move, cancel, rejected, activePointer, lastXmilli, lastYmilli] */
    public static native long[] nativeTouchSnapshot();

    // ---- Multi-pointer input (multitouch contract v1). Additive; the methods above are unchanged. ----
    public static native int nativeMultiTouchContractVersion();
    /** Same phase codes as nativeRecordTouch. Pointer ids 0..31, at most 10 down at once; fails closed. */
    public static native boolean nativeRecordMultiTouch(int phase, int pointerId, float x, float y);
    /** Releases every down pointer as a CANCEL (call on app pause / focus loss). Returns the number released. */
    public static native int nativeCancelAllTouches();
    /** [down, up, move, cancel, rejected, activeCount, activeMask, maxActive, x0Milli..x31Milli, y0Milli..y31Milli] (72 longs) */
    public static native long[] nativeMultiTouchSnapshot();

    // ---- G3 source-informed diagnostic model. NOT original game methods; gameReady stays false. ----
    public static native int nativeG3InputVersion();
    /** Register printable ASCII label (1..64 bytes), at most 32 unique labels. Returns id or -1. */
    public static native int nativeG3RegisterButton(String name);
    /** Supply Unity Time.frameCount and Time.time once per Update; monotonic, same calling thread. */
    public static native boolean nativeG3BeginFrame(int frame, float timeSeconds);
    public static native boolean nativeG3ButtonDown(int id);
    public static native boolean nativeG3ButtonUp(int id);
    // Separate named-lifecycle extension: original MobileInput key-or-create
    // behavior reimplemented over the bounded native diagnostic registry.
    // Version 1 of this extension; nativeG3InputVersion remains 1.
    public static native int nativeG3NamedLifecycleVersion();
    public static native boolean nativeG3NamedButtonDown(String name);
    public static native boolean nativeG3NamedButtonUp(String name);
    public static native boolean nativeG3NamedButtonExit(String name);
    /** Clear active modeled buttons during pause; returns number canceled. */
    public static native int nativeG3CancelButtons();
    /** Reset opt-in diagnostics when the probe is destroyed. */
    public static native boolean nativeG3ResetButtons();
    /** 11 longs: [exists,pressed,down,up,pressedFrame,releasedFrame,clockFrame,clockReady,rejected,count,pressedTimeMs]. */
    public static native long[] nativeG3ButtonSnapshot(int id);
}
