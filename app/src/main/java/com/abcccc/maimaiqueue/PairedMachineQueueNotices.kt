package com.abcccc.maimaiqueue

/*
 * Text about letting the system arrange a registration between the two machines of a pair.
 *
 * The wording follows docs/copywriting-guide.md, subsection 自动在两台机台之间安排登记:
 * the feature is named 自动在两台机台之间安排登记; after 允许 / 已允许 the sentence says
 * 系统在……之间安排登记; the move itself is 自动转至. Nothing shown to players or staff speaks of
 * queueing at two machines. A text that is attached to one registration calls that
 * registration's machine 当前机台 and names only the other machine.
 */

/**
 * What a confirmation says before an action changes a waiting place by hand: the registrations
 * named here will not be arranged to the other machine until they have played a round.
 * Returns null when no registration is affected.
 */
internal fun pairedMachinePlaceGivenUpNotice(
    displayIds: List<String>,
    operationWord: String,
    pairedMachineName: String
): String? {
    if (displayIds.isEmpty()) return null
    val names = displayIds.take(3).joinToString("、") { "“$it”" }
    val suffix = if (displayIds.size > 3) "等 ${displayIds.size} 份登记" else ""
    val subject = if (displayIds.size == 1) "这份登记" else "这些登记"
    return "$names${suffix}已允许系统在当前机台和 $pairedMachineName 之间安排登记。" +
        "${operationWord}后，${subject}游玩一轮之前，不会被安排到另一机台。"
}

/** The same notice for a screen that cannot tell in advance which registrations will be moved. */
internal const val PAIRED_MACHINE_PLACE_GIVEN_UP_GENERAL_NOTICE =
    "已允许系统在两台机台之间安排的登记被移动后，游玩一轮之前不会被安排到另一机台。"

/** The label of the tick box. */
internal fun pairedMachineArrangementLabel(pairedMachineName: String): String =
    "允许系统在当前机台和 $pairedMachineName 之间安排登记"

/** The small text under the tick box. */
internal const val PAIRED_MACHINE_ARRANGEMENT_HINT =
    "开启后，这份登记将在符合条件时自动转至能够更早安排游玩的机台。"

/** Said of a registration that the system leaves at its machine until it has played. */
internal const val PAIRED_MACHINE_ARRANGEMENT_NOT_BEFORE_A_ROUND =
    "这份登记游玩一轮之前，不会被安排到另一机台。"

/**
 * The small text under the tick box while it is being turned on for a registration that is
 * already waiting: the choice only counts after that registration has played a round.
 */
internal const val PAIRED_MACHINE_ARRANGEMENT_STARTS_LATER_HINT =
    PAIRED_MACHINE_ARRANGEMENT_HINT + PAIRED_MACHINE_ARRANGEMENT_NOT_BEFORE_A_ROUND

internal const val PAIRED_MACHINE_ARRANGEMENT_FIXED_PAIR_REASON = "固定组合只能在当前机台游玩。"

/** The name of the feature, used where it has to be named: the title of its explanation. */
internal const val PAIRED_MACHINE_ARRANGEMENT_DETAILS_TITLE = "自动在两台机台之间安排登记"

/** One paragraph of the explanation, optionally followed by a short list. */
internal data class PairedMachineArrangementParagraph(
    val text: String,
    val items: List<String> = emptyList()
)

/**
 * How long a preview is shown at least before the registration is moved, in minutes. Players
 * are told this number; the other limits of the rules are internal and stay unnamed.
 */
internal val PAIRED_MACHINE_ARRANGEMENT_LEAD_MINUTES: Long =
    PairedArrangementRules().leadMillis / 60_000L

/**
 * The explanation. It opens by itself the first time the box is turned on, and at any time
 * through the question mark beside the tick box.
 */
internal fun pairedMachineArrangementDetails(
    pairedMachineName: String,
    leadMinutes: Long = PAIRED_MACHINE_ARRANGEMENT_LEAD_MINUTES
): List<PairedMachineArrangementParagraph> = listOf(
    PairedMachineArrangementParagraph("开启后，这份登记仍在当前机台排队。"),
    PairedMachineArrangementParagraph(
        "$pairedMachineName 能够更早安排这份登记游玩时，其等待顺序中会显示预览。" +
            "预览持续显示至少 $leadMinutes 分钟后，登记才会自动转至 $pairedMachineName 并进入游玩位置。"
    ),
    PairedMachineArrangementParagraph(
        "这份登记可能比当前机台的预计时间更早被安排游玩。" +
            "预览显示一段时间后，系统会发送排队通知。请留意现场提示和通知，合理安排时间。"
    ),
    PairedMachineArrangementParagraph(
        "自动转至 $pairedMachineName 后未到场时，登记会回到当前机台原来的等待顺序，" +
            "未到场记录不会增加，这项选择同时取消。"
    ),
    PairedMachineArrangementParagraph(
        "游玩一轮之后，登记会保留在上次游玩的机台，这项选择保持开启。"
    ),
    PairedMachineArrangementParagraph(
        "以下情况，登记不会被安排到另一机台：",
        listOf(
            "暂缓一次、轮空一次、暂时离开和待签到期间。",
            "等待顺序被调整、登记从游玩位置撤回，或在排队期间开启这项选择之后，直到这份登记游玩一轮。",
            "固定组合。"
        )
    ),
    PairedMachineArrangementParagraph("可以在“更改游玩偏好”中取消。")
)

