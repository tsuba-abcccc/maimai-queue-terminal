package com.abcccc.maimaiqueue.player

import java.time.Instant
import java.time.ZoneId

/** One of the two parts of a detail block: a paragraph, or a sentence followed by a list. */
data class DetailBlock(val text: String, val items: List<String> = emptyList())

/** A sentence in three parts, the middle one set in colour. */
data class StatusParts(val before: String, val highlighted: String, val after: String) {
    val line: String get() = before + highlighted + after
}

/** A wait as shown on the cards of a preview: minutes and whether it may be wrong. */
data class ShownWait(val minutes: Int?, val uncertain: Boolean = false)

/**
 * Wording for letting the system arrange a registration between the two machines of a pair,
 * word for word as the website's (public-site/src/queue/pairedQueueCopy.js). The pages never
 * describe this as queueing at two machines. WebParityTest holds the two together.
 */
object PairedQueueCopy {
    const val TICK_BOX_NOTE = "开启后，这份登记将在符合条件时自动转至能够更早安排游玩的机台。"
    private const val NOT_THIS_ROUND = "这份登记游玩一轮之前，不会被安排到另一机台。"
    const val LATER_NOTE = TICK_BOX_NOTE + NOT_THIS_ROUND
    const val FIXED_PAIR_REASON = "固定组合只能在当前机台游玩。"
    const val DETAILS_BUTTON_LABEL = "查看说明"
    const val DETAILS_TITLE = "自动在两台机台之间安排登记"
    const val DETAILS_CLOSE = "我知道了"
    const val CANCEL_SENTENCE = "可以在“更改游玩偏好”中取消。"

    /** Minutes a preview is shown at least before a move; equals the terminal's lead time. */
    const val LEAD_MINUTES = 12
    const val PAUSED_REASON = "其中一台机台本轮游玩时间较长，系统暂停在两台机台之间安排登记"
    const val PREVIEW_PAUSED_TILE_STATE = "暂停安排"
    const val PREVIEW_HOME_LABEL = "目前排队"
    const val PREVIEW_DESTINATION_LABEL = "可能转至"
    const val PREVIEW_MOVE_SECTION = "自动转至"
    const val PREVIEW_OPEN_REGISTRATION = "查看这份登记"
    const val PILL = "已允许系统在两台机台之间安排"
    const val UNCERTAIN_ESTIMATE_NOTE = "受系统在两台机台之间安排登记的影响，等待时间可能不准确，请以现场实际情况为准。"

    fun tickBoxLabel(pairedMachineName: String): String =
        "允许系统在当前机台和 $pairedMachineName 之间安排登记"

    fun detailsCountdown(seconds: Int): String = "$seconds 秒后可以关闭"

    private fun previewSentence(pairedMachineName: String): String =
        "$pairedMachineName 能够更早安排这份登记游玩时，其等待顺序中会显示预览。"

    /** The explanation: seven blocks, the sixth a sentence followed by a list. */
    fun detailsBlocks(pairedMachineName: String): List<DetailBlock> = listOf(
        DetailBlock("开启后，这份登记仍在当前机台排队。"),
        DetailBlock(
            "${previewSentence(pairedMachineName)}预览持续显示至少 $LEAD_MINUTES 分钟后，登记才会自动转至 $pairedMachineName 并进入游玩位置。"
        ),
        DetailBlock("这份登记可能比当前机台的预计时间更早被安排游玩。预览显示一段时间后，系统会发送排队通知。请留意现场提示和通知，合理安排时间。"),
        DetailBlock("自动转至 $pairedMachineName 后未到场时，登记会回到当前机台原来的等待顺序，未到场记录不会增加，这项选择同时取消。"),
        DetailBlock("游玩一轮之后，登记会保留在上次游玩的机台，这项选择保持开启。"),
        DetailBlock(
            "以下情况，登记不会被安排到另一机台：",
            listOf(
                "暂缓一次、轮空一次、暂时离开和待签到期间。",
                "等待顺序被调整、登记从游玩位置撤回，或在排队期间开启这项选择之后，直到这份登记游玩一轮。",
                "固定组合。"
            )
        ),
        DetailBlock(CANCEL_SENTENCE)
    )

    /** A moment as the wall-clock time of this device, written HH:mm. */
    fun clockTime(millis: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        val time = Instant.ofEpochMilli(millis).atZone(zone)
        return "%02d:%02d".format(time.hour, time.minute)
    }

    /** The sentence that tells of a preview announcing a move; the part set in colour. */
    fun announcementSentence(
        pairedMachineName: String,
        notBeforeMillis: Long?,
        nowMillis: Long,
        previewPosition: String? = null,
        zone: ZoneId = ZoneId.systemDefault()
    ): String {
        val previewShown = if (!previewPosition.isNullOrEmpty()) {
            "$pairedMachineName 的位置 $previewPosition 已显示这份登记的预览"
        } else {
            "$pairedMachineName 的等待顺序中已显示这份登记的预览"
        }
        // A machine name is set off by a space (copy guide); 该位置 is not.
        val destination = if (!previewPosition.isNullOrEmpty()) "该位置" else " $pairedMachineName"
        if (notBeforeMillis != null && notBeforeMillis > nowMillis) {
            return "$previewShown，最早 ${clockTime(notBeforeMillis, zone)} 之后，这份登记可能自动转至$destination，请合理安排时间。"
        }
        if (notBeforeMillis != null) {
            return "$previewShown，这份登记随时可能自动转至$destination，请合理安排时间。"
        }
        // Held: the preview stays shown and says why nothing is arranged for now.
        return "$previewShown。$PAUSED_REASON，恢复后继续计时。"
    }

