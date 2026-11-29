package com.abcccc.maimaiqueue.player

/** The action panels of a player's own registration, by the name the website gives each. */
enum class QueueActionMode(val wire: String) {
    DEFER("defer"),
    TEMPORARY_LEAVE("temporary_leave"),
    CANCEL_DEFER("cancel_defer"),
    SKIP_ONE_TURN("skip_one_turn"),
    CANCEL_SKIP_ONE_TURN("cancel_skip_one_turn"),
    CANCEL_TEMPORARY_LEAVE("cancel_temporary_leave"),
    TRANSFER("transfer"),
    PREFERENCE("preference"),
    FRIEND_PAIR("friend_pair"),
    RENAME("rename"),
    LEAVE("leave"),

    /** The entry 延后这份登记 itself, before one of its three methods is chosen. */
    POSTPONE("postpone");

    companion object {
        fun fromWire(value: String?): QueueActionMode? = entries.firstOrNull { it.wire == value }

        fun of(operation: QueueOperation): QueueActionMode = when (operation) {
            QueueOperation.DEFER_ONE_ROUND -> DEFER
            QueueOperation.TEMPORARILY_LEAVE -> TEMPORARY_LEAVE
            QueueOperation.CANCEL_DEFER_ONE_ROUND -> CANCEL_DEFER
            QueueOperation.SKIP_ONE_TURN -> SKIP_ONE_TURN
            QueueOperation.CANCEL_SKIP_ONE_TURN -> CANCEL_SKIP_ONE_TURN
            QueueOperation.CANCEL_TEMPORARY_LEAVE -> CANCEL_TEMPORARY_LEAVE
            QueueOperation.TRANSFER_MACHINE -> TRANSFER
            QueueOperation.CHANGE_PLAY_PREFERENCE,
            QueueOperation.SET_PAIRED_MACHINE_QUEUEING,
            QueueOperation.SET_ALLOWS_PASSING -> PREFERENCE
            QueueOperation.CREATE_FIXED_PAIR -> FRIEND_PAIR
            QueueOperation.RENAME_REGISTRATION -> RENAME
            QueueOperation.LEAVE_QUEUE -> LEAVE
        }
    }
}

data class ChooserHeading(val title: String, val intro: String)

/** One of the three comparison cards of 延后这份登记; [reason] greys it. */
data class PostponeCard(
    val mode: QueueActionMode,
    val title: String,
    val summary: String,
    val facts: List<Pair<String, String>>,
    val reason: String
)

data class PostponeConfirmation(
    val title: String,
    val detail: String,
    /** What is said about the turns already missed; empty when there is nothing to say. */
    val limitNotice: String,
    val note: String,
    val confirm: String,
    val operation: QueueOperation
)

data class TransferRow(
    val id: String,
    val name: String,
    val reason: String,
    val description: String,
    val wait: String
)

data class ReleaseFixedPairConfirmation(val title: String, val detail: String, val confirm: String)

data class PreferenceChooserText(
    val title: String,
    val intro: String,
    val fixedPairNote: String,
    val singleMachineNote: String
)

data class PassingChoices(val passing: Boolean, val pairPassing: Boolean)

/** One command of a confirmation; [fixedPair] marks the pair's own tick box for the wording. */
data class QueueCommand(
    val operation: QueueOperation,
    val extra: Map<String, Any?> = emptyMap(),
    val fixedPair: Boolean = false
)

data class TransferConfirmation(
    val title: String,
    val details: List<String>,
    val warning: String,
    val confirm: String
)

data class LeaveConfirmation(
    val title: String,
    val detail: String,
    val note: String,
    val confirm: String,
    val operation: QueueOperation = QueueOperation.LEAVE_QUEUE,
    val danger: Boolean = true
)

/** A registration of the public queue as the page shows it, for choosing a friend and for names. */
data class PageRegistration(
    val registrationId: String?,
    val displayId: String,
    val machineId: String,
    val waiting: Boolean,
    val positionLabel: String?,
    val preference: PlayPreference?,
    val fixedPair: Boolean,
    val pendingCheckIn: Boolean,
    val deferredOnce: Boolean,
    val skipsOneTurn: Boolean,
    val temporarilyAway: Boolean
)

data class FriendRow(val id: String, val name: String, val reason: String, val description: String)

data class FriendEntry(val title: String, val description: String, val reason: String)

/**
 * Which remote action on a player's own registration can be carried out right now, the sentence
 * shown when one cannot, and the texts of the confirmations. Word for word the website's rules
 * (public-site/src/queue/queueActionAvailability.js), which are the terminal's and the server's.
 * WebParityTest holds the two together: change both in the same piece of work.
 */