/** Shown under the button while the explanation that opened by itself cannot be closed yet. */
internal fun pairedMachineArrangementCountdown(remainingSeconds: Int): String =
    "$remainingSeconds 秒后可以关闭"

/** What a registration's menu says about a preview that announces an arrangement. */
internal sealed interface PairedMachineArrangementAnnouncement {
    /** The preview is shown; the registration may be moved from [clockTime] on. */
    data class NotBefore(val clockTime: String) : PairedMachineArrangementAnnouncement

    /** The preview has been shown long enough: the move may happen at any moment. */
    data object AnyMoment : PairedMachineArrangementAnnouncement

    /** The preview is shown, but nothing is arranged while a round runs unusually long. */
    data object Held : PairedMachineArrangementAnnouncement
}

/**
 * The sentence that tells of a preview announcing a move, as a registration's own entry shows
 * it; null while nothing is announced. It is the part of the status line that is set in colour.
 */
internal fun pairedMachineArrangementAnnouncementSentence(
    pairedMachineName: String,
    announcement: PairedMachineArrangementAnnouncement?,
    /**
     * The position at which the other machine shows the preview, such as B1. Named when known
     * (maintainer, 2026-11-25: "合理引用位置编号"); otherwise the machine is named.
     */
    previewPosition: String? = null
): String? {
    val previewShown = if (previewPosition != null) {
        "$pairedMachineName 的位置 $previewPosition 已显示这份登记的预览"
    } else {
        "$pairedMachineName 的等待顺序中已显示这份登记的预览"
    }
    // A machine name is set off by a space (docs/copywriting-guide.md); 该位置 is not.
    val destination = if (previewPosition != null) "该位置" else " $pairedMachineName"
    return when (announcement) {
        null -> null
        is PairedMachineArrangementAnnouncement.NotBefore ->
            "$previewShown，最早 ${announcement.clockTime} 之后，" +
                "这份登记可能自动转至$destination，请合理安排时间。"
        PairedMachineArrangementAnnouncement.AnyMoment ->
            "$previewShown，这份登记随时可能自动转至$destination，请合理安排时间。"
        // Paused: the preview stays shown and says why nothing is arranged for now.
        PairedMachineArrangementAnnouncement.Held ->
            "$previewShown。$PAIRED_ARRANGEMENT_PAUSED_REASON，恢复后继续计时。"
    }
}

/**
 * The line a registration's menu shows while the box is on, in three parts so that the sentence
 * about a running announcement can be set in colour.
 */
internal data class PairedMachineArrangementStatusText(
    val before: String,
    /** The announcement; null while there is none. */
    val highlighted: String?,
    val after: String
) {
    val plain: String get() = before + highlighted.orEmpty() + after
}

internal fun pairedMachineArrangementStatusText(
    pairedMachineName: String,
    waitsForNextRound: Boolean,
    announcement: PairedMachineArrangementAnnouncement? = null,
    previewPosition: String? = null
): PairedMachineArrangementStatusText {
    val allowed = "已允许系统在当前机台和 $pairedMachineName 之间安排登记。"
    val cancel = "可以在“更改游玩偏好”中取消。"
    val announced = pairedMachineArrangementAnnouncementSentence(pairedMachineName, announcement, previewPosition)
    return when {
        waitsForNextRound -> PairedMachineArrangementStatusText(
            before = allowed + PAIRED_MACHINE_ARRANGEMENT_NOT_BEFORE_A_ROUND,
            highlighted = null,
            after = cancel
        )
        announced != null -> PairedMachineArrangementStatusText(allowed, announced, cancel)
        else -> PairedMachineArrangementStatusText(
            before = allowed + "$pairedMachineName 能够更早安排这份登记游玩时，其等待顺序中会显示预览。",
            highlighted = null,
            after = cancel
        )
    }
}

