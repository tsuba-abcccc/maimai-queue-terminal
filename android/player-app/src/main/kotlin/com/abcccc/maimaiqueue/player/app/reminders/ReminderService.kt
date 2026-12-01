package com.abcccc.maimaiqueue.player.app.reminders

import android.Manifest
import android.app.Notification
import android.app.NotificationManager
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.os.Build
import android.os.IBinder
import androidx.core.app.NotificationCompat
import androidx.core.app.NotificationManagerCompat
import androidx.core.content.ContextCompat
import com.abcccc.maimaiqueue.player.AccountRegistration
import com.abcccc.maimaiqueue.player.OngoingNotification
import com.abcccc.maimaiqueue.player.PlayerApiException
import com.abcccc.maimaiqueue.player.PlayerProfile
import com.abcccc.maimaiqueue.player.RegistrationPlace
import com.abcccc.maimaiqueue.player.ReminderButton
import com.abcccc.maimaiqueue.player.QueueActionMode
import com.abcccc.maimaiqueue.player.Reminder
import com.abcccc.maimaiqueue.player.ReminderSession
import com.abcccc.maimaiqueue.player.Reminders
import com.abcccc.maimaiqueue.player.TestNotice
import com.abcccc.maimaiqueue.player.app.R
import com.abcccc.maimaiqueue.player.app.appGraph
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch

/**
 * 排队提醒 while the player has a registration (design 3.5, 3.6, 4.4): a foreground service
 * with the ongoing notification, which reads the account's status lightly — every 15 seconds,
 * every 5 seconds once the registration is in the next group or playing (internal rule, not told
 * to players) — and posts the reminders that reading brings. It stops when the player has no
 * registration any more, signs out, or switches reminders off.
 *
 * The app starts it when it sees a registration while open: from Android 12 on, an app in the
 * background may not start a foreground service itself (design 3.5).
 */
