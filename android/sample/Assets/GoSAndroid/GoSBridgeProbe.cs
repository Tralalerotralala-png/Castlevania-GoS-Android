using System;
using UnityEngine;

/// <summary>
/// Single-finger Unity 2020.3 Android/JNI input diagnostic. Not game code.
/// Shows accepted/rejected native touch counts on the physical phone.
/// </summary>
public sealed class GoSBridgeProbe : MonoBehaviour
{
#if UNITY_ANDROID && !UNITY_EDITOR
    private AndroidJavaClass bridge;
    private bool valid;
    private int trackedFingerId = -1;
    private Vector2 lastPosition;
    private string status = "GoS bridge: starting...";
    private string lastRejection = "none";
    private float nextSnapshotTime;
    private float nextWarningTime;
    private bool snapshotErrorLogged;
#endif

    private void Start()
    {
#if UNITY_ANDROID && !UNITY_EDITOR
        try
        {
            bridge = new AndroidJavaClass("org.gosrecomp.unitybridge.NativeBridge");
            int abi = bridge.CallStatic<int>("nativeAbiVersion");
            int touchContract = bridge.CallStatic<int>("nativeTouchContractVersion");
            bool gameReady = bridge.CallStatic<bool>("nativeGameReady");
            valid = abi == 1 && touchContract == 1 && !gameReady;
            Debug.Log("GoS bridge host check: ABI=" + abi + "; touchContract=" +
                      touchContract + "; gameReady=" + gameReady);
            if (!valid)
            {
                status = "GoS bridge: ABI mismatch. See Unity logcat.";
                Debug.LogError("GoS bridge ABI contract mismatch");
            }
            else
            {
                RefreshSnapshot();
            }
        }
        catch (Exception ex)
        {
            valid = false;
            status = "GoS bridge initialization failed. See Unity logcat.";
            Debug.LogError("GoS bridge load failed: " + ex);
        }
#else
        Debug.Log("GoS bridge check requires an Android Unity player; no game runtime present.");
#endif
    }

    private void Update()
    {
#if UNITY_ANDROID && !UNITY_EDITOR
        if (!valid) return;

        // The native contract has exactly ONE active pointer. Unity's touch
        // array may reorder when another finger is placed on the screen.
        if (trackedFingerId >= 0)
        {
            bool found = false;
            for (int i = 0; i < Input.touchCount; ++i)
            {
                Touch touch = Input.GetTouch(i);
                if (touch.fingerId != trackedFingerId) continue;
                found = true;
                lastPosition = touch.position;
                if (touch.phase == TouchPhase.Ended)
                {
                    SendTouch(1, trackedFingerId, lastPosition);
                    trackedFingerId = -1;
                }
                else if (touch.phase == TouchPhase.Canceled || touch.phase == TouchPhase.Began)
                {
                    // An unexpected new Begin for the same ID must not leave
                    // the native pointer stuck; allow a fresh Begin below.
                    SendTouch(3, trackedFingerId, lastPosition);
                    trackedFingerId = -1;
                }
                else if (touch.phase == TouchPhase.Moved)
                {
                    SendTouch(2, trackedFingerId, lastPosition);
                }
                // Stationary does not need a native transition.
                break;
            }
            if (!found)
            {
                // Some devices remove an interrupted touch without delivering
                // Ended/Canceled. Explicitly release the native pointer.
                SendTouch(3, trackedFingerId, lastPosition);
                trackedFingerId = -1;
            }
        }

        // Only start a gesture after observing its Begin. Do not forward
        // unrelated or orphaned Move/End events into the strict native ABI.
        if (trackedFingerId < 0)
        {
            for (int i = 0; i < Input.touchCount; ++i)
            {
                Touch touch = Input.GetTouch(i);
                if (touch.phase != TouchPhase.Began) continue;
                if (touch.fingerId < 0 || touch.fingerId > 31)
                {
                    lastRejection = "Unity finger ID outside native 0..31: " + touch.fingerId;
                    Debug.LogWarning("GoS unsupported touch ID: " + touch.fingerId);
                    break;
                }
                if (SendTouch(0, touch.fingerId, touch.position))
                {
                    trackedFingerId = touch.fingerId;
                    lastPosition = touch.position;
                }
                break;
            }
        }

        if (Time.unscaledTime >= nextSnapshotTime)
        {
            RefreshSnapshot();
            nextSnapshotTime = Time.unscaledTime + 0.5f;
        }
#endif
    }

#if UNITY_ANDROID && !UNITY_EDITOR
    private bool SendTouch(int phase, int fingerId, Vector2 position)
    {
        if (!valid || bridge == null) return false;
        try
        {
            bool accepted = bridge.CallStatic<bool>("nativeRecordTouch",
                                                    phase, fingerId, position.x, position.y);
            if (!accepted)
            {
                lastRejection = "phase=" + phase + " finger=" + fingerId +
                                " x=" + position.x.ToString("F0") +
                                " y=" + position.y.ToString("F0");
                if (Time.unscaledTime >= nextWarningTime)
                {
                    Debug.LogWarning("GoS native touch rejected: " + lastRejection);
                    nextWarningTime = Time.unscaledTime + 1f;
                }
                RefreshSnapshot();
            }
            return accepted;
        }
        catch (Exception ex)
        {
            valid = false;
            status = "GoS JNI touch error. See Unity logcat.";
            Debug.LogError("GoS native touch JNI failed: " + ex);
            return false;
        }
    }

