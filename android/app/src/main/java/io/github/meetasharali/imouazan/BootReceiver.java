package io.github.meetasharali.imouazan;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

/** Starts the azan service again after the phone restarts or the app is updated. */
public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        String a = intent.getAction();
        if (Intent.ACTION_BOOT_COMPLETED.equals(a) || Intent.ACTION_MY_PACKAGE_REPLACED.equals(a)) {
            try {
                AzanService.start(context);
            } catch (Exception ignored) {
                // some phones block background starts; the service starts when the app is opened
            }
        }
    }
}
