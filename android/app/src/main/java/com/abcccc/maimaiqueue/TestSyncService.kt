package com.abcccc.maimaiqueue

import android.app.Service
import android.content.Intent
import android.os.IBinder

/**
 * Runs along with a test, only to hear that the app was swiped away: the activity is not told
 * (seen on Android 15), and the players would stay on the test's data until the server gives it up.
 */
class TestSyncService : Service() {
    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        // Started anew by the system without a test: there is nothing to hear about.
        if (!TestSync.running) stopSelf()
        return START_NOT_STICKY
    }

    override fun onTaskRemoved(rootIntent: Intent?) {
        TestSync.endWithApp(this)
    }
}