    /** One small line on a registration whose box is on, in three parts. */
    fun statusParts(
        pairedMachineName: String,
        skipsThisRound: Boolean,
        announced: Boolean = false,
        notBeforeMillis: Long? = null,
        nowMillis: Long,
        previewPosition: String? = null,
        zone: ZoneId = ZoneId.systemDefault()
    ): StatusParts {
        val allowed = "已允许系统在当前机台和 $pairedMachineName 之间安排登记。"
        if (skipsThisRound) return StatusParts(allowed + NOT_THIS_ROUND, "", CANCEL_SENTENCE)
        if (announced) {
            return StatusParts(
                allowed,
                announcementSentence(pairedMachineName, notBeforeMillis, nowMillis, previewPosition, zone),
                CANCEL_SENTENCE
            )
        }
        return StatusParts(allowed + previewSentence(pairedMachineName), "", CANCEL_SENTENCE)
    }

    /** The small line under a registration while a preview announces a move. */
    fun entryNotice(target: String): String = "可能转至 $target"

    /** What the confirmation of a transfer by hand adds for a registration whose box is on. */
    fun transferNotice(
        displayId: String,
        sourceMachineName: String,
        pairedMachineName: String,
        destinationIsPairedMachine: Boolean,
        destinationMachineName: String
    ): String {
        val allowed = "“$displayId”已允许系统在 $sourceMachineName 和 $pairedMachineName 之间安排登记。"
        return if (destinationIsPairedMachine) {
            "${allowed}登记留在 $sourceMachineName 排队时，也可能被更早安排到 $pairedMachineName 游玩；转至 $pairedMachineName 后，只能加入其队尾。"
        } else {
            "${allowed}转至 $destinationMachineName 后，将取消系统在 $sourceMachineName 和 $pairedMachineName 之间的安排。"
        }
    }

    fun previewIntro(homeMachineName: String, previewMachineName: String): String =
        "这份登记在 $homeMachineName 排队。$previewMachineName 能够更早安排这份登记游玩，因此在此显示预览。"

    fun previewPartnerLine(displayId: String): String = "预计与“$displayId”共同游玩"

    /** The sentence in blue of a preview's details. */
    fun previewMoveSentence(
        previewPosition: String,
        notBeforeMillis: Long?,
        nowMillis: Long,
        paused: Boolean = false,
        zone: ZoneId = ZoneId.systemDefault()
    ): String {
        if (paused) {
            return "$PAUSED_REASON；恢复后继续计时，满 $LEAD_MINUTES 分钟后这份登记才可能自动转至位置 $previewPosition。"
        }
        if (notBeforeMillis != null && notBeforeMillis > nowMillis) {
            return "最早 ${clockTime(notBeforeMillis, zone)} 之后，这份登记可能自动转至位置 $previewPosition。"
        }
        if (notBeforeMillis != null) return "这份登记随时可能自动转至位置 $previewPosition。"
        return "预览持续显示至少 $LEAD_MINUTES 分钟后，这份登记才会自动转至位置 $previewPosition。"
    }

    /** The left end of the bar; [startMillis] is null before the preview is timed. */
    fun previewStartLabel(startMillis: Long?, zone: ZoneId = ZoneId.systemDefault()): String =
        if (startMillis != null) "${clockTime(startMillis, zone)} 开始显示预览" else "刚刚开始显示预览"

    /** How far the preview has gone towards its earliest move, from 0 to 1. */
    fun previewProgress(startMillis: Long, notBeforeMillis: Long, nowMillis: Long): Double {
        val span = notBeforeMillis - startMillis
        if (span <= 0) return 1.0
        return ((nowMillis - startMillis).toDouble() / span).coerceIn(0.0, 1.0)
    }

    fun previewFootnote(previewMachineName: String): String =
        "这份登记不会排到 $previewMachineName 上比它更早开始等待的登记前面。" +
            "预览不会改变真实的等待顺序；等待顺序变化后，预览可能移至其他位置或消失。"

    /**
     * The waits on the two cards of a preview. When the shown minutes do not make the other
     * machine earlier, both are left out so as not to contradict the line above them.
     */
    fun previewWaits(home: ShownWait?, destination: ShownWait?): Pair<String?, String?> {
        val homeMinutes = home?.minutes
        val destinationMinutes = destination?.minutes
        if (homeMinutes == null || destinationMinutes == null || destinationMinutes >= homeMinutes) {
            return null to null
        }
        fun text(minutes: Int, uncertain: Boolean): String {
            if (minutes <= 0) return if (uncertain) "可能很快可以游玩" else "预计很快可以游玩"
            return "${WaitEstimateCopy.formatWaitAmount(minutes, uncertain)}后可以游玩"
        }
        return text(homeMinutes, home.uncertain) to text(destinationMinutes, destination.uncertain)
    }

    /** A wait the terminal marked as possibly inaccurate: the minutes are the earliest time. */
    fun uncertainEstimateText(minutes: Int): String =
        if (minutes <= 0) "可能很快可以游玩" else "${WaitEstimateCopy.formatWaitAmount(minutes, true)}后可以游玩"
}