    private void RefreshSnapshot()
    {
        if (bridge == null || !valid) return;
        try
        {
            // ABI: [down, up, move, cancel, rejected, active, xMilli, yMilli].
            long[] s = bridge.CallStatic<long[]>("nativeTouchSnapshot");
            if (s == null || s.Length != 8)
                throw new InvalidOperationException("Expected eight touch counters");
            status = "GoS Unity Android bridge (NOT a game)\n" +
                     "DOWN " + s[0] + "  UP " + s[1] +
                     "  MOVE " + s[2] + "  CANCEL " + s[3] + "\n" +
                     "REJECT " + s[4] + "  ACTIVE " + s[5] + "\n" +
                     "Last rejected: " + lastRejection;
            // Positive evidence in logcat once per changed count is optional;
            // the phone overlay is the primary diagnostic.
        }
        catch (Exception ex)
        {
            status = "GoS bridge ABI OK; counters unavailable (" +
                     ex.GetType().Name + "). See Unity logcat.";
            if (!snapshotErrorLogged)
            {
                Debug.LogWarning("GoS nativeTouchSnapshot unavailable: " + ex);
                snapshotErrorLogged = true;
            }
        }
    }

    private void CancelTrackedTouch()
    {
        if (trackedFingerId < 0) return;
        SendTouch(3, trackedFingerId, lastPosition);
        trackedFingerId = -1;
    }
#endif

    private void OnGUI()
    {
#if UNITY_ANDROID && !UNITY_EDITOR
        GUIStyle box = new GUIStyle(GUI.skin.box);
        box.alignment = TextAnchor.UpperLeft;
        box.wordWrap = true;
        box.fontSize = Mathf.Clamp(Screen.width / 28, 16, 38);
        box.normal.textColor = Color.white;
        GUI.Box(new Rect(10, 10, Screen.width - 20,
                         Mathf.Min(240f, Screen.height * 0.32f)), status, box);
#endif
    }

    private void OnApplicationPause(bool paused)
    {
#if UNITY_ANDROID && !UNITY_EDITOR
        if (paused) CancelTrackedTouch();
#endif
    }

    private void OnDestroy()
    {
#if UNITY_ANDROID && !UNITY_EDITOR
        CancelTrackedTouch();
        if (bridge != null) bridge.Dispose();
        bridge = null;
        valid = false;
#endif
    }
}
