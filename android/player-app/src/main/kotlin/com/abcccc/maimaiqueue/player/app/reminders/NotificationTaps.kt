package com.abcccc.maimaiqueue.player.app.reminders

import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import com.abcccc.maimaiqueue.player.QueueActionMode
import com.abcccc.maimaiqueue.player.app.MainActivity

/** What a tap in the notification bar opens (design 4.4): the queue tab, and maybe a sheet of the own registration. */
data class NotificationTap(val action: QueueActionMode?, val scan: Boolean = false, val at: Long = System.nanoTime())

/**
 * The taps of the ongoing notification and of the reminders. A button only opens the app; nothing
 * is sent to the terminal from the notification bar (design 4.4).
 */
object NotificationTaps {
    private const val EXTRA_OPEN_QUEUE = "com.abcccc.maimaiqueue.player.OPEN_QUEUE"
    private const val EXTRA_OWN_ACTION = "com.abcccc.maimaiqueue.player.OWN_ACTION"
    private const val EXTRA_SCAN = "com.abcccc.maimaiqueue.player.SCAN"

    /** 查看排队状态, and a tap on a notification itself. */
    fun queue(context: Context): PendingIntent = activity(context, REQUEST_QUEUE, Intent().putExtra(EXTRA_OPEN_QUEUE, true))

    /** The second button of the ongoing notification. */
    fun ownAction(context: Context, mode: QueueActionMode): PendingIntent =
        activity(context, REQUEST_OWN_ACTION, Intent().putExtra(EXTRA_OPEN_QUEUE, true).putExtra(EXTRA_OWN_ACTION, mode.wire))

    /** 扫码签到: the camera. */
    fun scan(context: Context): PendingIntent =
        activity(context, REQUEST_SCAN, Intent().putExtra(EXTRA_OPEN_QUEUE, true).putExtra(EXTRA_SCAN, true))

    /** The tap [intent] carries; null for any other start, and for a start from the recent apps. */
    fun read(intent: Intent?): NotificationTap? {
        if (intent == null || !intent.getBooleanExtra(EXTRA_OPEN_QUEUE, false)) return null
        if (intent.flags and Intent.FLAG_ACTIVITY_LAUNCHED_FROM_HISTORY != 0) return null
        return NotificationTap(
            QueueActionMode.fromWire(intent.getStringExtra(EXTRA_OWN_ACTION)),
            scan = intent.getBooleanExtra(EXTRA_SCAN, false)
        )
    }

    private fun activity(context: Context, request: Int, extras: Intent): PendingIntent = PendingIntent.getActivity(
        context,
        request,
        Intent(context, MainActivity::class.java).putExtras(extras).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
    )

    private const val REQUEST_QUEUE = 0
    private const val REQUEST_OWN_ACTION = 1
    private const val REQUEST_SCAN = 2
}
