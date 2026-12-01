package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import java.time.ZoneId

// 排队通知 (docs/plans/notifications-plan-2026-11.md) and the ongoing notification (design 4.4): what
// the app posts while its player has a registration, worked out from the account's status
// (GET /api/player-account/status). 即将轮到, 现在轮到本人游玩 and the end of the time to check in the
// app sees by itself; everything else the terminal says, in words for this player (AccountNotice).

/** What a button of a reminder opens. */
enum class ReminderButton { SCAN_TO_CHECK_IN, CANCEL_TEMPORARY_LEAVE }

/**
 * A reminder to post once. [tag] says what it is about: a later reminder of the same tag takes
 * the place of the earlier one, and [ReminderDecision.cancelled] takes it away.
 */
data class Reminder(
    /** So that it is never posted twice. */
    val key: String,
    val kind: NotificationKind,
    val tag: String,
    val title: String,
    val text: String,
    val registrationId: String?,
    /** Shown without a sound. */
    val quiet: Boolean = false,
    val button: ReminderButton? = null
)

/** What one reading brings. */
data class ReminderDecision(
    val reminders: List<Reminder>,
    /** The tags of reminders that no longer hold. */
    val cancelled: Set<String>,
    val memory: ReminderMemory
)

/**
 * What the app remembers between readings (kept on the phone): the events already handled and
 * which registrations were already reminded in their current round.
 */
data class ReminderMemory(
    /** The cursor of the last event handled; null before the first reading. */
    val lastEventCursor: Long? = null,
    /** The latest event and notice ids handled, newest last. */
    val handledEventIds: List<String> = emptyList(),
    /**
     * The turns reminded of 即将轮到: the registration, its machine and the number of turns it had
     * missed (cleared once it plays or its turn has passed).
     */
    val nextGroupReminded: Set<String> = emptySet(),
    /** Registrations in a playing position that were reminded (cleared when they leave it). */
    val playingReminded: Set<String> = emptySet(),
    /** Online registrations reminded that their time to check in runs out. */
    val checkInReminded: Set<String> = emptySet(),
    /** Registrations whose 即将轮到 or 现在轮到本人游玩 stands in the notification shade. */
    val turnShown: Set<String> = emptySet(),
    /** Online registrations whose reminder to check in stands there. */
    val checkInShown: Set<String> = emptySet(),
    /** Registrations whose 暂时离开，已轮空 N 次 stands there, with its button. */
    val awayShown: Set<String> = emptySet(),
    /** The terminal tells its players itself, as last heard. */
    val noticesSupported: Boolean = false
) {
    fun toJson(): JSONObject = JSONObject()
        .put("last_event_cursor", lastEventCursor ?: JSONObject.NULL)
        .put("handled_event_ids", JSONArray(handledEventIds))
        .put("next_group_reminded", JSONArray(nextGroupReminded.sorted()))
        .put("playing_reminded", JSONArray(playingReminded.sorted()))
        .put("check_in_reminded", JSONArray(checkInReminded.sorted()))
        .put("turn_shown", JSONArray(turnShown.sorted()))
        .put("check_in_shown", JSONArray(checkInShown.sorted()))
        .put("away_shown", JSONArray(awayShown.sorted()))
        .put("notices_supported", noticesSupported)

    companion object {
        fun fromJson(source: JSONObject?): ReminderMemory = if (source == null) ReminderMemory() else ReminderMemory(
            lastEventCursor = source.long("last_event_cursor"),
            handledEventIds = source.array("handled_event_ids")?.strings().orEmpty(),
            nextGroupReminded = source.array("next_group_reminded")?.strings().orEmpty().toSet(),
            playingReminded = source.array("playing_reminded")?.strings().orEmpty().toSet(),
            checkInReminded = source.array("check_in_reminded")?.strings().orEmpty().toSet(),
            turnShown = source.array("turn_shown")?.strings().orEmpty().toSet(),
            checkInShown = source.array("check_in_shown")?.strings().orEmpty().toSet(),
            awayShown = source.array("away_shown")?.strings().orEmpty().toSet(),
            noticesSupported = source.flag("notices_supported")
        )
    }
}

/**
 * Whose memory a reading belongs to. A test sync of the terminal has one of its own, gone with it:
 * its registrations and notices are not the venue's, and what was remembered of those goes on where
 * it stood ([TestNotice]).
 */
class ReminderSession(private val official: () -> ReminderMemory, private val saveOfficial: (ReminderMemory) -> Unit) {
    var testing = false
        private set
    private var ofTest = ReminderMemory()