/**
 * The line a registration's menu shows while the box is on, so that it is visible at a glance
 * and says where it can be cancelled.
 */
internal fun pairedMachineArrangementStatus(
    pairedMachineName: String,
    waitsForNextRound: Boolean,
    announcement: PairedMachineArrangementAnnouncement? = null
): String =
    pairedMachineArrangementStatusText(pairedMachineName, waitsForNextRound, announcement).plain

/**
 * The small line under a registration on the queue screen while a preview at the other machine
 * announces a move. It stands in place of the play preference and is set in colour.
 */
internal fun pairedMachineArrangementTileNotice(pairedMachineName: String): String =
    "可能转至 $pairedMachineName"

/**
 * Whether the tile of a waiting registration says so. Also while the count of the announcement
 * is paused (a round has run over): the other machine keeps showing the preview then, marked as
 * paused, so the tile keeps naming its position (maintainer, 2026-11-28, U4: “按你的建议”).
 */
internal fun announcesPairedArrangement(
    registration: Registration,
    record: PairedArrangementRecord?
): Boolean = registration.alsoQueuesAtPairedMachine && record?.previewSinceMillis != null

/** The small line of a grey preview whose count is paused, in place of its play preference. */
internal const val PAIRED_PREVIEW_PAUSED_TILE_STATE = "暂停安排"

/**
 * Why nothing is arranged for now, said where a paused preview is explained. The limit itself
 * is internal and not named.
 */
internal const val PAIRED_ARRANGEMENT_PAUSED_REASON =
    "其中一台机台本轮游玩时间较长，系统暂停在两台机台之间安排登记"

/*
 * The dialog that the grey entry standing for a registration of the other machine opens. It
 * tells that registration's own case instead of the same sentences for every one (maintainer,
 * 2026-11-28: “只是显示固定的文字太生硬了”; mockup approved as drawn, 甲 in
 * tmp/claude-work/ui-review/arrival-preview-mockup.html). Its title is the nickname, as in the
 * registration menu. [homeMachineName] is where the registration waits, [previewMachineName]
 * the machine that shows the preview; positions are named as the screen numbers them (A3, B1).
 */

/** The line under the nickname: where it waits and why it is shown here. */
internal fun pairedPreviewIntro(homeMachineName: String, previewMachineName: String): String =
    "这份登记在 $homeMachineName 排队。$previewMachineName 能够更早安排这份登记游玩，因此在此显示预览。"

/** The heading of the card for the place it holds now. */
internal const val PAIRED_PREVIEW_HOME_LABEL = "目前排队"

/** The heading of the card for the preview; the same words as on its own tile (可能转至 B1). */
internal const val PAIRED_PREVIEW_DESTINATION_LABEL = "可能转至"

/** The section about when the move may happen. */
internal const val PAIRED_PREVIEW_MOVE_SECTION = "自动转至"

/** Closes the dialog and opens the registration's own menu at its machine. */
internal const val PAIRED_PREVIEW_OPEN_REGISTRATION = "查看这份登记"

/** Under the preview card when a registration of that machine shares the position. */
internal fun pairedPreviewPartnerLine(partnerDisplayId: String): String =
    "预计与“$partnerDisplayId”共同游玩"

/**
 * The sentence in blue. Before the preview has been timed (its record follows within about
 * 30 seconds) the rule is told without a time; while the count is held (paused), why.
 */
internal fun pairedPreviewMoveSentence(
    previewPosition: String,
    announcement: PairedMachineArrangementAnnouncement?,
    leadMinutes: Long = PAIRED_MACHINE_ARRANGEMENT_LEAD_MINUTES
): String = when (announcement) {
    is PairedMachineArrangementAnnouncement.NotBefore ->
        "最早 ${announcement.clockTime} 之后，这份登记可能自动转至位置 $previewPosition。"
    PairedMachineArrangementAnnouncement.AnyMoment ->
        "这份登记随时可能自动转至位置 $previewPosition。"
    PairedMachineArrangementAnnouncement.Held ->
        "$PAIRED_ARRANGEMENT_PAUSED_REASON；恢复后继续计时，满 $leadMinutes 分钟后这份登记才可能自动转至位置 $previewPosition。"
    null ->
        "预览持续显示至少 $leadMinutes 分钟后，这份登记才会自动转至位置 $previewPosition。"
}

/** The right end of the bar while the count is paused. */
internal const val PAIRED_PREVIEW_PAUSED_END_LABEL = "已暂停计时"

/** The left end of the progress bar; [clockTime] is null before the preview is timed. */
internal fun pairedPreviewStartLabel(clockTime: String?): String =
    clockTime?.let { "$it 开始显示预览" } ?: "刚刚开始显示预览"

