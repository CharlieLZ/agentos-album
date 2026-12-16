package com.charlie.agentos.album;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;

public class BootReceiver extends BroadcastReceiver {
    @Override
    public void onReceive(Context context, Intent intent) {
        if (context == null) return;
        if (PrefsStore.isAutoSyncEnabled(context)) {
            AlbumSyncService.ensureRunning(context);
        }
    }
}