    /** The player has a registration in the venue's queue, as last read. */
    private var registered = false

    val memory: ReminderMemory
        get() = if (testing) ofTest else official()

    /** Told before [memory] decides on a reading; true where a test began or ended with it. */
    fun reading(testData: Boolean): Boolean {
        if (testData == testing) return false
        testing = testData
        ofTest = ReminderMemory()
        return true
    }

    fun decided(memory: ReminderMemory, registrations: List<AccountRegistration>) {
        if (testing) {
            ofTest = memory
        } else {
            saveOfficial(memory)
            registered = registrations.isNotEmpty()
        }
    }

    /** Nothing is left to remind of; a registration that a test only hides is waited for. */
    fun over(registrations: List<AccountRegistration>): Boolean =
        registrations.isEmpty() && !(testing && registered)
}

/** The ongoing notification while a registration is in the queue. */
data class OngoingNotification(
    val title: String,
    val text: String,
    /** 0–1, or null where the notification shows no progress. */
    val progress: Double? = null,
    /**
     * The second button (design 4.4): the third round button of 我的排队, which opens its sheet in
     * the app; null where the notification has only 查看排队状态.
     */
    val action: QueueActionMode? = null,
    val actionLabel: String? = null,
    /** While waiting to check in, the second button is 扫码签到 instead (2026-11-30). */
    val scansToCheckIn: Boolean = false
)

object Reminders {
    /** Internal rule, not told to players: the check-in reminder comes with this much time left. */
    const val CHECK_IN_REMINDER_BEFORE_MS = 10 * 60_000L
    private const val KEPT_EVENT_IDS = 200

    private const val TOPIC_TURN = "turn"
    private const val TOPIC_CHECK_IN = "check_in"
    private const val TOPIC_ABSENCE = "absence"
    private const val KIND_PLAYING = "PLAYING"
    private const val KIND_ARRIVED = "ARRIVED"
    private const val KIND_AWAY_SKIPPED = "AWAY_SKIPPED"
    private const val KIND_CHECK_IN_SKIPPED = "CHECK_IN_SKIPPED"
    private val KINDS_NO_SHOW = setOf("NO_SHOW_DEFERRED", "NO_SHOW_PASSED", "NO_SHOW_MOVED")

    private fun tag(registrationId: String?, topic: String): String = "${registrationId.orEmpty()}:$topic"

