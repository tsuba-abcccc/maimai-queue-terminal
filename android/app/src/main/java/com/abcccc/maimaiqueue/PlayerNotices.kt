package com.abcccc.maimaiqueue

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * The four kinds of 排队通知 (docs/plans/notifications-plan-2026-11.md, maintainer 2026-11-30:
 * “按四类”). They are the switches of the profile's settings and the notification categories of
 * the player app.
 */
enum class PlayerNoticeCategory {
    /** 轮到游玩 */
    TURN,

    /** 线上登记签到 */
    CHECK_IN,

    /** 登记变动 */
    REGISTRATION,

    /** 机台和登记排队 */
    VENUE
}

/**
 * What a notice is about. A later notice of the same [topic] about the same registration takes
 * the place of the earlier one in the notification shade.
 */
enum class PlayerNoticeKind(val category: PlayerNoticeCategory, val topic: String) {
    PLAYING(PlayerNoticeCategory.TURN, "turn"),
    ARRIVED(PlayerNoticeCategory.TURN, "turn"),
    WITHDRAWN(PlayerNoticeCategory.TURN, "turn"),
    CHECK_IN_SKIPPED(PlayerNoticeCategory.CHECK_IN, "check_in"),
    CHECKED_IN(PlayerNoticeCategory.CHECK_IN, "check_in"),
    CHECK_IN_TIMED_OUT(PlayerNoticeCategory.CHECK_IN, "end"),
    CHECK_IN_MISSED(PlayerNoticeCategory.CHECK_IN, "end"),
    NO_SHOW_DEFERRED(PlayerNoticeCategory.REGISTRATION, "absence"),
    NO_SHOW_PASSED(PlayerNoticeCategory.REGISTRATION, "absence"),
    NO_SHOW_MOVED(PlayerNoticeCategory.REGISTRATION, "absence"),
    NO_SHOW_REMOVED(PlayerNoticeCategory.REGISTRATION, "end"),
    REMOVED(PlayerNoticeCategory.REGISTRATION, "end"),
    LEFT(PlayerNoticeCategory.REGISTRATION, "end"),
    RESTORED(PlayerNoticeCategory.REGISTRATION, "end"),
    TRANSFERRED(PlayerNoticeCategory.REGISTRATION, "machine"),
    ARRANGEMENT_ANNOUNCED(PlayerNoticeCategory.REGISTRATION, "machine"),
    RETURNED(PlayerNoticeCategory.REGISTRATION, "machine"),
    DEFER_DONE(PlayerNoticeCategory.REGISTRATION, "absence"),
    SKIP_DONE(PlayerNoticeCategory.REGISTRATION, "absence"),
    AWAY_SKIPPED(PlayerNoticeCategory.REGISTRATION, "absence"),
    SKIP_LIMIT_NEAR(PlayerNoticeCategory.REGISTRATION, "absence"),
    EXPIRED(PlayerNoticeCategory.REGISTRATION, "end"),
    POSTPONE_CHANGED(PlayerNoticeCategory.REGISTRATION, "absence"),
    PREFERENCE_CHANGED(PlayerNoticeCategory.REGISTRATION, "preference"),
    PAIR_FORMED(PlayerNoticeCategory.REGISTRATION, "pair"),
    PAIR_RELEASED(PlayerNoticeCategory.REGISTRATION, "pair"),
    ORDER_CHANGED(PlayerNoticeCategory.REGISTRATION, "order"),
    RENAMED(PlayerNoticeCategory.REGISTRATION, "name"),
    MACHINE_STOPPED(PlayerNoticeCategory.VENUE, "venue"),
    MACHINE_RESTORED(PlayerNoticeCategory.VENUE, "venue"),
    CLOSED(PlayerNoticeCategory.VENUE, "end"),
    NEW_QUEUE(PlayerNoticeCategory.VENUE, "end")
}

/**
 * What the player of one registration is told, apart from the venue's log: the log says what
 * happened to the queue, a notice says what it means for “这份登记”.
 */
