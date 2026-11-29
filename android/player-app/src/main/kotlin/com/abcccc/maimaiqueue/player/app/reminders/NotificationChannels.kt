package com.abcccc.maimaiqueue.player.app.reminders

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context

/**
 * The two kinds of notification (design 4.5), which the player can set apart in the system's
 * settings: the ongoing one is silent, reminders sound, vibrate and show on the lock screen.
 */
object NotificationChannels {
    const val QUEUEING = "queueing"
    const val REMINDERS = "reminders"

    fun create(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        manager.createNotificationChannel(
            NotificationChannel(QUEUEING, "排队中", NotificationManager.IMPORTANCE_LOW).apply {
                setShowBadge(false)
                enableVibration(false)
                setSound(null, null)
            }
        )
        manager.createNotificationChannel(
            NotificationChannel(REMINDERS, "排队提醒", NotificationManager.IMPORTANCE_HIGH).apply {
                enableVibration(true)
                lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            }
        )
    }
}
