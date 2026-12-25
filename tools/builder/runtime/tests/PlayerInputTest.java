package org.gosrecomp.bootstrap;
import android.view.InputDevice;
import android.view.KeyEvent;
import android.media.MediaExtractor;
import android.media.MediaCodec;
import android.media.MediaFormat;
import com.unity3d.player.UnityPlayerActivity;

public class PlayerInputTest {
    public static void main(String[] args) throws Exception {
        GamePlayerActivity player = new GamePlayerActivity();
        for (int source : new int[]{InputDevice.SOURCE_GAMEPAD, InputDevice.SOURCE_KEYBOARD,
                InputDevice.SOURCE_TOUCHSCREEN, InputDevice.SOURCE_JOYSTICK}) {
            for (int key : new int[]{KeyEvent.KEYCODE_BACK, KeyEvent.KEYCODE_BUTTON_A}) {
                for (int action : new int[]{KeyEvent.ACTION_DOWN, KeyEvent.ACTION_UP}) {
                    KeyEvent event = new KeyEvent(1, 2, action, key, 0, 0, 5, 7, 0, source);
                    boolean map = source == InputDevice.SOURCE_GAMEPAD && key == KeyEvent.KEYCODE_BACK;
                    if (!player.dispatchKeyEvent(event)) throw new AssertionError("dispatch");
                    KeyEvent got = UnityPlayerActivity.last;
                    if (got.getKeyCode() != (map ? KeyEvent.KEYCODE_BUTTON_SELECT : key)
                            || got.getSource() != source || got.getAction() != action
                            || got.getDeviceId() != 5 || got.getScanCode() != 7
                            || (!map && got != event)) throw new AssertionError("key");
                }
            }
        }
        System.out.println("PASS 16 controller input cases");
        MediaExtractor reader = new MediaExtractor();
        reader.setDataSource(args[0]);
        MediaFormat format = reader.getTrackFormat(0);
        reader.selectTrack(0);
        MediaCodec decoder = MediaCodec.createDecoderByType(format.getString(MediaFormat.KEY_MIME));
        decoder.configure(format, null, null, 0);
        decoder.start();
        MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
        boolean sent = false;
        int frames = 0;
        try {
            for(int i=0; i<200; i++) {
                int in = sent ? -1 : decoder.dequeueInputBuffer(10000);
                if (in >= 0) {
                    int len = reader.readSampleData(decoder.getInputBuffer(in), 0);
                    sent = len < 0;
                    decoder.queueInputBuffer(in, 0, Math.max(len,0), 0, sent ? MediaCodec.BUFFER_FLAG_END_OF_STREAM : 0);
                    if (!sent) reader.advance();
                }
                int out = decoder.dequeueOutputBuffer(info, 10000);
                if(out < 0) continue;
                if(info.size > 0) frames++;
                decoder.releaseOutputBuffer(out,false);
                if((info.flags & MediaCodec.BUFFER_FLAG_END_OF_STREAM) != 0) {
                    if(frames != 1) throw new AssertionError("frame count " + frames);
                    System.out.println("PASS single frame to EOS " + format.getLong(MediaFormat.KEY_DURATION));
                    return;
                }
            }
            throw new AssertionError("decoder timeout");
        } finally { decoder.stop(); decoder.release(); reader.release(); }
    }
}
