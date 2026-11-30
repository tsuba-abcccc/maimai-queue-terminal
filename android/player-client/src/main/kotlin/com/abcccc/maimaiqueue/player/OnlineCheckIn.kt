package com.abcccc.maimaiqueue.player

import org.json.JSONObject

/**
 * How long an online registration may wait for its check-in, and how many turns it may miss before
 * it is removed, as the terminal carries it out (online_check_in of the snapshot and of the
 * account's registrations). Terminals before 1.1.0 do not say so: 30 minutes, and none.
 */
data class OnlineCheckInRule(val minutes: Int, val skippedTurns: Int) {
    val millis: Long get() = minutes * 60_000L

    companion object {
        val BEFORE_1_1_0 = OnlineCheckInRule(30, 0)

        fun fromJson(source: JSONObject?): OnlineCheckInRule {
            val minutes = source?.int("minutes")?.takeIf { it > 0 }
            val skippedTurns = (source?.int("skipped_turns") ?: source?.int("skippedTurns"))?.takeIf { it >= 0 }
            return if (minutes != null && skippedTurns != null) OnlineCheckInRule(minutes, skippedTurns) else BEFORE_1_1_0
        }
    }
}

/** The website's sentences about the check-in (queueActionAvailability.js), word for word. */
object OnlineCheckInCopy {
    /**
     * What happens when the turn of an online registration comes before its check-in, set apart in
     * bold wherever it is said (maintainer, 2026-11-30: “也要强调线上登记被轮到时仍未签到会自动移除”).
     * [skippedTurns]: the turns the registration has missed already.
     */
    fun turnNotice(rule: OnlineCheckInRule, skippedTurns: Int = 0): String = when {
        skippedTurns > 0 -> "这份登记已轮空一次。即使未满 ${rule.minutes} 分钟，再次轮到进入游玩位置时仍未签到，登记将自动移除。"
        rule.skippedTurns > 0 ->
            "即使未满 ${rule.minutes} 分钟，轮到进入游玩位置时仍未签到，这份登记第一次将轮空一次并移至队尾，第二次将自动移除。"
        else -> "即使未满 ${rule.minutes} 分钟，轮到进入游玩位置时仍未签到，这份登记也会自动移除。"
    }

    /** Where and how to check in, for a player who is not at the venue. */
    const val HOW = "请到现场扫描终端首页的二维码，或在现场终端点击本人的登记并选择“已到场”。"

    /** The title of the notice in the online join. */
    fun noticeTitle(rule: OnlineCheckInRule): String = "须在 ${rule.minutes} 分钟内、轮到游玩之前完成签到"

    /** The time limit on its own, before [turnNotice] in the online join. */
    fun expiryText(rule: OnlineCheckInRule): String = "超过 ${rule.minutes} 分钟仍未签到，登记会自动移除。"

    /** An online registration that already exists and still has to check in (online join, 已在排队). */
    fun existingText(rule: OnlineCheckInRule): String =
        "这份线上登记仍需在创建后的 ${rule.minutes} 分钟内到现场完成签到，超过时限仍未签到的登记会自动移除。"

    /** The time limit of an online registration that still has to check in, then [turnNotice]. */
    fun limitText(
        restarted: Boolean,
        tellsHowToCheckIn: Boolean,
        rule: OnlineCheckInRule,
        skippedTurns: Int = 0
    ): String {
        val limit = if (restarted) {
            "这份登记的 ${rule.minutes} 分钟签到时限已重新开始计时。请在本次时限内完成现场签到，超过时限仍未签到的登记会自动移除。"
        } else {
            "请在创建线上登记后的 ${rule.minutes} 分钟内完成现场签到，超过时限仍未签到的登记会自动移除。"
        }
        return limit + turnNotice(rule, skippedTurns) + if (tellsHowToCheckIn) HOW else ""
    }

    /** 线上登记·待签到, with the turn it has missed. */
    fun stateText(skippedTurns: Int = 0): String =
        if (skippedTurns > 0) "线上登记·待签到·已轮空 $skippedTurns 次" else "线上登记·待签到"

    /** The reminders' short sentence; the page says it in full. */
    fun turnReminder(rule: OnlineCheckInRule, skippedTurns: Int): String =
        if (skippedTurns < rule.skippedTurns) {
            "轮到进入游玩位置时仍未签到，这份登记将轮空一次并移至队尾。"
        } else {
            "轮到进入游玩位置时仍未签到，这份登记将自动移除。"
        }
}