object QueueActions {
    const val STOPPED_MACHINE_ACTION_NOTICE = "当前机台已停止使用，恢复正常使用前只能退出排队或转至其他机台。"
    const val SKIP_ONE_TURN_EXPLANATION = "下一次轮到时移至队尾，计一次轮空，随后自动解除。"
    const val TERMINAL_OFFLINE_REFUSAL = "现场终端暂时离线，无法执行这项操作。终端恢复同步后即可重试。"
    const val REMOTE_ACTIONS_OFF_REFUSAL = "现场未开启网页端远程操作，当前只能查看状态。"
    const val TRANSFER_CHOOSER_TITLE = "选择要转至的机台"
    const val TRANSFER_WAIT_LABEL = "转入后预计等待"
    const val TRANSFER_FIXED_PAIR_NOTE =
        "仅能容纳一人游玩的机台不能接收固定组合；如需转至这类机台，请先更改游玩偏好，解除固定组合。"
    const val PREFERENCE_RECOMMENDED_BADGE = "推荐"
    const val FRIEND_PAIR_SECTION_LABEL = "也可以"
    const val FRIEND_PAIR_ENTRY_TITLE = "与朋友共同游玩"
    const val FRIEND_PAIR_SELECT_TITLE = "选择朋友的登记"
    const val FRIEND_PAIR_SELECT_INTRO = "系统会以较靠后的登记为基准安排固定组合，并先检查是否有其他玩家因此延后。"
    const val FRIEND_PAIR_RULE = "组成固定组合时，两份登记中较靠前的一份会后移，不会延后其他玩家。"
    const val FRIEND_PAIR_NOTE =
        "固定组合建立后，系统不会再为这两份登记安排其他玩家共同游玩。为保持原有游玩轮次，其他允许他人加入的登记可能重新组合；游玩轮次没有推迟的登记不视为延后。"
    const val FRIEND_PAIR_CONSENT = "双方已经明确同意组成固定组合。"
    const val FRIEND_PAIR_CONSENT_MISSING = "请先确认两位玩家都同意组成固定组合。"
    const val FRIEND_PAIR_CONFIRM = "确认组成固定组合"
    const val FRIEND_PAIR_CHANGED = "等待顺序或登记状态已经发生变化，请返回后重新选择朋友。"
    const val RENAME_ENTRY_LABEL = "编辑登记昵称"
    const val RENAME_MAX_LENGTH = 18
    const val RENAME_TITLE = "修改登记昵称"
    const val RENAME_INTRO = "只修改这份登记显示的昵称，不会修改玩家资料。昵称应当能够让现场玩家确认这份登记对应的人。"
    const val RENAME_LABEL = "昵称"
    const val RENAME_PLACEHOLDER = "例如：Rin"
    const val RENAME_HINT = "请使用现场玩家能够认出的昵称。"
    const val RENAME_TAKEN_HINT = "这个昵称已有一份有效登记。"
    const val RENAME_MISSING = "请先填写新的登记昵称。"
    const val RENAME_TAKEN = "当前队列中已经有相同昵称的登记。"
    const val RENAME_SAVE = "保存昵称"
    const val REMEMBER_PREFERENCE_LABEL = "将本次选择保存为默认游玩偏好，以后不再询问。"
    const val ONLINE_REGISTRATION_CHECKED_IN_FACT = "线上登记，已签到"

    private const val ONLINE_REGISTRATION_NOT_PLAYED_REFUSAL = "已签到的线上登记在游玩一轮之前不能延后。"
    private const val DEFER_ONE_ROUND_USED_REFUSAL = "这份登记已暂缓过一次，游玩一轮之后才能再次暂缓。"
    private const val FRIEND_PAIR_ENTRY_DESCRIPTION = "与朋友组成固定组合，不会延后其他登记应当取得的游玩机会。"
    private const val FRIEND_PAIR_PLAYING_POSITION_REASON =
        "这份登记处于游玩位置。请在本轮结束、这份登记回到等待顺序后，再组成固定组合。"
    private const val FRIEND_PAIR_NO_CANDIDATE_REASON = "当前没有可用于组成固定组合的其他等待登记。"
    private const val FRIEND_PAIR_PENDING_CHECK_IN_REASON = "这份线上登记尚未完成现场签到，签到后才能组成固定组合。"

    // Nobody is held at a machine that cannot be played on.
    private val STOPPED_MACHINE_ACTION_MODES = setOf(QueueActionMode.LEAVE, QueueActionMode.TRANSFER)

    private val PLAYING_POSITION_REFUSALS = mapOf(
        QueueActionMode.DEFER to "处于游玩位置的登记不能暂缓一次，请先在现场终端撤回至等待顺序。",
        QueueActionMode.SKIP_ONE_TURN to "处于游玩位置的登记不能轮空一次，请先在现场终端撤回至等待顺序。",
        QueueActionMode.TEMPORARY_LEAVE to "处于游玩位置的登记不能暂时离开，请先在现场终端撤回至等待顺序。"
    )

