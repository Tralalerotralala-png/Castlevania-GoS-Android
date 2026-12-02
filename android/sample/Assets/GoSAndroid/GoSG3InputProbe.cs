using System;
using UnityEngine;

/// <summary>
/// OPTIONAL diagnostic component (not attached to the default scene).
/// Routes two separate Unity fingers through a source-informed *native model*
/// of VirtualButton. No original iOS game method or game object is invoked.
/// Leave GoSBridgeProbe in the existing scene unchanged until separately tested.
/// </summary>
public sealed class GoSG3InputProbe : MonoBehaviour
{
#if UNITY_ANDROID && !UNITY_EDITOR
    private AndroidJavaClass bridge;
    private readonly string[] buttonNames = { "probe:left", "probe:right" };
    private readonly int[] buttonIds = { -1, -1 };
    private readonly int[] fingerIds = { -1, -1 };
    private readonly bool[] seen = new bool[2];
    private readonly long[][] snapshots = new long[2][];
    private bool ready;
    private string status = "G3 input probe: starting";

    private void Start()
    {
        try
        {
            bridge = new AndroidJavaClass("org.gosrecomp.unitybridge.NativeBridge");
            if (bridge.CallStatic<int>("nativeG3InputVersion") != 1 ||
                bridge.CallStatic<bool>("nativeGameReady"))
                throw new InvalidOperationException("G3 diagnostic ABI or gameReady mismatch");
            // Additive source-informed named lifecycle, independently versioned
            // from the existing diagnostic and device-proven touch contracts.
            if (bridge.CallStatic<int>("nativeG3NamedLifecycleVersion") != 1)
                throw new InvalidOperationException("G3 named lifecycle JNI extension missing");
            if (!bridge.CallStatic<bool>("nativeG3ResetButtons"))
                throw new InvalidOperationException("G3 reset rejected (thread ownership)");
            buttonIds[0] = bridge.CallStatic<int>("nativeG3RegisterButton", buttonNames[0]);
            buttonIds[1] = bridge.CallStatic<int>("nativeG3RegisterButton", buttonNames[1]);
            if (buttonIds[0] < 0 || buttonIds[1] < 0 || buttonIds[0] == buttonIds[1])
                throw new InvalidOperationException("Native registration rejected");
            ready = true;
            status = "G3 source-informed button probe. NOT GAMEPLAY.";
        }
        catch (Exception ex)
        {
            ready = false;
            status = "G3 probe start failed. See Unity logcat.";
            Debug.LogError("GoSG3InputProbe: " + ex);
        }
    }

    private void Update()
    {
        if (!ready) return;
        try
        {
            // Exactly one BeginFrame call per Unity Update; Time.time is the
            // same managed clock whose native getter identity was verified.
            if (!bridge.CallStatic<bool>("nativeG3BeginFrame", Time.frameCount, Time.time))
                throw new InvalidOperationException("G3 native frame clock rejected");
            seen[0] = false;
            seen[1] = false;
            for (int i = 0; i < Input.touchCount; ++i)
            {
                Touch t = Input.GetTouch(i);
                int slot = FindFinger(t.fingerId);
                if (slot < 0 && t.phase == TouchPhase.Began)
                {
                    slot = FindFreeSlot();
                    if (slot >= 0)
                    {
                        if (bridge.CallStatic<bool>("nativeG3NamedButtonDown", buttonNames[slot]))
                            fingerIds[slot] = t.fingerId;
                        else
                            throw new InvalidOperationException("G3 native button down rejected");
                    }
                }
                if (slot < 0) continue;
                seen[slot] = true;
                if (t.phase == TouchPhase.Ended)
                    ReleaseSlot(slot, false);
                else if (t.phase == TouchPhase.Canceled)
                    ReleaseSlot(slot, true);
            }
            for (int slot = 0; slot < 2; ++slot)
            {
                if (fingerIds[slot] >= 0 && !seen[slot]) ReleaseSlot(slot, true);
                snapshots[slot] = bridge.CallStatic<long[]>("nativeG3ButtonSnapshot", buttonIds[slot]);
                if (snapshots[slot] == null || snapshots[slot].Length != 11)
                    throw new InvalidOperationException("G3 native snapshot layout mismatch");
            }
            status = "G3 input MODEL (NOT GAMEPLAY)\n" +
                     "Left: " + Summary(snapshots[0]) + "\n" +
                     "Right: " + Summary(snapshots[1]);
        }
        catch (Exception ex)
        {
            ready = false;
            status = "G3 input probe stopped. See Unity logcat.";
            Debug.LogError("GoSG3InputProbe Update: " + ex);
            CancelAll();
        }
    }

    private int FindFinger(int id)
    {
        for (int slot = 0; slot < 2; ++slot) if (fingerIds[slot] == id) return slot;
        return -1;
    }
    private int FindFreeSlot()
    {
        for (int slot = 0; slot < 2; ++slot) if (fingerIds[slot] < 0) return slot;
        return -1;
    }
    private void ReleaseSlot(int slot, bool canceled)
    {
        if (fingerIds[slot] < 0) return;
        // Source-informed SetButtonExit clears without a synthetic UP edge.
        string operation = canceled ? "nativeG3NamedButtonExit" : "nativeG3NamedButtonUp";
        if (!bridge.CallStatic<bool>(operation, buttonNames[slot]))
            throw new InvalidOperationException("G3 named button " + operation + " rejected");
        fingerIds[slot] = -1;
    }
    private static string Summary(long[] s)
    {
        return "pressed=" + s[1] + " down=" + s[2] + " up=" + s[3] +
               " frame=" + s[6] + " reject=" + s[8];
    }
    private void CancelAll()
    {
        fingerIds[0] = -1;
        fingerIds[1] = -1;
        if (bridge != null)
        {
            try { bridge.CallStatic<int>("nativeG3CancelButtons"); }
            catch (Exception ex) { Debug.LogWarning("G3 cancel: " + ex); }
        }
    }
    private void OnApplicationPause(bool paused) { if (paused) CancelAll(); }
    private void OnApplicationFocus(bool focused) { if (!focused) CancelAll(); }
    private void OnDestroy()
    {
        CancelAll();
        if (bridge != null)
        {
            try { bridge.CallStatic<bool>("nativeG3ResetButtons"); }
            catch (Exception ex) { Debug.LogWarning("G3 reset: " + ex); }
            bridge.Dispose();
            bridge = null;
        }
        ready = false;
    }
    private void OnGUI()
    {
        GUIStyle style = new GUIStyle(GUI.skin.box);
        style.wordWrap = true;
        style.fontSize = Mathf.Clamp(Screen.width / 28, 16, 38);
        style.normal.textColor = Color.white;
        GUI.Box(new Rect(10f, Screen.height * 0.42f, Screen.width - 20f,
                         Mathf.Min(180f, Screen.height * 0.3f)), status, style);
    }
#endif
}
