package org.gosrecomp.local;

import android.app.Activity;
import android.app.Application;
import org.gosrecomp.bootstrap.GameRuntimePolicy;
import android.system.ErrnoException;
import android.system.Os;
import java.io.File;

public final class GameApplication extends Application {
    @Override public void onCreate() {
        super.onCreate();
        GameRuntimePolicy.stage("application_create");
        try {
            File image = new File(getFilesDir(), "UnityFramework");
            Os.setenv("GOSR_GAME_IMAGE", image.getAbsolutePath(), true);
            GameRuntimePolicy.stage("game_image_environment_set");
        } catch (ErrnoException e) {
            throw new IllegalStateException("Could not select the packaged game image", e);
        }
        GameRuntimePolicy.install(this);
    }

    public static void setPreparing(Activity activity, boolean active) {
        GameRuntimePolicy.setPreparing(activity, active);
    }
}