    private val POSTPONEMENT_MODES = setOf(
        QueueActionMode.POSTPONE,
        QueueActionMode.DEFER,
        QueueActionMode.SKIP_ONE_TURN,
        QueueActionMode.TEMPORARY_LEAVE
    )

    // Operations that older terminals cannot carry out, offered only where the terminal has
    // declared them.
    private val TERMINAL_DECLARED_OPERATION_BY_MODE = mapOf(
        QueueActionMode.SKIP_ONE_TURN to "SKIP_ONE_TURN",
        QueueActionMode.CANCEL_SKIP_ONE_TURN to "CANCEL_SKIP_ONE_TURN",
        QueueActionMode.FRIEND_PAIR to "CREATE_FIXED_PAIR",
        QueueActionMode.RENAME to "RENAME_REGISTRATION"
    )

    private val TERMINAL_NOT_UPDATED_REFUSALS = mapOf(
        QueueActionMode.SKIP_ONE_TURN to "现场终端尚未更新，暂不能使用轮空一次。",
        QueueActionMode.CANCEL_SKIP_ONE_TURN to "现场终端尚未更新，暂不能使用这项操作。",
        QueueActionMode.FRIEND_PAIR to "现场终端尚未更新，暂不能使用这项操作。",
        QueueActionMode.RENAME to "现场终端尚未更新，暂不能使用这项操作。"
    )

    /** Cancelling a postponement takes effect at once, without a confirmation. */
    val POSTPONEMENT_CANCEL_OPERATIONS = mapOf(
        QueueActionMode.CANCEL_DEFER to QueueOperation.CANCEL_DEFER_ONE_ROUND,
        QueueActionMode.CANCEL_SKIP_ONE_TURN to QueueOperation.CANCEL_SKIP_ONE_TURN,
        QueueActionMode.CANCEL_TEMPORARY_LEAVE to QueueOperation.CANCEL_TEMPORARY_LEAVE
    )

    /** The limit of three skipped turns, stressed only once it is near. */
    fun skipOneTurnLimitNotice(skippedTurns: Int, subject: String = "这份登记"): String = when {
        skippedTurns >= 3 -> "${subject}已轮空 $skippedTurns 次。下一次轮到时，登记会被自动移除，而不会移至队尾。"
        skippedTurns == 2 -> "${subject}已轮空 2 次，这次将是第 3 次。此后再轮到时，如果仍设置了轮空一次或暂时离开，登记会被自动移除。"
        else -> ""
    }

    /** In the confirmation of 暂时离开: the turns already missed are kept and counted on. */
    fun temporaryLeaveRetainedTurnsNotice(skippedTurns: Int, subject: String = "这份登记"): String =
        if (skippedTurns > 0) "${subject}已轮空 $skippedTurns 次。再次暂时离开后，已轮空次数将继续累计。" else ""

    /** The time limit of an online registration that still has to check in. */
    fun onlineCheckInLimitText(restarted: Boolean = false, tellsHowToCheckIn: Boolean = false): String {
        val limit = if (restarted) {
            "这份登记的 30 分钟签到时限已重新开始计时。请在本次时限内完成现场签到；超过 30 分钟，或轮到进入游玩位置时仍未签到，这份登记会自动移除。"
        } else {
            "请在创建线上登记后的 30 分钟内完成现场签到。超过 30 分钟，或轮到进入游玩位置时仍未签到，这份登记会自动移除。"
        }
        return if (tellsHowToCheckIn) "${limit}请到现场扫描终端首页的二维码，或在现场终端点击本人的登记并选择“已到场”。" else limit
    }

    /**
     * Why [mode] cannot be sent for [registration] right now, or an empty string. [queueOperations]
     * is what the terminal declares (capabilities.queue_operations), null from older servers.
     */
    fun unavailableReason(
        terminalOnline: Boolean,
        remoteActions: Boolean,
        registration: AccountRegistration?,
        mode: QueueActionMode?,
        queueOperations: List<String>?
    ): String {
        if (!terminalOnline) return TERMINAL_OFFLINE_REFUSAL
        if (registration?.machineOperational == false && mode !in STOPPED_MACHINE_ACTION_MODES) {
            return STOPPED_MACHINE_ACTION_NOTICE
        }
        if (!remoteActions) return REMOTE_ACTIONS_OFF_REFUSAL
        if (registration?.position == RegistrationPlace.PLAYING) {
            PLAYING_POSITION_REFUSALS[mode]?.let { return it }
        }
        if (mode in POSTPONEMENT_MODES && registration?.onlineRegistrationNotPlayed == true) {
            return ONLINE_REGISTRATION_NOT_PLAYED_REFUSAL
        }
        if (mode == QueueActionMode.DEFER && registration?.deferOneRoundUsed == true) {
            return DEFER_ONE_ROUND_USED_REFUSAL
        }
        val declaredOperation = TERMINAL_DECLARED_OPERATION_BY_MODE[mode]
        if (declaredOperation != null && !(queueOperations != null && declaredOperation in queueOperations)) {
            return TERMINAL_NOT_UPDATED_REFUSALS.getValue(mode!!)
        }
        return ""
    }

