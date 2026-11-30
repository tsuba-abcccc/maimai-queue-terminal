package com.abcccc.maimaiqueue.player.app.reminders

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.Context
import com.abcccc.maimaiqueue.player.NotificationKind

/**
 * The ongoing notification and the four kinds of 排队通知, which the player can set apart in the
 * system's settings under the names of the app's own (docs/plans/notifications-plan-2026-11.md):
 * the ongoing one is silent, the others sound, vibrate and show on the lock screen.
 */
object NotificationChannels {
    const val QUEUEING = "queueing"

    /** 排队提醒, the one kind of 1.1.0; the four take its place. */
    private const val REMINDERS_OF_1_1_0 = "reminders"

    fun of(kind: NotificationKind): String = when (kind) {
        NotificationKind.TURN -> "turn"
        NotificationKind.CHECK_IN -> "check_in"
        NotificationKind.REGISTRATION -> "registration"
        NotificationKind.VENUE -> "venue"
    }

    fun create(context: Context) {
        val manager = context.getSystemService(NotificationManager::class.java) ?: return
        manager.createNotificationChannel(
            NotificationChannel(QUEUEING, "排队中", NotificationManager.IMPORTANCE_LOW).apply {
                setShowBadge(false)
                enableVibration(false)
                setSound(null, null)
            }
        )
        NotificationKind.entries.forEach { kind ->
            manager.createNotificationChannel(
                NotificationChannel(of(kind), kind.title, NotificationManager.IMPORTANCE_HIGH).apply {
                    enableVibration(true)
                    lockscreenVisibility = Notification.VISIBILITY_PUBLIC
                }
            )
        }
        manager.deleteNotificationChannel(REMINDERS_OF_1_1_0)
    }
}
