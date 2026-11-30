package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import java.time.ZoneId

// 排队提醒 (design 3.6) and the ongoing notification (design 4.4): what the app posts while its
// player has a registration, worked out from the account's status (GET /api/player-account/status).
// The sentences are those of the copy table (docs/plans/player-app-copy.md, 2.6) and, where
// the design says 沿用, the website's own.

/** A reminder to post once. [key] says what it is about, so that it is never posted twice. */
data class Reminder(
    val key: String,
    /** QUEUE_CHANGES, PLAYING_POSITION, ONLINE_CHECK_IN, ABSENCE or MACHINE_STATUS. */
    val category: String,
    val title: String,
    val text: String,
    val registrationId: String?
)

/**
 * What the app remembers between readings (kept on the phone): the events already handled and
 * which registrations were already reminded in their current round.
 */
data class ReminderMemory(
    /** The cursor of the last event handled; null before the first reading. */
    val lastEventCursor: Long? = null,
    /** The latest event ids handled, newest last. */
    val handledEventIds: List<String> = emptyList(),
    /** Registrations reminded of 即将轮到 in this round (cleared once they have played). */
    val nextGroupReminded: Set<String> = emptySet(),
    /** Registrations in a playing position that were reminded (cleared when they leave it). */
    val playingReminded: Set<String> = emptySet(),
    /** Online registrations reminded that their time to check in runs out. */
    val checkInReminded: Set<String> = emptySet()
) {
    fun toJson(): JSONObject = JSONObject()
        .put("last_event_cursor", lastEventCursor ?: JSONObject.NULL)
        .put("handled_event_ids", JSONArray(handledEventIds))
        .put("next_group_reminded", JSONArray(nextGroupReminded.sorted()))
        .put("playing_reminded", JSONArray(playingReminded.sorted()))
        .put("check_in_reminded", JSONArray(checkInReminded.sorted()))

    companion object {
        fun fromJson(source: JSONObject?): ReminderMemory = if (source == null) ReminderMemory() else ReminderMemory(
            lastEventCursor = source.long("last_event_cursor"),
            handledEventIds = source.array("handled_event_ids")?.strings().orEmpty(),
            nextGroupReminded = source.array("next_group_reminded")?.strings().orEmpty().toSet(),
            playingReminded = source.array("playing_reminded")?.strings().orEmpty().toSet(),
            checkInReminded = source.array("check_in_reminded")?.strings().orEmpty().toSet()
        )
    }
}

/** The ongoing notification while a registration is in the queue. */
data class OngoingNotification(
    val title: String,
    val text: String,
    /** 0–1 with the two ends' labels, or null where the notification shows no progress. */
    val progress: Double? = null,
    val progressStart: String? = null,
    val progressEnd: String? = null,
    /**
     * The second button (design 4.4): the third round button of 我的排队, which opens its sheet in
     * the app; null where the notification has only 查看排队状态.
     */
    val action: QueueActionMode? = null,
    val actionLabel: String? = null,
    /** 扫码签到 while the registration waits to check in: opens the camera (U47). */
    val scansToCheckIn: Boolean = false
)

object Reminders {
    /** Internal rule, not told to players: the check-in reminder comes with this much time left. */
    const val CHECK_IN_REMINDER_BEFORE_MS = 10 * 60_000L
    private const val KEPT_EVENT_IDS = 200

    /** The categories of the profile's 排队通知 that are on; none while the master switch is off. */
    fun enabledCategories(settings: NotificationSettings): Set<String> {
        if (!settings.enabled) return emptySet()
        return buildSet {
            if (settings.queueChanges) add("QUEUE_CHANGES")
            if (settings.playingPosition) add("PLAYING_POSITION")
            if (settings.onlineCheckIn) add("ONLINE_CHECK_IN")
            if (settings.absence) add("ABSENCE")
            if (settings.machineStatus) add("MACHINE_STATUS")
        }
    }