    fun postponeChooserHeading(registration: AccountRegistration?): ChooserHeading =
        if (registration?.fixedPair == true) {
            ChooserHeading("延后这组登记", "这组登记是固定组合，所选方式会同时作用于两份登记。")
        } else {
            ChooserHeading("延后这份登记", "暂不能游玩时，请选择一种方式。三种方式的区别如下。")
        }

    /**
     * The three cards. [unavailableReason] gives the shared reason for a mode, or an empty
     * string; the venue's rules for 暂缓一次 and 暂时离开 come first.
     */
    fun postponeChoiceCards(rules: QueueRules?, unavailableReason: (QueueActionMode) -> String): List<PostponeCard> = listOf(
        PostponeCard(
            mode = QueueActionMode.DEFER,
            title = "暂缓一次",
            summary = "跳过一次，位置不变",
            facts = listOf(
                "适用" to "仍在现场，只是这一次轮到时还没有准备好。",
                "轮到时" to "跳过这一次进入游玩位置的机会，登记保持当前顺序；本轮由其余在场的登记重新组合。",
                "结束" to "跳过一次后自动解除，不需要再操作。"
            ),
            reason = if (rules?.allowDeferOneRound == false) "系统规则不允许暂缓一次。" else unavailableReason(QueueActionMode.DEFER)
        ),
        PostponeCard(
            mode = QueueActionMode.SKIP_ONE_TURN,
            title = "轮空一次",
            summary = "轮到时移至队尾",
            facts = listOf(
                "适用" to "需要晚些再游玩，在重新排一次队的时间内可以回来。",
                "轮到时" to "下一次轮到时移至队尾，计一次轮空；本轮由其余在场的登记重新组合。",
                "结束" to "移至队尾后自动解除，不需要再操作；轮空次数与暂时离开合并计算。"
            ),
            reason = unavailableReason(QueueActionMode.SKIP_ONE_TURN)
        ),
        PostponeCard(
            mode = QueueActionMode.TEMPORARY_LEAVE,
            title = "暂时离开",
            summary = "离开期间轮空，返回后取消",
            facts = listOf(
                "适用" to "需要离开现场一段时间。",
                "轮到时" to "每次轮到都移至队尾，计一次轮空；离开期间不参与游玩组合。",
                "结束" to "返回后手动取消暂时离开；第 4 次轮到时，登记会被自动移除。"
            ),
            reason = if (rules?.allowTemporaryLeave == false) "系统规则不允许暂时离开。" else unavailableReason(QueueActionMode.TEMPORARY_LEAVE)
        )
    )

    /** The confirmation after a card; null for any other mode. */
    fun postponeConfirmation(registration: AccountRegistration?, mode: QueueActionMode?): PostponeConfirmation? {
        if (registration == null) return null
        val pair = registration.fixedPair
        val subject = if (pair) "这组登记" else "“${registration.displayId}”"
        val skippedTurns = registration.temporaryAwaySkippedTurns
        return when (mode) {
            QueueActionMode.DEFER -> PostponeConfirmation(
                title = if (pair) "确认整组暂缓一次？" else "确认暂缓一次？",
                detail = if (pair) {
                    "下一次轮到${subject}时，整组不会进入游玩位置。两份登记保持当前顺序，并在跳过这次机会后自动解除暂缓。"
                } else {
                    "下一次轮到${subject}时不会进入游玩位置。这份登记保持当前顺序，并在跳过这次机会后自动解除暂缓。"
                },
                limitNotice = "",
                note = "暂缓的登记在跳过的这一轮不占用共同游玩位置；系统会按照其余在场登记的游玩偏好重新组合。",
                confirm = "确认暂缓一次",
                operation = QueueOperation.DEFER_ONE_ROUND
            )
            QueueActionMode.SKIP_ONE_TURN -> PostponeConfirmation(
                title = if (pair) "确认整组轮空一次？" else "确认轮空一次？",
                detail = if (pair) {
                    "下一次轮到${subject}时，整组不会进入游玩位置，而会一起按一次轮空移至当前队尾；轮空一次随即自动解除。"
                } else {
                    "下一次轮到${subject}时不会进入游玩位置，而会按一次轮空移至当前队尾；轮空一次随即自动解除。"
                },
                limitNotice = skipOneTurnLimitNotice(skippedTurns, subject),
                note = "轮空的登记不会占用共同游玩位置，系统会按照其余在场登记的游玩偏好重新组合。轮到之前，可以从登记菜单取消轮空一次。",
                confirm = "确认轮空一次",
                operation = QueueOperation.SKIP_ONE_TURN
            )
            QueueActionMode.TEMPORARY_LEAVE -> PostponeConfirmation(
                title = if (pair) "确认整组暂时离开？" else "确认暂时离开？",
                detail = "下一次轮到${subject}时不会进入游玩位置，而会按一次轮空移至当前队尾；之后每次轮到时仍会移至队尾。",
                limitNotice = temporaryLeaveRetainedTurnsNotice(skippedTurns, subject),
                note = "暂时离开的登记不会占用共同游玩位置，系统会按照其余在场登记的游玩偏好重新组合。玩家返回后，需要从登记菜单手动取消暂时离开。累计轮空 3 次后，第 4 次轮到时仍未取消，登记会自动移除；已轮空次数会在游玩一轮后清零。",
                confirm = "确认暂时离开",
                operation = QueueOperation.TEMPORARILY_LEAVE
            )
            else -> null
        }
    }