data class PlayerNotice(
    /** Null: the players of the queue before this one (已开始新的队列). */
    val registrationKey: Int?,
    val kind: PlayerNoticeKind,
    val title: String,
    val text: String,
    /**
     * The text for a message that is read later (a QQ message), where [text] names a position:
     * positions change as the queue moves on (docs/copywriting-guide.md). Null: the same text.
     */
    val laterText: String? = null,
    /** Shown without a sound. */
    val quiet: Boolean = false
)

/** Where a change comes from and how it is worded. */
internal class PlayerNoticeContext(
    /** The letter of the machine. */
    val machineId: String,
    val machineLabel: String,
    val source: AuditLogSource,
    val action: QueueAction? = null,
    val eventType: PublicQueueEventType? = null,
    /** The registration whose own player asked for the change, from whichever client. */
    val actorKey: Int? = null,
    /** The waiting position of a registration before and after the change, such as A1. */
    val positionBefore: (Int) -> String? = { null },
    val positionAfter: (Int) -> String? = { null },
    val clockTime: (Long) -> String = ::noticeClockTime
)

internal fun noticeClockTime(timestampMillis: Long): String =
    SimpleDateFormat("HH:mm", Locale.CHINA).format(Date(timestampMillis))

private const val REJOIN = "仍需游玩时，请重新加入排队。"

private fun List<Registration>.quotedDisplayIds(): String = joinToString("、") { "“${it.displayId}”" }

private val AuditLogSource.noticeOperator: String
    get() = if (this == AuditLogSource.MANAGEMENT_APP) "管理端" else "现场终端"

/** The registrations an operator moved by hand, null when the action does not move any. */
private fun QueueAction.movedByHand(before: MachineQueue): Set<Int>? = when (this) {
    is QueueAction.ReplaceOrder -> movedRegistrationKeys ?: emptySet()
    is QueueAction.AdvanceToWaitingPosition -> registrationKeys
    is QueueAction.MoveWaitingRegistrationIntoCurrentRound -> setOf(registrationKey)
    is QueueAction.MoveWaitingPosition ->
        before.waitingPositions().getOrNull(sourceIndex)?.mapTo(mutableSetOf()) { it.key } ?: emptySet()
    else -> null
}

/**
 * The notices of a change of one machine's queue, at most one of a topic for each registration.
 * Nothing is said about the round moving on for others, nor to a player about what that player
 * asked for.
 */
internal fun queueChangeNotices(
    before: MachineQueue,
    after: MachineQueue,
    context: PlayerNoticeContext
): List<PlayerNotice> {
    if (before == after) return emptyList()
    val notices = mutableListOf<PlayerNotice>()
    val beforeByKey = before.allRegistrations.associateBy(Registration::key)
    val afterByKey = after.allRegistrations.associateBy(Registration::key)
    val undone = context.eventType == PublicQueueEventType.QUEUE_RESTORED
    val noShowKeys = (context.action as? QueueAction.MarkNoShow)?.registrationKeys.orEmpty()

    beforeByKey.values.filter { it.key !in afterByKey }.forEach { old ->
        removalNotice(old, noShowKeys, before, context)?.let(notices::add)
    }
    if (undone) {
        // It was removed by what is being undone, and its player has been told so.
        afterByKey.values.filter { it.key !in beforeByKey }.forEach { new ->
            val place = if (after.playing.any { it.key == new.key }) {
                "游玩位置 ${context.machineId}"
            } else {
                context.positionAfter(new.key)?.let { "位置 $it" }
            }
            notices += PlayerNotice(
                registrationKey = new.key,
                kind = PlayerNoticeKind.RESTORED,
                title = "登记已恢复",
                text = "现场已撤销上一步操作，这份登记已恢复" + (place?.let { "，当前在$it" } ?: "") + "。",
                laterText = "现场已撤销上一步操作，这份登记已恢复。"
            )
        }
    }
    beforeByKey.keys.intersect(afterByKey.keys).forEach { key ->
        val old = beforeByKey.getValue(key)
        val new = afterByKey.getValue(key)
        notices += keptRegistrationNotices(old, new, before, after, noShowKeys, undone, context)
    }
    return notices.filterNot { it.registrationKey == context.actorKey && context.actorKey != null }
}