/** How far the preview has gone towards its earliest move, from 0 to 1. */
internal fun pairedPreviewProgress(sinceMillis: Long, notBeforeMillis: Long, nowMillis: Long): Float {
    val span = notBeforeMillis - sinceMillis
    if (span <= 0L) return 1f
    return ((nowMillis - sinceMillis).toFloat() / span).coerceIn(0f, 1f)
}

/**
 * The small text at the bottom. The first sentence is the promise of the user manual, which is
 * what players of [previewMachineName] want to know about a registration shown ahead of them.
 */
internal fun pairedPreviewFootnote(previewMachineName: String): String =
    "这份登记不会排到 $previewMachineName 上比它更早开始等待的登记前面。" +
        "预览不会改变真实的等待顺序；等待顺序变化后，预览可能移至其他位置或消失。"

/** The waits written on the two cards; both null when they are left out. */
internal data class PairedPreviewWaits(val home: String?, val destination: String?)

/**
 * The preview follows the machines' forecast; the minutes follow the wait estimates and are
 * rounded. When the shown minutes do not make the other machine earlier the cards would
 * contradict the line above them, so they only name the positions then. [home] is the wait if
 * the registration stays at its machine, [destination] its own wait, which counts the move.
 */
internal fun pairedPreviewWaits(home: ShownWait?, destination: ShownWait?, pending: Boolean): PairedPreviewWaits =
    when {
        pending -> PairedPreviewWaits(WAIT_ESTIMATE_PENDING_LABEL, WAIT_ESTIMATE_PENDING_LABEL)
        home == null || destination == null || destination.minutes >= home.minutes ->
            PairedPreviewWaits(null, null)
        else -> PairedPreviewWaits(
            formatPositionWaitEstimate(home.minutes, home.uncertain),
            formatPositionWaitEstimate(destination.minutes, destination.uncertain)
        )
    }

/**
 * What the confirmation of a transfer by hand adds for registrations whose box is on. Within
 * the pair the choice stays; a transfer to any other machine ends it.
 */
internal fun pairedMachineTransferNotice(
    displayIds: List<String>,
    sourceMachineName: String,
    pairedMachineName: String,
    destinationIsPairedMachine: Boolean,
    destinationMachineName: String
): String? {
    if (displayIds.isEmpty()) return null
    val names = displayIds.take(3).joinToString("、") { "“$it”" }
    val suffix = if (displayIds.size > 3) "等 ${displayIds.size} 份登记" else ""
    val allowed = "$names${suffix}已允许系统在 $sourceMachineName 和 $pairedMachineName 之间安排登记。"
    return if (destinationIsPairedMachine) {
        allowed + "登记留在 $sourceMachineName 排队时，也可能被更早安排到 $pairedMachineName 游玩；" +
            "转至 $pairedMachineName 后，只能加入其队尾。"
    } else {
        allowed + "转至 $destinationMachineName 后，将取消系统在 $sourceMachineName 和 $pairedMachineName 之间的安排。"
    }
}

/** The no-show confirmation of registrations that the system had arranged to this machine. */
internal const val PAIRED_MACHINE_ARRIVAL_NO_SHOW_TITLE = "确认未到场？"

internal fun pairedMachineArrivalNoShowDetail(
    names: String,
    group: Boolean,
    arrangedMachineName: String,
    originMachineName: String
): String {
    val subject = if (group) "这些登记" else "这份登记"
    return "${names}已自动转至 $arrangedMachineName。确认后，${subject}将回到 $originMachineName " +
        "原来的等待顺序，未到场记录不会增加；系统在 $originMachineName 和 $arrangedMachineName " +
        "之间的安排同时取消，需要时可以在“更改游玩偏好”中重新开启。"
}

internal fun pairedMachineArrivalNoShowConfirmLabel(originMachineName: String): String =
    "确认回到 $originMachineName"

/** Added to the ordinary no-show dialog of a group in which only some were arranged here. */
internal fun pairedMachineArrivalNoShowMixedNotice(
    names: String,
    arrangedMachineName: String,
    originMachineName: String
): String = "${names}已自动转至 $arrangedMachineName，不按所选方式处理：" +
    "登记会回到 $originMachineName 原来的等待顺序，未到场记录不会增加，系统在两台机台之间的安排同时取消。"

/** The same for a screen that cannot tell which registrations the system arranged here. */
internal const val PAIRED_MACHINE_ARRIVAL_NO_SHOW_GENERAL_NOTICE =
    "自动转至当前机台的登记未到场时，不按所选方式处理：" +
        "登记会回到原机台原来的等待顺序，未到场记录不会增加，系统在两台机台之间的安排同时取消。"