    /** The label of the entry for moving machines: the machine's name when there is only one other. */
    /**
     * The third round button of 我的排队 (design 4.1), which is also the second button of the
     * ongoing notification (design 4.4): 延后这份登记, or the cancelling of the postponement chosen.
     */
    fun postponeEntry(deferredOnce: Boolean, skipsOneTurn: Boolean, temporarilyAway: Boolean): Pair<QueueActionMode, String> =
        when {
            deferredOnce -> QueueActionMode.CANCEL_DEFER to "取消暂缓一次"
            skipsOneTurn -> QueueActionMode.CANCEL_SKIP_ONE_TURN to "取消轮空一次"
            temporarilyAway -> QueueActionMode.CANCEL_TEMPORARY_LEAVE to "取消暂时离开"
            else -> QueueActionMode.POSTPONE to "延后这份登记"
        }

    fun transferEntryLabel(otherMachines: List<RemoteMachine>?): String =
        if (otherMachines?.size == 1) "转至 ${otherMachines[0].name}" else "转至其他机台"

    /** Why [registration] cannot move to [machine], or an empty string. */
    fun transferTargetUnavailableReason(registration: AccountRegistration?, machine: RemoteMachine?): String {
        if (registration == null || machine == null) return ""
        if (!machine.operational) return "${machine.name} 已停止使用，暂不能转入。"
        if (machine.capacity == 1 && registration.fixedPair) {
            return "${machine.name} 仅能容纳一人游玩，请先解除固定组合再转入。"
        }
        if (machine.registrationCount >= 20) return "${machine.name} 的登记将超过 20 份，无法接收这份登记。"
        return ""
    }

    /** Why the entry for moving machines is grey, or an empty string. */
    fun transferEntryUnavailableReason(registration: AccountRegistration?, otherMachines: List<RemoteMachine>?): String {
        if (registration == null) return ""
        if (otherMachines.isNullOrEmpty()) return "当前没有其他已配置的机台。"
        if (otherMachines.size == 1) return transferTargetUnavailableReason(registration, otherMachines[0])
        val anyTakes = otherMachines.any { machine ->
            machine.available && transferTargetUnavailableReason(registration, machine).isEmpty()
        }
        return if (anyTakes) "" else "其他机台当前都不能接收这份登记。"
    }

    /** The rows of 选择要转至的机台; a machine that cannot take the registration gives its reason. */
    fun transferChooserRows(
        registration: AccountRegistration?,
        otherMachines: List<RemoteMachine>?,
        waitingPositionCounts: Map<String, Int> = emptyMap()
    ): List<TransferRow> = otherMachines.orEmpty().map { machine ->
        val reason = transferTargetUnavailableReason(registration, machine)
        TransferRow(
            id = machine.id,
            name = machine.name,
            reason = reason,
            description = reason.ifEmpty {
                WaitEstimateCopy.machineQueueSummary(
                    registrationCount = machine.registrationCount,
                    waitingPositionCount = waitingPositionCounts[machine.id],
                    emptyText = "当前没有登记。"
                )
            },
            wait = if (reason.isNotEmpty()) "" else WaitEstimateCopy.newRegistrationWaitText(machine.estimatedWaitMinutes)
        )
    }

    private fun registrationName(registration: AccountRegistration): String = "“${registration.displayId}”"

    /** What a fixed pair keeps of its postponement when it is released. */
    private fun fixedPairAbsenceRetention(registration: AccountRegistration): String = when {
        registration.deferredOnce -> "两份登记的暂缓一次不会因解除固定组合而取消。"
        registration.skipsOneTurn -> "两份登记的轮空一次不会因解除固定组合而取消。"
        registration.temporarilyAway ->
            "两份登记当前的暂时离开状态和已轮空 ${registration.temporaryAwaySkippedTurns} 次不会因解除组合而清除。"
        else -> ""
    }

    /** What the other registration of a fixed pair keeps when this one leaves. */
    private fun remainingPartnerAbsence(registration: AccountRegistration): String = when {
        registration.deferredOnce -> "另一份登记仍将暂缓一次，并会在下一次轮到后自动解除。"
        registration.skipsOneTurn -> "另一份登记仍将轮空一次，并会在下一次轮到时移至队尾。"
        registration.temporarilyAway ->
            "另一份登记仍保持暂时离开和已轮空 ${registration.temporaryAwaySkippedTurns} 次，返回后需要手动取消。"
        else -> ""
    }