    /**
     * The reminders a reading brings, and the memory after it. [registrations] are the account's
     * registrations now; [notices] and [events] what came after [ReminderMemory.lastEventCursor].
     * The notices are the terminal's own words for this player; a terminal up to 1.1.0 has none
     * ([noticesSupported] false), and its events are shown as they were. On the first reading both
     * are only noted, so that nothing older is reminded late.
     */
    fun decide(
        memory: ReminderMemory,
        registrations: List<AccountRegistration>,
        events: List<AccountEvent>,
        latestEventCursor: Long,
        settings: NotificationSettings,
        nowMillis: Long,
        notices: List<AccountNotice> = emptyList(),
        /** Null: not said in this reading, as it was. */
        noticesSupported: Boolean? = null,
        zone: ZoneId = ZoneId.systemDefault(),
        ownSources: Set<String> = setOf(OWN_OPERATION_SOURCE)
    ): ReminderDecision {
        val supported = noticesSupported ?: memory.noticesSupported
        val reminders = mutableListOf<Reminder>()
        val cancelled = mutableSetOf<String>()
        val ids = registrations.map { it.registrationId }.toSet()
        val nextGroup = memory.nextGroupReminded.filter { it.substringBefore(':') in ids }.toMutableSet()
        val playing = memory.playingReminded.filter { it in ids }.toMutableSet()
        val checkIn = memory.checkInReminded.filter { it in ids }.toMutableSet()
        val turnShown = memory.turnShown.toMutableSet()
        val checkInShown = memory.checkInShown.toMutableSet()
        val awayShown = memory.awayShown.toMutableSet()
        val fresh = if (memory.lastEventCursor == null) emptyList() else notices.filter {
            it.cursor > memory.lastEventCursor && it.noticeId !in memory.handledEventIds
        }

        for (registration in registrations) {
            val id = registration.registrationId
            // Back again: there is nothing left to cancel.
            if (!registration.temporarilyAway && awayShown.remove(id)) cancelled += tag(id, TOPIC_ABSENCE)
            if (registration.position == RegistrationPlace.PLAYING) {
                // A round: reminded once on entering; 即将轮到 counts again after it.
                nextGroup.removeAll { it.substringBefore(':') == id }
                if (id !in playing) {
                    playing += id
                    if (settings.wants(NotificationKind.TURN)) {
                        // Moved by the system to the other machine of its pair: the terminal says so.
                        val arrived = fresh.lastOrNull { it.kind == KIND_ARRIVED && it.registrationId == id }
                        reminders += Reminder(
                            "playing:$id:${registration.playingStartedAt ?: 0}",
                            NotificationKind.TURN,
                            tag(id, TOPIC_TURN),
                            "现在轮到本人游玩",
                            arrived?.text ?: playingText(registration),
                            id
                        )
                        turnShown += id
                    } else if (turnShown.remove(id)) {
                        cancelled += tag(id, TOPIC_TURN)
                    }
                }
                if (checkInShown.remove(id)) cancelled += tag(id, TOPIC_CHECK_IN)
                continue
            }
            playing -= id
            // Nor does a turn that passes without playing count for the next one: 暂缓一次, 轮空一次,
            // 暂时离开 and 未到场. Merely pushed back, it is not reminded again.
            val postponed = registration.deferredOnce || registration.skipsOneTurn || registration.temporarilyAway
            if ((postponed && !registration.nextGroup) || fresh.any { it.registrationId == id && it.kind in KINDS_NO_SHOW }) {
                nextGroup.removeAll { it.substringBefore(':') == id }
            }
            // At another machine, or with one more turn missed, it is another turn.
            val turn = "$id:${registration.machineId}:${registration.temporaryAwaySkippedTurns}"
            if (registration.nextGroup && registration.position == RegistrationPlace.WAITING) {
                if (nextGroup.add(turn)) {
                    // Not checked in yet: what its turn would do, for either of the two kinds
                    // (maintainer, 2026-11-30: “也要强调线上登记被轮到时仍未签到会自动移除”).
                    val unsigned = registration.onlineRegistrationPendingCheckIn
                    val kind = if (unsigned && settings.wants(NotificationKind.CHECK_IN)) NotificationKind.CHECK_IN else NotificationKind.TURN
                    if (settings.wants(kind)) {
                        if (unsigned) {
                            checkInShown += id
                            reminders += Reminder(
                                "next:$id:${registration.createdAt ?: 0}:${registration.temporaryAwaySkippedTurns}",
                                kind,
                                tag(id, TOPIC_CHECK_IN),
                                "即将轮到，请尽快签到",
                                "这份线上登记尚未签到。${unsignedTurnText(registration)}",
                                id,
                                button = ReminderButton.SCAN_TO_CHECK_IN
                            )
                        } else {
                            turnShown += id
                            reminders += Reminder(
                                "next:$id:${registration.createdAt ?: 0}:${registration.temporaryAwaySkippedTurns}",
                                kind,
                                tag(id, TOPIC_TURN),
                                "即将轮到这份登记",
                                "这份登记当前在${placeLabel(registration)}" +
                                    (waitText(registration)?.let { "，$it" } ?: "") +
                                    "。请回到 ${registration.machineName} 附近。",
                                id
                            )
                        }
                    }
                }
            } else if (turnShown.remove(id)) {
                // Its turn has passed, or it was pushed back: what the shade says no longer holds.
                cancelled += tag(id, TOPIC_TURN)
            }
            val deadline = checkInDeadline(registration)
            if (deadline == null && checkInShown.remove(id)) cancelled += tag(id, TOPIC_CHECK_IN)
            if (deadline != null && id !in checkIn && deadline - nowMillis <= CHECK_IN_REMINDER_BEFORE_MS && deadline > nowMillis) {
                checkIn += id
                if (settings.wants(NotificationKind.CHECK_IN)) {
                    checkInShown += id
                    reminders += Reminder(
                        "check-in:$id:$deadline",
                        NotificationKind.CHECK_IN,
                        tag(id, TOPIC_CHECK_IN),
                        "请在 ${PairedQueueCopy.clockTime(deadline, zone)} 前签到",
                        "这份线上登记尚未签到，超过时限将自动移除。${OnlineCheckInCopy.how(registration.onlineCheckIn)}",
                        id,
                        button = ReminderButton.SCAN_TO_CHECK_IN
                    )
                }
            }
        }
        // Gone from the queue: its turn and its check-in are no more; what ended it is a notice.
        (turnShown - ids).forEach { id -> turnShown -= id; cancelled += tag(id, TOPIC_TURN) }
        (checkInShown - ids).forEach { id -> checkInShown -= id; cancelled += tag(id, TOPIC_CHECK_IN) }
        (awayShown - ids).forEach { id -> awayShown -= id; cancelled += tag(id, TOPIC_ABSENCE) }

        val handled = memory.handledEventIds.toMutableList()
        for (notice in fresh.sortedBy { it.cursor }) {
            handled += notice.noticeId
            val kind = notice.category ?: continue
            // The app sees its turn by itself.
            if (notice.kind == KIND_PLAYING || notice.kind == KIND_ARRIVED || !settings.wants(kind)) continue
            if (notice.kind == KIND_CHECK_IN_SKIPPED && notice.registrationId != null) checkInShown += notice.registrationId
            if (notice.topic == TOPIC_ABSENCE && notice.registrationId != null) {
                if (notice.kind == KIND_AWAY_SKIPPED) awayShown += notice.registrationId else awayShown -= notice.registrationId
            }
            reminders += Reminder(
                "notice:${notice.noticeId}",
                kind,
                tag(notice.registrationId, notice.topic),
                notice.title,
                notice.text,
                notice.registrationId,
                quiet = notice.quiet,
                button = when (notice.kind) {
                    KIND_CHECK_IN_SKIPPED -> ReminderButton.SCAN_TO_CHECK_IN
                    KIND_AWAY_SKIPPED -> ReminderButton.CANCEL_TEMPORARY_LEAVE
                    else -> null
                }
            )
        }
        if (!supported && memory.lastEventCursor != null) {
            for (event in events.sortedBy { it.cursor }) {
                if (event.cursor <= memory.lastEventCursor || event.eventId in handled) continue
                handled += event.eventId
                if (event.operationSource in ownSources) continue
                val kind = event.notificationCategories.mapNotNull(::kindOfOlderCategory).firstOrNull(settings::wants) ?: continue
                reminders += Reminder(
                    "event:${event.eventId}",
                    kind,
                    "event:${event.eventId}",
                    QueueSnapshot.eventOutcomeTitle(logEvent(event)),
                    event.detail.ifEmpty { event.machineName.orEmpty() },
                    event.registrationId
                )
            }
        }
        // One thing at a time: of several about the same in one reading, the latest.
        val posted = reminders.asReversed().distinctBy { it.tag }.asReversed()
        val cursor = maxOf(
            memory.lastEventCursor ?: 0L,
            latestEventCursor,
            events.maxOfOrNull { it.cursor } ?: 0L,
            notices.maxOfOrNull { it.cursor } ?: 0L
        )
        return ReminderDecision(
            reminders = posted,
            cancelled = cancelled - posted.map { it.tag }.toSet(),
            memory = ReminderMemory(
                lastEventCursor = cursor,
                handledEventIds = handled.takeLast(KEPT_EVENT_IDS),
                nextGroupReminded = nextGroup,
                playingReminded = playing,
                checkInReminded = checkIn,
                turnShown = turnShown,
                checkInShown = checkInShown,
                awayShown = awayShown,
                noticesSupported = supported
            )
        )
    }