private fun removalNotice(
    old: Registration,
    noShowKeys: Set<Int>,
    before: MachineQueue,
    context: PlayerNoticeContext
): PlayerNotice? {
    val action = context.action
    fun notice(kind: PlayerNoticeKind, title: String, text: String) =
        PlayerNotice(old.key, kind, title, text)
    // Taken out by name: what somebody did to it, not an outcome of its turn.
    val named = when (action) {
        is QueueAction.RemoveRegistrations -> old.key in action.registrationKeys
        is QueueAction.ClearRegistrations -> true
        is QueueAction.RemoveCurrentRoundAndStartNext -> before.playing.any { it.key == old.key }
        else -> false
    }
    val operator = context.source.noticeOperator
    return when {
        action is QueueAction.TransferRegistrations && old.key in action.registrationKeys -> null
        old.key in noShowKeys -> notice(
            PlayerNoticeKind.NO_SHOW_REMOVED,
            "未到场，登记已移除",
            "轮到这份登记时，现场玩家报告未到场，这份登记已移除。$REJOIN"
        )
        action is QueueAction.LeaveQueue && old.key == action.registrationKey -> notice(
            PlayerNoticeKind.LEFT,
            "登记已退出排队",
            "这份登记已在${operator}退出排队。"
        )
        named -> notice(
            PlayerNoticeKind.REMOVED,
            "登记已被移除",
            "这份登记已由${operator}移除。$REJOIN"
        )
        old.requiresOnSiteCheckIn &&
            context.eventType == PublicQueueEventType.ONLINE_CHECK_IN_TIMED_OUT -> {
            val deadline = old.onSiteCheckInDeadlineMillis?.let(context.clockTime)
            notice(
                PlayerNoticeKind.CHECK_IN_TIMED_OUT,
                "登记已自动移除",
                "这份线上登记未在${deadline?.let { " $it 前" } ?: "签到时限内"}签到，已自动移除。$REJOIN"
            )
        }
        old.requiresOnSiteCheckIn -> notice(
            PlayerNoticeKind.CHECK_IN_MISSED,
            "登记已自动移除",
            "再次轮到进入游玩位置时仍未签到，这份线上登记已自动移除。$REJOIN"
        )
        old.absenceStatus == QueueAbsenceStatus.TEMPORARILY_AWAY &&
            old.temporaryAwaySkippedTurns >= 3 -> notice(
            PlayerNoticeKind.EXPIRED,
            "登记已自动移除",
            "暂时离开期间第 4 次轮到，这份登记已自动移除。$REJOIN"
        )
        old.absenceStatus == QueueAbsenceStatus.SKIP_ONE_TURN &&
            old.temporaryAwaySkippedTurns >= 3 -> notice(
            PlayerNoticeKind.EXPIRED,
            "登记已自动移除",
            "这份登记已轮空 3 次，再次轮到时已自动移除。$REJOIN"
        )
        else -> notice(
            PlayerNoticeKind.REMOVED,
            "登记已被移除",
            "这份登记已由${operator}移除。$REJOIN"
        )
    }
}