    /** How a member of a fixed pair reads in place of its play preference. */
    fun fixedPairStateText(partnerName: String?): String =
        if (!partnerName.isNullOrEmpty()) "与“$partnerName”共同游玩" else "与朋友共同游玩"

    /** The second question when a member of a fixed pair has chosen a play preference. */
    fun releaseFixedPairConfirmation(
        registration: AccountRegistration?,
        preference: PlayPreference?,
        partnerName: String? = null
    ): ReleaseFixedPairConfirmation? {
        if (registration == null) return null
        val own = registrationName(registration)
        val partner = if (!partnerName.isNullOrEmpty()) "“$partnerName”" else "另一份登记"
        val preferences = if (preference == PlayPreference.OPEN_TO_JOIN) {
            "两份登记的游玩偏好都会改为允许他人加入"
        } else {
            "${own}的游玩偏好会改为单人游玩，${partner}的游玩偏好会改为允许他人加入"
        }
        val effect = if (registration.position == RegistrationPlace.PLAYING) {
            "本轮游玩结束后生效"
        } else {
            "系统会按照等待顺序重新组成等待位置"
        }
        return ReleaseFixedPairConfirmation(
            title = "解除固定组合？",
            detail = "确认后，${own}和${partner}的固定组合会解除。$preferences，$effect。${fixedPairAbsenceRetention(registration)}",
            confirm = "确认解除固定组合"
        )
    }

    /** Whether confirming 更改游玩偏好 with [preference] releases the fixed pair of [registration]. */
    fun preferenceChangeReleasesFixedPair(registration: AccountRegistration?, preference: PlayPreference?): Boolean =
        registration?.fixedPair == true && registration.machineCapacity > 1 && preference != null

    fun preferenceChooserText(registration: AccountRegistration?): PreferenceChooserText = PreferenceChooserText(
        title = "更改游玩偏好",
        intro = if (registration?.position == RegistrationPlace.PLAYING) {
            "新的选择只用于本次排队，本轮游玩结束后生效；玩家资料中的默认游玩偏好不会改变。"
        } else {
            "新的选择只用于本次排队，并会用于重新划分等待位置；玩家资料中的默认游玩偏好不会改变。"
        },
        fixedPairNote = if (registration?.fixedPair == true) {
            "当前属于固定组合。改为单人游玩或允许他人加入时，双方的固定组合会同时解除。${fixedPairAbsenceRetention(registration)}"
        } else {
            ""
        },
        singleMachineNote = if (registration?.machineCapacity == 1) "当前机台仅能容纳一人游玩，这份登记使用“单人游玩”。" else ""
    )

    /** The option marked when 更改游玩偏好 opens; a member of a fixed pair has neither. */
    fun initialPreferenceChoice(registration: AccountRegistration?): PlayPreference? =
        if (registration?.fixedPair == true) null else registration?.preference

    /** Where the two passing tick boxes start when 更改游玩偏好 opens. */
    fun initialPassingChoices(registration: AccountRegistration?): PassingChoices {
        val allowsPassing = registration?.allowsPassing == true
        val fixedPair = registration?.fixedPair == true
        return PassingChoices(passing = allowsPassing && !fixedPair, pairPassing = allowsPassing && fixedPair)
    }

    /** The description of each play preference, as on the terminal's 更改游玩偏好. */
    fun preferenceDescription(preference: PlayPreference): String = when (preference) {
        PlayPreference.SOLO -> "这份登记将独自占用一个等待位置。"
        PlayPreference.OPEN_TO_JOIN -> "与其他允许他人加入的登记组成共同游玩，通常可以缩短等待时间；每轮最多两人。"
    }

    /** Whether the fixed pair's tick box differs from the pair's state; null where it is not offered. */
    fun fixedPairPassingChanged(
        registration: AccountRegistration?,
        preference: PlayPreference?,
        pairPassing: Boolean?
    ): Boolean {
        if (registration == null || pairPassing == null || !registration.fixedPair) return false
        if (preference != null) return false
        return pairPassing != registration.allowsPassing
    }