    /** The kind an event of a terminal up to 1.1.0 belongs to; 游玩位置变化 alone is the round moving on. */
    private fun kindOfOlderCategory(category: String): NotificationKind? = when (category) {
        "QUEUE_CHANGES", "ABSENCE" -> NotificationKind.REGISTRATION
        "ONLINE_CHECK_IN" -> NotificationKind.CHECK_IN
        "MACHINE_STATUS" -> NotificationKind.VENUE
        else -> null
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

    private fun partners(registration: AccountRegistration): String =
        registration.partnerDisplayIds.joinToString("、") { "“$it”" }

    private fun playingText(registration: AccountRegistration): String =
        "这份登记已进入游玩位置 ${registration.machineId}" +
            (if (registration.partnerDisplayIds.isEmpty()) "" else "，与${partners(registration)}共同游玩") +
            "。请前往 ${registration.machineName}。"

    /** How long it waits, as the pages say it; null while it cannot be estimated. */
    private fun waitText(registration: AccountRegistration): String? {
        val minutes = registration.estimatedWaitMinutes
        return when {
            !registration.machineOperational || minutes == null -> null
            registration.estimatedWaitUncertain -> PairedQueueCopy.uncertainEstimateText(minutes)
            minutes <= 0 -> "预计很快可以游玩"
            else -> "${WaitEstimateCopy.formatWaitAmount(minutes)}后游玩"
        }
    }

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
     * The ongoing notification for [registration] (design 4.4): the time first, so that it is
     * read in full where the notification is collapsed. Its second button is the card's third
     * round button, shown where the card shows it (not while playing), and not while the
     * terminal is offline; while waiting to check in it is the card's 扫码签到 (U47).
     */
    fun ongoing(
        registration: AccountRegistration,
        terminalOnline: Boolean,
        nowMillis: Long,
        zone: ZoneId = ZoneId.systemDefault()
    ): OngoingNotification {
        val content = ongoingContent(registration, terminalOnline, nowMillis, zone)
        if (!terminalOnline || registration.position == RegistrationPlace.PLAYING) return content
        if (registration.onlineRegistrationPendingCheckIn) return content.copy(scansToCheckIn = true)
        val (action, label) = QueueActions.postponeEntry(registration.deferredOnce, registration.skipsOneTurn, registration.temporarilyAway)
        return content.copy(action = action, actionLabel = label)
    }

    private fun ongoingContent(
        registration: AccountRegistration,
        terminalOnline: Boolean,
        nowMillis: Long,
        zone: ZoneId
    ): OngoingNotification {
        if (!terminalOnline) return OngoingNotification(OFFLINE_TITLE, OFFLINE_TEXT)
        val place = placeLabel(registration)
        val machine = registration.machineName
        if (registration.position == RegistrationPlace.PLAYING) {
            val startedAt = QueueSnapshot.parseDate(registration.playingStartedAt)
            val title = when {
                !registration.machineOperational -> "$place·已暂停"
                startedAt == null -> place
                else -> maxOf(0L, Math.floorDiv(nowMillis - startedAt, 60_000L)).let { minutes ->
                    if (minutes == 0L) "$place·刚刚" else "$place·已游玩 $minutes 分钟"
                }
            }
            return OngoingNotification(
                title,
                if (registration.partnerDisplayIds.isEmpty()) machine else "$machine·与${partners(registration)}共同游玩"
            )
        }
        checkInDeadline(registration)?.let { deadline ->
            val limit = registration.onlineCheckIn.millis
            return OngoingNotification(
                if (registration.nextGroup) "即将轮到，请尽快签到" else "请在 ${PairedQueueCopy.clockTime(deadline, zone)} 前签到",
                unsignedTurnText(registration) + OnlineCheckInCopy.how(registration.onlineCheckIn),
                progress = ((nowMillis - (deadline - limit)).toDouble() / limit).coerceIn(0.0, 1.0)
            )
        }
        if (registration.temporarilyAway) {
            val skipped = registration.temporaryAwaySkippedTurns
            return OngoingNotification(if (skipped > 0) "暂时离开·已轮空 $skipped 次" else "暂时离开", AWAY_TEXT)
        }
        if (registration.deferredOnce) return OngoingNotification("将暂缓一次·$place", DEFERRED_TEXT)
        if (registration.skipsOneTurn) {
            return OngoingNotification(
                "将轮空一次·$place",
                listOf(QueueActions.SKIP_ONE_TURN_EXPLANATION, QueueActions.skipOneTurnLimitNotice(registration.temporaryAwaySkippedTurns))
                    .filter(String::isNotEmpty).joinToString("")
            )
        }
        if (!registration.machineOperational) return OngoingNotification("机台已停止使用·$place", "机台恢复使用后重新估算")
        val minutes = registration.estimatedWaitMinutes
        val createdAt = QueueSnapshot.parseDate(registration.createdAt)
        val playsAt = minutes?.let { nowMillis + it * 60_000L }
        val progress = if (playsAt == null || createdAt == null) null else {
            ((nowMillis - createdAt).toDouble() / (playsAt - createdAt).coerceAtLeast(1L)).coerceIn(0.0, 1.0)
        }
        if (registration.nextGroup) return OngoingNotification("即将轮到·$place", "请回到 $machine 附近。", progress = progress)
        // The clock time of a wait written as 2 小时以上 would promise what the wait does not.
        val clock = if (minutes == null || minutes <= 0 || minutes > WaitEstimateCopy.LONG_WAIT_MINUTES || playsAt == null) null else {
            (if (registration.estimatedWaitUncertain) "最快约 " else "约 ") + PairedQueueCopy.clockTime(playsAt, zone) + " 游玩"
        }
        return OngoingNotification(
            "${waitText(registration) ?: "暂时无法估算"}·$place",
            listOfNotNull(machine, clock).joinToString("·"),
            progress = progress
        )
    }
}