private fun keptRegistrationNotices(
    old: Registration,
    new: Registration,
    before: MachineQueue,
    after: MachineQueue,
    noShowKeys: Set<Int>,
    undone: Boolean,
    context: PlayerNoticeContext
): List<PlayerNotice> = buildList {
    val key = new.key
    val action = context.action
    val tail = " ${context.machineLabel} 的队尾"
    fun notice(kind: PlayerNoticeKind, title: String, text: String, quiet: Boolean = false, laterText: String? = null) {
        add(PlayerNotice(key, kind, title, text, laterText, quiet))
    }

    val wasPlaying = before.playing.any { it.key == key }
    val isPlaying = after.playing.any { it.key == key }
    if (isPlaying && !wasPlaying) {
        val partners = after.playing.filter { it.key != key }
        notice(
            PlayerNoticeKind.PLAYING,
            "现在轮到本人游玩",
            "这份登记已进入游玩位置 ${context.machineId}" +
                (if (partners.isEmpty()) "" else "，与${partners.quotedDisplayIds()}共同游玩") +
                "。请前往 ${context.machineLabel}。"
        )
    }
    val withdrawn = wasPlaying && !isPlaying && key !in noShowKeys &&
        (undone || action is QueueAction.ReturnPlayingToWaitingFront)
    if (withdrawn) {
        val position = context.positionAfter(key)
        val laterText = "这份登记已由游玩位置 ${context.machineId} 撤回至等待顺序。"
        notice(
            PlayerNoticeKind.WITHDRAWN,
            "登记已撤回至等待顺序",
            position?.let { "这份登记已由游玩位置 ${context.machineId} 撤回，当前在位置 $it。" } ?: laterText,
            laterText = laterText.takeIf { position != null }
        )
    }

    // No-show and the states that postpone a registration: at most one of them happened.
    val turnsCounted = new.temporaryAwaySkippedTurns > old.temporaryAwaySkippedTurns
    when {
        key in noShowKeys -> when (context.eventType) {
            PublicQueueEventType.NO_SHOW_MOVED_TO_TAIL -> notice(
                PlayerNoticeKind.NO_SHOW_MOVED,
                "未到场，已移至队尾",
                "轮到这份登记时，现场玩家报告未到场。这份登记已移至$tail。"
            )
            else -> if (new.absenceStatus == QueueAbsenceStatus.DEFER_ONE_ROUND) {
                notice(
                    PlayerNoticeKind.NO_SHOW_DEFERRED,
                    "未到场，已暂缓一次",
                    "轮到这份登记时，现场玩家报告未到场。这份登记保持当前顺序，跳过这次机会后，暂缓自动解除。"
                )
            } else if ((action as? QueueAction.MarkNoShow)?.resolution == NoShowResolution.MOVE_TO_TAIL) {
                notice(
                    PlayerNoticeKind.NO_SHOW_MOVED,
                    "未到场，已移至队尾",
                    "轮到这份登记时，现场玩家报告未到场。这份登记已移至$tail。"
                )
            } else {
                notice(
                    PlayerNoticeKind.NO_SHOW_PASSED,
                    "未到场，本次机会已跳过",
                    "轮到这份登记时，现场玩家报告未到场。本次机会已跳过，这份登记保持当前顺序。" +
                        "请尽快回到 ${context.machineLabel} 附近。"
                )
            }
        }
        new.skippedItsTurnUnsigned(old) -> {
            val deadline = new.onSiteCheckInDeadlineMillis?.let(context.clockTime)
            notice(
                PlayerNoticeKind.CHECK_IN_SKIPPED,
                "未签到，已轮空一次",
                "轮到进入游玩位置时尚未签到，这份登记已移至$tail。请" +
                    (deadline?.let { "在 $it 前签到" } ?: "尽快签到") +
                    "，再次轮到时仍未签到，登记将自动移除。"
            )
        }
        old.requiresOnSiteCheckIn && !new.requiresOnSiteCheckIn -> notice(
            PlayerNoticeKind.CHECKED_IN,
            "线上登记已完成签到",
            (if (context.source == AuditLogSource.MANAGEMENT_APP) "已由管理端完成签到。" else "已在现场终端完成签到。") +
                "这份登记保持当前顺序，并开始正常轮候。",
            quiet = true
        )
        undone -> Unit
        old.absenceStatus == QueueAbsenceStatus.DEFER_ONE_ROUND &&
            new.absenceStatus == QueueAbsenceStatus.NONE &&
            new.deferOneRoundUsed && !old.deferOneRoundUsed -> notice(
            PlayerNoticeKind.DEFER_DONE,
            "暂缓一次已完成",
            "这份登记已跳过一次机会，暂缓已解除，等待顺序不变。",
            quiet = true
        )
        turnsCounted && new.temporaryAwaySkippedTurns >= 3 &&
            (old.absenceStatus == QueueAbsenceStatus.SKIP_ONE_TURN ||
                old.absenceStatus == QueueAbsenceStatus.TEMPORARILY_AWAY) -> notice(
            PlayerNoticeKind.SKIP_LIMIT_NEAR,
            "已轮空 ${new.temporaryAwaySkippedTurns} 次",
            "这份登记已移至$tail。下一次轮到时，如果仍设置了轮空一次或暂时离开，登记会被自动移除。"
        )
        turnsCounted && old.absenceStatus == QueueAbsenceStatus.SKIP_ONE_TURN -> notice(
            PlayerNoticeKind.SKIP_DONE,
            "已轮空一次",
            "这份登记已移至$tail，已轮空 ${new.temporaryAwaySkippedTurns} 次。",
            quiet = true
        )
        turnsCounted && new.absenceStatus == QueueAbsenceStatus.TEMPORARILY_AWAY -> notice(
            PlayerNoticeKind.AWAY_SKIPPED,
            "暂时离开，已轮空 ${new.temporaryAwaySkippedTurns} 次",
            "轮到时这份登记仍为暂时离开，已移至$tail。返回后，请取消暂时离开。",
            quiet = true
        )
        old.absenceStatus != new.absenceStatus && !isPlaying -> {
            val title = when (new.absenceStatus) {
                QueueAbsenceStatus.DEFER_ONE_ROUND -> "登记将暂缓一次"
                QueueAbsenceStatus.SKIP_ONE_TURN -> "登记将轮空一次"
                QueueAbsenceStatus.TEMPORARILY_AWAY -> "登记已设为暂时离开"
                QueueAbsenceStatus.NONE -> when (old.absenceStatus) {
                    QueueAbsenceStatus.DEFER_ONE_ROUND -> "登记已取消暂缓一次"
                    QueueAbsenceStatus.SKIP_ONE_TURN -> "登记已取消轮空一次"
                    else -> "登记已取消暂时离开"
                }
            }
            notice(
                PlayerNoticeKind.POSTPONE_CHANGED,
                title,
                if (context.source == AuditLogSource.MANAGEMENT_APP) "这份登记已由管理端更改。" else "这份登记已在现场终端更改。",
                quiet = true
            )
        }
    }

    if (old.fixedPartnerKey != new.fixedPartnerKey && !undone) {
        val partner = new.fixedPartnerKey?.let { partnerKey ->
            after.allRegistrations.firstOrNull { it.key == partnerKey }
        }
        if (partner != null) {
            notice(
                PlayerNoticeKind.PAIR_FORMED,
                "已与“${partner.displayId}”组成固定组合",
                "这份登记将与“${partner.displayId}”共同游玩。"
            )
        } else if (new.fixedPartnerKey == null) {
            notice(
                PlayerNoticeKind.PAIR_RELEASED,
                "固定组合已解除",
                "这份登记的固定组合已解除，本次游玩偏好为“${noticePreferenceLabel(new)}”。"
            )
        }
    } else if (!undone) {
        // Changed while it plays: this round stays as it is, as in the log.
        val fromNextRound = if (wasPlaying && isPlaying) "，本轮游玩结束后生效" else ""
        val changes = buildList {
            if (old.preference != new.preference) {
                add("这份登记的本次游玩偏好已改为“${noticePreferenceLabel(new)}”$fromNextRound。")
            }
            if (old.alsoQueuesAtPairedMachine != new.alsoQueuesAtPairedMachine) {
                add(
                    when {
                        !new.alsoQueuesAtPairedMachine -> "系统不再在两台机台之间安排这份登记，登记留在当前机台。"
                        new.skipsPairedMachineThisRound ->
                            "这份登记已允许系统在两台机台之间安排，游玩一轮之后开始安排。"
                        else -> "这份登记已允许系统在两台机台之间安排。"
                    }
                )
            }
            if (old.allowsPassing != new.allowsPassing && old.preference == new.preference) {
                add(
                    if (new.allowsPassing) {
                        "这份登记已允许后方的登记越过$fromNextRound。"
                    } else {
                        "这份登记不再允许后方的登记越过$fromNextRound。"
                    }
                )
            }
        }
        if (changes.isNotEmpty()) {
            notice(PlayerNoticeKind.PREFERENCE_CHANGED, "游玩偏好已更改", changes.joinToString(""), quiet = true)
        }
    }

    if (
        old.displayId != new.displayId && !undone &&
        action !is QueueAction.SyncPlayerProfileDetails &&
        action !is QueueAction.ClaimRegistration &&
        action !is QueueAction.ClaimWithPlayerProfile
    ) {
        notice(
            PlayerNoticeKind.RENAMED,
            "登记昵称已修改",
            "这份登记的昵称已改为“${new.displayId}”。",
            quiet = true
        )
    }

    val movedKeys = action?.movedByHand(before)
    if (movedKeys != null && !wasPlaying && !isPlaying) {
        val from = context.positionBefore(key)
        val to = context.positionAfter(key)
        if (from != null && to != null && from != to) {
            val movedBack = to.positionNumber() > from.positionNumber()
            // Those that move up because somebody else was moved are not told.
            if (movedBack || key in movedKeys || movedKeys.isEmpty()) {
                val operator = if (context.source == AuditLogSource.MANAGEMENT_APP) "管理端" else "现场"
                notice(
                    PlayerNoticeKind.ORDER_CHANGED,
                    "等待顺序已调整",
                    "${operator}调整了等待顺序，这份登记由位置 $from 移至位置 $to。",
                    quiet = !movedBack,
                    laterText = "${operator}调整了等待顺序，这份登记已${if (movedBack) "后移" else "前移"}。"
                )
            }
        }
    }
}