    /**
     * The commands of one 更改游玩偏好 confirmation, in the order the terminal receives them: the
     * play preference, the tick box that lets others pass, and the tick box for the two machines.
     * [pairedTick], [passing] and [pairPassing] are null where the panel does not offer that box.
     */
    fun preferenceChangeCommands(
        registration: AccountRegistration?,
        preference: PlayPreference?,
        pairedTick: Boolean? = null,
        passing: Boolean? = null,
        pairPassing: Boolean? = null
    ): List<QueueCommand> {
        if (registration == null) return emptyList()
        val preferenceChosen = preference != null
        val choosesPreference = registration.machineCapacity > 1 && preferenceChosen
        val nextPreference = if (choosesPreference) preference else registration.preference
        val preferenceChanged = choosesPreference &&
            (preference != registration.preference || registration.fixedPair)
        val ownPassing = !registration.fixedPair && registration.allowsPassing
        val passingChanged = passing != null && nextPreference == PlayPreference.SOLO &&
            (!registration.fixedPair || choosesPreference) && passing != ownPassing
        val pairPassingChanged = registration.machineCapacity > 1 &&
            fixedPairPassingChanged(registration, preference, pairPassing)
        val pairedChanged = pairedTick != null && pairedTick != registration.alsoQueuesAtPairedMachine
        val commands = mutableListOf<QueueCommand>()
        if (preferenceChanged || (preferenceChosen && !passingChanged && !pairedChanged)) {
            commands += QueueCommand(QueueOperation.CHANGE_PLAY_PREFERENCE, mapOf("preference" to preference!!.name))
        }
        if (passingChanged) {
            commands += QueueCommand(QueueOperation.SET_ALLOWS_PASSING, mapOf("allows_passing" to passing))
        }
        if (pairPassingChanged) {
            commands += QueueCommand(
                QueueOperation.SET_ALLOWS_PASSING,
                mapOf("allows_passing" to pairPassing),
                fixedPair = true
            )
        }
        if (pairedChanged) {
            commands += QueueCommand(
                QueueOperation.SET_PAIRED_MACHINE_QUEUEING,
                mapOf("also_queues_at_paired_machine" to pairedTick)
            )
        }
        return commands
    }

    /** [pairedNotice] is what a transfer by hand means for a ticked registration, or empty. */
    fun transferConfirmation(
        registration: AccountRegistration?,
        target: RemoteMachine?,
        pairedNotice: String = ""
    ): TransferConfirmation? {
        if (registration == null || target == null) return null
        val details = mutableListOf(
            "确认后，${registrationName(registration)}会从 ${registration.machineName} 移出，并加入 ${target.name} 的队尾。"
        )
        if (registration.fixedPair) {
            details += "这份登记属于固定组合。只将其中一份转至 ${target.name} 会解除固定组合；转入的登记和留在原机台的登记都会恢复为允许他人加入。"
        }
        if (target.capacity == 1) {
            details += "${target.name} 仅能容纳一人游玩。转入后，这份登记会使用“单人游玩”；玩家资料中的默认游玩偏好不会改变。之后转回支持共同游玩的机台时，这份登记仍会保持“单人游玩”；需要时，请手动更改本次游玩偏好。"
        }
        if (pairedNotice.isNotEmpty()) details += pairedNotice
        if (registration.temporarilyAway) {
            val skipped = registration.temporaryAwaySkippedTurns
            details += if (registration.fixedPair) {
                "两份登记的暂时离开状态和已轮空 $skipped 次都会保留；转入后仍需手动取消。"
            } else {
                "暂时离开状态和已轮空 $skipped 次会保留；转入后仍需手动取消。"
            }
        } else if (registration.skipsOneTurn) {
            // Arriving at the tail already does what 轮空一次 would.
            details += if (registration.fixedPair) {
                "转入登记已在队尾，不再轮空；留在原机台的登记仍将轮空一次。"
            } else {
                "转入后已在队尾，不再轮空。"
            }
        } else if (registration.deferredOnce) {
            details += if (registration.fixedPair) {
                "转入登记不再暂缓；留在原机台的登记仍将暂缓一次。"
            } else {
                "转入后不再暂缓。"
            }
        }
        return TransferConfirmation(
            title = "转至 ${target.name}？",
            details = details,
            warning = "原机台上的当前位置不会保留。即使之后再次转回 ${registration.machineName}，也只能加入转回时的队尾。转入后，等待位置会按照 ${target.name} 的等待顺序和游玩偏好重新划分。",
            confirm = "确认转至 ${target.name}"
        )
    }

    fun leaveConfirmation(registration: AccountRegistration?): LeaveConfirmation? {
        if (registration == null) return null
        val name = registrationName(registration)
        var detail = "${name}退出后，这份登记将立即失效。"
        if (registration.fixedPair) {
            detail += "固定组合也会解除；另一份登记会保留在原位置，并恢复为允许他人加入。${remainingPartnerAbsence(registration)}"
        }
        detail += "如需继续游玩，需要重新加入队尾。"
        return LeaveConfirmation(
            title = "退出排队？",
            detail = detail,
            // Somebody away from the venue cannot see the playing position.
            note = if (registration.position == RegistrationPlace.PLAYING) {
                "游玩位置中的空缺不会自动由等待顺序中的下一组登记补入。"
            } else {
                ""
            },
            confirm = "确认退出"
        )
    }

