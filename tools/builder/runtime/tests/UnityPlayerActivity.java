// Test receiver only. Never package this class with the production player.
package com.unity3d.player;
import android.view.KeyEvent;
public class UnityPlayerActivity {
    public static KeyEvent last;
    public boolean dispatchKeyEvent(KeyEvent event) { last = event; return true; }
}