    /**
     * The reminders a reading brings, and the memory after it. [registrations] are the account's
     * registrations now; [events] the account's events after [ReminderMemory.lastEventCursor].
     * Events from [ownSources] (the app's own commands) are not reminded: the result banner has
     * told the player already. On the first reading the events are only noted, so that an older
     * event is not reminded late.
     */
    fun decide(
        memory: ReminderMemory,
        registrations: List<AccountRegistration>,
        events: List<AccountEvent>,
        latestEventCursor: Long,
        settings: NotificationSettings,
        nickname: String,
        nowMillis: Long,
        zone: ZoneId = ZoneId.systemDefault(),
        ownSources: Set<String> = setOf(OWN_OPERATION_SOURCE)
    ): Pair<List<Reminder>, ReminderMemory> {
        val enabled = enabledCategories(settings)
        val reminders = mutableListOf<Reminder>()
        val ids = registrations.map { it.registrationId }.toSet()
        val nextGroup = memory.nextGroupReminded.filter { it in ids }.toMutableSet()
        val playing = memory.playingReminded.filter { it in ids }.toMutableSet()
        val checkIn = memory.checkInReminded.filter { it in ids }.toMutableSet()

        for (registration in registrations) {
            val id = registration.registrationId
            if (registration.position == RegistrationPlace.PLAYING) {
                // A round: reminded once on entering; 即将轮到 counts again after it.
                nextGroup -= id
                if (id !in playing) {
                    playing += id
                    if ("PLAYING_POSITION" in enabled) {
                        reminders += Reminder(
                            "playing:$id:${registration.playingStartedAt ?: 0}",
                            "PLAYING_POSITION",
                            "现在轮到本人游玩",
                            "这份登记已进入游玩位置 ${registration.machineId}。请前往 ${registration.machineName}。",
                            id
                        )
                    }
                }
                continue
            }
            playing -= id
            if (registration.nextGroup && registration.position == RegistrationPlace.WAITING && id !in nextGroup) {
                nextGroup += id
                // Not checked in yet: what its turn would do, for either of the two categories
                // (maintainer, 2026-11-30: “也要强调线上登记被轮到时仍未签到会自动移除”).
                val unsigned = registration.onlineRegistrationPendingCheckIn
                val category = if (unsigned && "ONLINE_CHECK_IN" in enabled) "ONLINE_CHECK_IN" else "PLAYING_POSITION"
                if (category in enabled) {
                    reminders += Reminder(
                        "next:$id:${registration.createdAt ?: 0}:${registration.temporaryAwaySkippedTurns}",
                        category,
                        "$nickname·即将轮到这份登记",
                        if (unsigned) {
                            "这份线上登记尚未签到，请尽快到现场签到。${unsignedTurnText(registration)}"
                        } else {
                            "这份登记当前在${placeLabel(registration)}。请回到 ${registration.machineName} 附近。"
                        },
                        id
                    )
                }
            }
            val deadline = checkInDeadline(registration)
            if (deadline != null && id !in checkIn && deadline - nowMillis <= CHECK_IN_REMINDER_BEFORE_MS && deadline > nowMillis) {
                checkIn += id
                if ("ONLINE_CHECK_IN" in enabled) {
                    reminders += Reminder(
                        "check-in:$id:$deadline",
                        "ONLINE_CHECK_IN",
                        "线上登记·请在 ${PairedQueueCopy.clockTime(deadline, zone)} 前签到",
                        unsignedTurnText(registration) + OnlineCheckInCopy.how(registration.onlineCheckIn),
                        id
                    )
                }
            }
        }

        val handled = memory.handledEventIds.toMutableList()
        if (memory.lastEventCursor != null) {
            for (event in events.sortedBy { it.cursor }) {
                if (event.cursor <= memory.lastEventCursor || event.eventId in handled) continue
                handled += event.eventId
                if (event.operationSource in ownSources) continue
                val category = event.notificationCategories.firstOrNull { it in enabled } ?: continue
                reminders += Reminder(
                    "event:${event.eventId}",
                    category,
                    QueueSnapshot.eventOutcomeTitle(logEvent(event)),
                    event.detail.ifEmpty { event.machineName.orEmpty() },
                    event.registrationId
                )
            }
        }
        val cursor = maxOf(memory.lastEventCursor ?: 0L, latestEventCursor, events.maxOfOrNull { it.cursor } ?: 0L)
        return reminders to ReminderMemory(
            lastEventCursor = cursor,
            handledEventIds = handled.takeLast(KEPT_EVENT_IDS),
            nextGroupReminded = nextGroup,
            playingReminded = playing,
            checkInReminded = checkIn
        )
    }