    /** Why a postponed registration cannot form a fixed pair; [ending] is the action it waits for. */
    private fun fixedPairPostponedReason(
        deferredOnce: Boolean,
        skipsOneTurn: Boolean,
        temporarilyAway: Boolean,
        ending: String
    ): String = when {
        deferredOnce -> "这份登记将暂缓一次，取消后才能$ending。"
        skipsOneTurn -> "这份登记将轮空一次，取消后才能$ending。"
        temporarilyAway -> "这份登记处于暂时离开状态，取消后才能$ending。"
        else -> ""
    }

    /**
     * The rows of 选择朋友的登记: the other registrations that wait at the registration's machine
     * and belong to no fixed pair, in the page's order.
     */
    fun friendPairCandidateRows(
        registration: AccountRegistration?,
        pageRegistrations: List<PageRegistration>?
    ): List<FriendRow> {
        if (registration == null || registration.position != RegistrationPlace.WAITING) return emptyList()
        return pageRegistrations.orEmpty()
            .filter { candidate ->
                !candidate.registrationId.isNullOrEmpty() &&
                    candidate.registrationId != registration.registrationId &&
                    candidate.machineId == registration.machineId &&
                    candidate.waiting && !candidate.fixedPair
            }
            .map { candidate ->
                val reason = if (candidate.pendingCheckIn) {
                    FRIEND_PAIR_PENDING_CHECK_IN_REASON
                } else {
                    fixedPairPostponedReason(
                        candidate.deferredOnce,
                        candidate.skipsOneTurn,
                        candidate.temporarilyAway,
                        "组成固定组合"
                    )
                }
                val preference = if (candidate.preference == PlayPreference.SOLO) "单人游玩" else "允许他人加入"
                FriendRow(
                    id = candidate.registrationId!!,
                    name = candidate.displayId,
                    reason = reason,
                    description = reason.ifEmpty {
                        "${candidate.positionLabel?.takeIf { it.isNotEmpty() } ?: "等待顺序"}·$preference。"
                    }
                )
            }
    }

    /** Whether 更改游玩偏好 offers 与朋友共同游玩 for [registration]. */
    fun friendPairOffered(registration: AccountRegistration?, queueOperations: List<String>?): Boolean =
        registration != null && !registration.fixedPair && registration.machineCapacity > 1 &&
            queueOperations != null && "CREATE_FIXED_PAIR" in queueOperations

    /** The row under 也可以: its description, or, greyed, why it cannot be used right now. */
    fun friendPairEntry(registration: AccountRegistration?, pageRegistrations: List<PageRegistration>?): FriendEntry {
        val reason = if (registration == null) {
            ""
        } else {
            fixedPairPostponedReason(
                registration.deferredOnce,
                registration.skipsOneTurn,
                registration.temporarilyAway,
                FRIEND_PAIR_ENTRY_TITLE
            ).ifEmpty {
                if (registration.position == RegistrationPlace.PLAYING) {
                    FRIEND_PAIR_PLAYING_POSITION_REASON
                } else if (friendPairCandidateRows(registration, pageRegistrations).isNotEmpty()) {
                    ""
                } else {
                    FRIEND_PAIR_NO_CANDIDATE_REASON
                }
            }
        }
        return FriendEntry(
            title = FRIEND_PAIR_ENTRY_TITLE,
            description = reason.ifEmpty { FRIEND_PAIR_ENTRY_DESCRIPTION },
            reason = reason
        )
    }

    /** Whether the pencil of 修改登记昵称 is shown. */
    fun registrationRenameOffered(registration: AccountRegistration?, queueOperations: List<String>?): Boolean =
        registration != null && !registration.onlineRegistrationPendingCheckIn &&
            queueOperations != null && "RENAME_REGISTRATION" in queueOperations

    /** A nickname as it is typed: at most 18 characters, counted as the terminal counts them. */
    fun limitRegistrationName(value: String?): String {
        val text = value.orEmpty()
        val count = text.codePointCount(0, text.length)
        if (count <= RENAME_MAX_LENGTH) return text
        return text.substring(0, text.offsetByCodePoints(0, RENAME_MAX_LENGTH))
    }

    /** Whether another registration of the queue already shows [name], at any machine. */
    fun registrationNameTaken(
        name: String?,
        registration: AccountRegistration?,
        pageRegistrations: List<PageRegistration>?
    ): Boolean {
        val wanted = name.orEmpty().trim().lowercase()
        if (wanted.isEmpty()) return false
        return pageRegistrations.orEmpty().any { candidate ->
            candidate.registrationId != registration?.registrationId &&
                candidate.displayId.trim().lowercase() == wanted
        }
    }

    /** Whether the row 将本次选择保存为默认游玩偏好 is shown while joining. */
    fun rememberPreferenceOffered(asksPreference: Boolean, queueOperations: List<String>?): Boolean =
        asksPreference && queueOperations != null && "RENAME_REGISTRATION" in queueOperations
}