private fun String.positionNumber(): Int = dropWhile { !it.isDigit() }.toIntOrNull() ?: 0

private fun noticePreferenceLabel(registration: Registration): String = when {
    registration.fixedPartnerKey != null -> "与朋友共同游玩"
    registration.preference == PlayPreference.SOLO -> "单人游玩"
    else -> "允许他人加入"
}

/** 登记已转至…: each registration moved by hand, and the partners its fixed pair left behind. */
internal fun transferNotices(
    sourceMachineLabel: String,
    destinationMachineLabel: String,
    registrations: List<Registration>,
    releasedPartnerRegistrations: List<Registration>,
    destinationMachineCapacity: Int,
    source: AuditLogSource,
    actorKey: Int? = null
): List<PlayerNotice> = buildList {
    val releasedKeys = releasedPartnerRegistrations.mapTo(mutableSetOf()) { it.key }
    registrations.forEach { registration ->
        val text = buildString {
            append("这份登记已由${source.noticeOperator}从 $sourceMachineLabel 转至 $destinationMachineLabel 的队尾。")
            when (registration.absenceStatus) {
                QueueAbsenceStatus.DEFER_ONE_ROUND -> append("转入后不再暂缓。")
                QueueAbsenceStatus.SKIP_ONE_TURN -> append("转入后已在队尾，不再轮空。")
                QueueAbsenceStatus.TEMPORARILY_AWAY ->
                    append("暂时离开状态和已轮空 ${registration.temporaryAwaySkippedTurns} 次会在转入后保留。")
                QueueAbsenceStatus.NONE -> Unit
            }
            if (registration.fixedPartnerKey in releasedKeys) {
                append("原固定组合已解除，本次游玩偏好恢复为“允许他人加入”。")
            }
            if (destinationMachineCapacity == 1 && registration.preference != PlayPreference.SOLO) {
                append("目标机台仅能容纳一人游玩，本次登记已改为“单人游玩”。")
            }
        }
        add(
            PlayerNotice(
                registration.key,
                PlayerNoticeKind.TRANSFERRED,
                "登记已转至 $destinationMachineLabel",
                text
            )
        )
    }
    releasedPartnerRegistrations.forEach { registration ->
        add(
            PlayerNotice(
                registration.key,
                PlayerNoticeKind.PAIR_RELEASED,
                "固定组合已解除",
                "这份登记的固定组合已解除，本次游玩偏好为“允许他人加入”。"
            )
        )
    }
}.filterNot { actorKey != null && it.registrationKey == actorKey }