class ReminderService : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private var loop: Job? = null

    /** A test of the terminal is shown ([TestNotice]). */
    private var testing = false

    /** What the ongoing notification says, until the next reading. */
    private var lastOngoing = OngoingNotification("maimai Q", "")

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopReminding(removeNotification = true)
            return START_NOT_STICKY
        }
        startInForeground(lastOngoing)
        if (loop?.isActive != true) loop = scope.launch { run() }
        return START_STICKY
    }

    override fun onDestroy() {
        scope.cancel()
        super.onDestroy()
    }

    private suspend fun run() {
        val graph = appGraph
        var registrations: List<AccountRegistration> = emptyList()
        var terminalOnline = true
        var profile: PlayerProfile? = null
        var profileReadAt = 0L
        var since: String? = null
        var session: ReminderSession? = null
        var sessionOrigin: String? = null
        while (scope.isActive) {
            val venue = graph.preferences.currentVenue()
            if (venue == null || graph.tokens.read(venue.origin) == null || !graph.preferences.remindersEnabled) {
                stopReminding(removeNotification = true)
                return
            }
            val api = graph.api(venue.origin)
            var wait = NORMAL_INTERVAL_MS
            try {
                val now = System.currentTimeMillis()
                if (profile == null || now - profileReadAt > PROFILE_REFRESH_MS) {
                    val account = api.readAccount()
                    profile = account.profile
                    profileReadAt = now
                }
                if (session == null || sessionOrigin != venue.origin) {
                    sessionOrigin = venue.origin
                    session = ReminderSession(
                        official = { graph.preferences.reminderMemory(venue.origin) },
                        saveOfficial = { graph.preferences.saveReminderMemory(venue.origin, it) }
                    )
                }
                val status = api.readStatus(since, session.memory.lastEventCursor)
                since = status.version
                // The player's settings may have been changed in the test: read again with the next.
                if (session.reading(status.testData)) profileReadAt = 0L
                testing = session.testing
                // What a test said no longer holds once it is over, also one that ended while the
                // reminders did not run.
                if (!testing) cancelTestReminders()
                val memory = session.memory
                terminalOnline = status.terminalOnline
                status.registrations?.let { registrations = it }
                val decision = Reminders.decide(
                    memory = memory,
                    registrations = registrations,
                    events = status.events,
                    latestEventCursor = status.latestEventCursor,
                    settings = profile!!.notifications,
                    nowMillis = System.currentTimeMillis(),
                    notices = status.notices,
                    noticesSupported = status.noticesSupported
                )
                session.decided(decision.memory, registrations)
                decision.cancelled.forEach { tag -> NotificationManagerCompat.from(this).cancel(tag, reminderId()) }
                decision.reminders.forEach(::post)
                val shown = registrations.firstOrNull()
                if (session.over(registrations)) {
                    stopReminding(removeNotification = true)
                    return
                }
                startInForeground(
                    if (shown == null) {
                        OngoingNotification(TestNotice.NOTIFICATION, TestNotice.REGISTRATION_HIDDEN)
                    } else {
                        Reminders.ongoing(shown, terminalOnline, System.currentTimeMillis())
                    }
                )
                if (registrations.any { it.nextGroup || it.position == RegistrationPlace.PLAYING }) wait = CLOSE_INTERVAL_MS
            } catch (error: PlayerApiException) {
                when (error.status) {
                    401 -> {
                        // 登录已失效 (design 3.4): the reminders stop, the notification says why.
                        startInForeground(OngoingNotification(SIGNED_OUT, ""))
                        stopReminding(removeNotification = false)
                        return
                    }
                    429 -> wait = (error.retryAfterSeconds ?: 30) * 1000L
                }
            } catch (_: Exception) {
                // No answer: the last notification stays and the next reading comes as usual.
            }
            delay(wait)
        }
    }

    private fun build(ongoing: OngoingNotification): Notification =
        NotificationCompat.Builder(this, NotificationChannels.QUEUEING)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(ongoing.title)
            .setContentText(ongoing.text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(ongoing.text))
            .setOngoing(true)
            .setSubText(TestNotice.NOTIFICATION.takeIf { testing })
            .setOnlyAlertOnce(true)
            .setSilent(true)
            .setContentIntent(NotificationTaps.queue(this))
            .addAction(0, "查看排队状态", NotificationTaps.queue(this))
            .apply {
                // The card's third round button; it opens the app, it does not act from here (design 4.4).
                val action = ongoing.action
                val label = ongoing.actionLabel
                if (action != null && label != null) addAction(0, label, NotificationTaps.ownAction(this@ReminderService, action))
                if (ongoing.scansToCheckIn) addAction(0, Reminders.SCAN_CHECK_IN, NotificationTaps.scan(this@ReminderService))
                ongoing.progress?.let { setProgress(PROGRESS_MAX, (it * PROGRESS_MAX).toInt(), false) }
            }
            .build()

    private fun startInForeground(ongoing: OngoingNotification) {
        lastOngoing = ongoing
        val notification = build(ongoing)
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
            startForeground(ONGOING_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        } else {
            startForeground(ONGOING_ID, notification)
        }
    }

    private fun post(reminder: Reminder) {
        if (!canNotify(this)) return
        val notification = NotificationCompat.Builder(this, NotificationChannels.of(reminder.kind))
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(reminder.title)
            .setContentText(reminder.text)
            .setStyle(NotificationCompat.BigTextStyle().bigText(reminder.text))
            .setSubText(TestNotice.NOTIFICATION.takeIf { testing })
            .setPriority(NotificationCompat.PRIORITY_HIGH)
            .setCategory(NotificationCompat.CATEGORY_REMINDER)
            .setAutoCancel(true)
            .setSilent(reminder.quiet)
            .setContentIntent(NotificationTaps.queue(this))
            .apply {
                when (reminder.button) {
                    ReminderButton.SCAN_TO_CHECK_IN ->
                        addAction(0, Reminders.SCAN_CHECK_IN, NotificationTaps.scan(this@ReminderService))
                    ReminderButton.CANCEL_TEMPORARY_LEAVE -> addAction(
                        0,
                        "取消暂时离开",
                        NotificationTaps.ownAction(this@ReminderService, QueueActionMode.CANCEL_TEMPORARY_LEAVE)
                    )
                    null -> Unit
                }
            }
            .build()
        try {
            // A later one of the same tag takes the place of the earlier one.
            NotificationManagerCompat.from(this).notify(reminder.tag, reminderId(), notification)
        } catch (_: SecurityException) {
            // The permission was withdrawn meanwhile.
        }
    }

    private fun reminderId(): Int = if (testing) TEST_REMINDER_ID else REMINDER_ID

    private fun cancelTestReminders() {
        val notifications = getSystemService(NotificationManager::class.java)
        notifications.activeNotifications.filter { it.id == TEST_REMINDER_ID }
            .forEach { notifications.cancel(it.tag, it.id) }
    }

    private fun stopReminding(removeNotification: Boolean) {
        stopForeground(if (removeNotification) STOP_FOREGROUND_REMOVE else STOP_FOREGROUND_DETACH)
        stopSelf()
    }

    companion object {
        private const val ONGOING_ID = 1
        private const val REMINDER_ID = 2
        private const val TEST_REMINDER_ID = 3
        private const val PROGRESS_MAX = 1000
        private const val NORMAL_INTERVAL_MS = 15_000L
        private const val CLOSE_INTERVAL_MS = 5_000L
        private const val PROFILE_REFRESH_MS = 10 * 60_000L
        private const val ACTION_STOP = "com.abcccc.maimaiqueue.player.STOP_REMINDERS"

        /** 登录已失效 (design 3.4, a new sentence of the copy table). */
        const val SIGNED_OUT = "登录已失效，请重新登录。"

        /** Whether the system lets the app post notifications (Android 13 asks for it). */
        fun canNotify(context: Context): Boolean =
            Build.VERSION.SDK_INT < Build.VERSION_CODES.TIRAMISU ||
                ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) ==
                PackageManager.PERMISSION_GRANTED

        /** Starts reminding; call it while the app is in the foreground. */
        fun start(context: Context) {
            ContextCompat.startForegroundService(context, Intent(context, ReminderService::class.java))
        }

        fun stop(context: Context) {
            context.startService(Intent(context, ReminderService::class.java).setAction(ACTION_STOP))
        }
    }
}