    private fun logEvent(event: AccountEvent) = LogEvent(
        cursor = event.cursor,
        eventId = event.eventId,
        occurredAt = event.occurredAtMillis,
        machineId = event.machineId,
        machineStableId = null,
        machineName = event.machineName,
        type = event.type.uppercase(),
        title = event.title.ifEmpty { "队列已更新" },
        detail = event.detail,
        operationSource = event.operationSource ?: "ON_SITE_TERMINAL",
        registrationIds = listOfNotNull(event.registrationId)
    )

    /** Where the registration waits, as the account names it: 位置 A3, or 游玩位置 A. */
    fun placeLabel(registration: AccountRegistration): String =
        if (registration.position == RegistrationPlace.PLAYING) {
            "游玩位置 ${registration.machineId}"
        } else {
            "位置 ${registration.machineId}${registration.positionIndex ?: ""}"
        }

    /** When an online registration that still has to check in must have done so. */
    fun checkInDeadline(registration: AccountRegistration): Long? {
        if (!registration.onlineRegistrationPendingCheckIn) return null
        val startedAt = QueueSnapshot.parseDate(registration.onlineCheckInStartedAt ?: registration.createdAt) ?: return null
        return startedAt + registration.onlineCheckIn.millis
    }

    /** What the next turn of an online registration does while it has not checked in. */
    private fun unsignedTurnText(registration: AccountRegistration): String =
        OnlineCheckInCopy.turnReminder(registration.onlineCheckIn, registration.temporaryAwaySkippedTurns)

    const val SCAN_CHECK_IN = "扫码签到"
    const val OFFLINE_TITLE = "现场终端暂时离线"
    const val OFFLINE_TEXT = "暂时无法确认这份登记的当前状态。"
    const val AWAY_TEXT = "取消暂时离开后，才能再次进入游玩位置。"
    const val DEFERRED_TEXT = "下一次轮到这份登记时不会进入游玩位置。这份登记保持当前顺序，并在跳过这次机会后自动解除暂缓。"

    /** The source of the app's own commands in the venue's log (design 3.8, 移动端). */
    const val OWN_OPERATION_SOURCE = "MOBILE_APP"

    /**
     * The ongoing notification for [registration] (design 4.4). Its second button is the card's
     * third round button, shown where the card shows it (not while playing), and not while the
     * terminal is offline; while waiting to check in it is the card's 扫码签到 (U47).
     */
    fun ongoing(
        registration: AccountRegistration,
        nickname: String,
        venueName: String,
        terminalOnline: Boolean,
        nowMillis: Long,
        zone: ZoneId = ZoneId.systemDefault()
    ): OngoingNotification {
        val content = ongoingContent(registration, nickname, venueName, terminalOnline, nowMillis, zone)
        if (!terminalOnline || registration.position == RegistrationPlace.PLAYING) return content
        if (registration.onlineRegistrationPendingCheckIn) return content.copy(scansToCheckIn = true)
        val (action, label) = QueueActions.postponeEntry(registration.deferredOnce, registration.skipsOneTurn, registration.temporarilyAway)
        return content.copy(action = action, actionLabel = label)
    }