/** 现在轮到本人游玩, after the system moved the registration to the other machine of its pair. */
internal fun pairedArrivalNotices(
    destinationMachineId: String,
    destinationMachineLabel: String,
    registrations: List<Registration>,
    playing: List<Registration>
): List<PlayerNotice> = registrations.map { registration ->
    val partners = playing.filter { it.key != registration.key }
    PlayerNotice(
        registration.key,
        PlayerNoticeKind.ARRIVED,
        "现在轮到本人游玩",
        "这份登记已自动转至 $destinationMachineLabel，并进入游玩位置 $destinationMachineId" +
            (if (partners.isEmpty()) "" else "，与${partners.quotedDisplayIds()}共同游玩") +
            "。请前往 $destinationMachineLabel。"
    )
}

internal fun pairedArrangementNotice(
    registration: Registration,
    pairedMachineLabel: String,
    earliestArrangementClockTime: String
) = PlayerNotice(
    registration.key,
    PlayerNoticeKind.ARRANGEMENT_ANNOUNCED,
    "登记可能自动转至 $pairedMachineLabel",
    "$pairedMachineLabel 能够更早安排这份登记游玩。最早 $earliestArrangementClockTime 之后，" +
        "这份登记可能自动转至该机台，请合理安排时间。可以在“更改游玩偏好”中取消。"
)

internal fun pairedReturnNotices(
    originMachineLabel: String,
    arrangedMachineLabel: String,
    registrations: List<Registration>
): List<PlayerNotice> = registrations.map { registration ->
    PlayerNotice(
        registration.key,
        PlayerNoticeKind.RETURNED,
        "登记已回到 $originMachineLabel",
        "自动转至 $arrangedMachineLabel 后未到场，这份登记已回到 $originMachineLabel 原来的等待顺序，" +
            "未到场记录不会增加。系统不再在两台机台之间安排这份登记，可以在“更改游玩偏好”中重新开启。"
    )
}

internal fun machineStoppedNotices(
    machineLabel: String,
    reason: String,
    registrations: List<Registration>
): List<PlayerNotice> = registrations.map { registration ->
    PlayerNotice(
        registration.key,
        PlayerNoticeKind.MACHINE_STOPPED,
        "$machineLabel 已停止使用",
        "原因：$reason。这份登记及其顺序已保留，停止期间不会推进队列。" +
            if (registration.requiresOnSiteCheckIn) "签到计时已暂停，恢复正常使用后会从头开始。" else ""
    )
}

internal fun machineRestoredNotices(
    machineLabel: String,
    registrations: List<Registration>,
    clockTime: (Long) -> String = ::noticeClockTime
): List<PlayerNotice> = registrations.map { registration ->
    PlayerNotice(
        registration.key,
        PlayerNoticeKind.MACHINE_RESTORED,
        "$machineLabel 已恢复正常使用",
        "保留的登记顺序已经恢复。" +
            (registration.onSiteCheckInDeadlineMillis?.let { "请在 ${clockTime(it)} 前签到。" } ?: "")
    )
}

internal fun registrationClosedNotices(
    registrations: List<Registration>,
    atBusinessEnd: Boolean
): List<PlayerNotice> = registrations.map { registration ->
    PlayerNotice(
        registration.key,
        PlayerNoticeKind.CLOSED,
        if (atBusinessEnd) "营业结束，登记排队已关闭" else "登记排队已关闭",
        if (atBusinessEnd) {
            "所有机台剩余的登记已清除，这份登记随之失效。"
        } else {
            "所有机台的登记已清除，这份登记随之失效。"
        },
        quiet = atBusinessEnd
    )
}

internal fun newQueueNotice() = PlayerNotice(
    null,
    PlayerNoticeKind.NEW_QUEUE,
    "现场已开始新的队列",
    "上次的队列没有载入，这份登记已失效。$REJOIN"
)

/** Gives each notice to the entry about its registration, or to the first one. */
internal fun List<AuditLogEntry>.withPlayerNotices(notices: List<PlayerNotice>): List<AuditLogEntry> {
    if (isEmpty() || notices.isEmpty()) return this
    val byEntry = notices.groupBy { notice ->
        indexOfFirst { notice.registrationKey in it.affectedRegistrationKeys }.coerceAtLeast(0)
    }
    return mapIndexed { index, entry ->
        byEntry[index]?.let { entry.copy(playerNotices = entry.playerNotices + it) } ?: entry
    }
}