    private fun ongoingContent(
        registration: AccountRegistration,
        nickname: String,
        venueName: String,
        terminalOnline: Boolean,
        nowMillis: Long,
        zone: ZoneId
    ): OngoingNotification {
        if (!terminalOnline) return OngoingNotification(OFFLINE_TITLE, OFFLINE_TEXT)
        val place = placeLabel(registration)
        // 北川·示例机厅 左侧·机台 A; a venue without a name leaves no gap (北川·左侧·机台 A).
        val venueAndMachine = listOf(venueName, registration.machineName).filter(String::isNotBlank).joinToString(" ")
        val where = listOf(nickname, venueAndMachine).filter(String::isNotBlank).joinToString("·")
        if (registration.position == RegistrationPlace.PLAYING) {
            val startedAt = QueueSnapshot.parseDate(registration.playingStartedAt)
            val title = when {
                !registration.machineOperational -> "$place·已暂停"
                startedAt == null -> place
                else -> maxOf(0L, Math.floorDiv(nowMillis - startedAt, 60_000L)).let { minutes ->
                    if (minutes == 0L) "$place·刚刚" else "$place·已游玩 $minutes 分钟"
                }
            }
            val partners = registration.partnerDisplayIds
            val text = if (partners.isEmpty()) where else "与${partners.joinToString("、") { "“$it”" }}共同游玩"
            return OngoingNotification(title, text)
        }
        checkInDeadline(registration)?.let { deadline ->
            val clock = PairedQueueCopy.clockTime(deadline, zone)
            val limit = registration.onlineCheckIn.millis
            return OngoingNotification(
                if (registration.nextGroup) "线上登记·即将轮到，请尽快签到" else "线上登记·请在 $clock 前签到",
                unsignedTurnText(registration) + OnlineCheckInCopy.how(registration.onlineCheckIn),
                progress = ((nowMillis - (deadline - limit)).toDouble() / limit).coerceIn(0.0, 1.0),
                progressEnd = "$clock 签到截止"
            )
        }
        if (registration.temporarilyAway) {
            val skipped = registration.temporaryAwaySkippedTurns
            return OngoingNotification(if (skipped > 0) "暂时离开·已轮空 $skipped 次" else "暂时离开", AWAY_TEXT)
        }
        if (registration.deferredOnce) return OngoingNotification("$place·将暂缓一次", DEFERRED_TEXT)
        if (registration.skipsOneTurn) {
            return OngoingNotification(
                "$place·将轮空一次",
                listOf(QueueActions.SKIP_ONE_TURN_EXPLANATION, QueueActions.skipOneTurnLimitNotice(registration.temporaryAwaySkippedTurns))
                    .filter(String::isNotEmpty).joinToString("")
            )
        }
        val minutes = registration.estimatedWaitMinutes
        val status = when {
            registration.nextGroup -> "即将轮到这份登记"
            !registration.machineOperational -> "机台恢复使用后重新估算"
            minutes == null -> "暂时无法估算"
            registration.estimatedWaitUncertain -> PairedQueueCopy.uncertainEstimateText(minutes)
            minutes <= 0 -> "预计很快可以游玩"
            else -> "${WaitEstimateCopy.formatWaitAmount(minutes)}后游玩"
        }
        val createdAt = QueueSnapshot.parseDate(registration.createdAt)
        if (minutes == null || createdAt == null || !registration.machineOperational) {
            return OngoingNotification("$place·$status", where)
        }
        val playsAt = nowMillis + minutes * 60_000L
        val span = (playsAt - createdAt).coerceAtLeast(1L)
        return OngoingNotification(
            "$place·$status",
            where,
            progress = ((nowMillis - createdAt).toDouble() / span).coerceIn(0.0, 1.0),
            progressStart = "${PairedQueueCopy.clockTime(createdAt, zone)} 创建",
            progressEnd = "约 ${PairedQueueCopy.clockTime(playsAt, zone)} 游玩"
        )
    }
}
