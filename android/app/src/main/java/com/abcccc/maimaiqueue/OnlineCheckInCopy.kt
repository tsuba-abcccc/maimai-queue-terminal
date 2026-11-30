package com.abcccc.maimaiqueue

/**
 * The terminal's sentences about the time limit of an online registration and about its turn
 * while it has not checked in (maintainer, 2026-11-30: 45 minutes; “第一次轮到时未签到轮空一次，第二次移除”;
 * “也要强调线上登记被轮到时仍未签到会自动移除”). The website (queueActionAvailability.js) and the player app
 * (OnlineCheckIn.kt) say the same.
 */
object OnlineCheckInCopy {
    private const val MINUTES = ONLINE_REGISTRATION_CHECK_IN_MINUTES

    const val LIMIT = "请在创建线上登记后的 $MINUTES 分钟内完成现场签到，超过时限仍未签到的登记会自动移除。"
    const val LIMIT_RESTARTED =
        "这份登记的 $MINUTES 分钟签到时限已重新开始计时。请在本次时限内完成现场签到，超过时限仍未签到的登记会自动移除。"

    /** What happens at its turn; shown in bold after the time limit. */
    const val TURN = "即使未满 $MINUTES 分钟，轮到进入游玩位置时仍未签到，这份登记第一次将轮空一次并移至队尾，第二次将自动移除。"
    const val TURN_AFTER_SKIP = "这份登记已轮空一次。即使未满 $MINUTES 分钟，再次轮到进入游玩位置时仍未签到，登记将自动移除。"

    /** After a registration has been created online, in one line. */
    const val CREATED = "请在创建登记后的 $MINUTES 分钟内到现场终端完成签到，超过时限仍未签到的登记会自动移除。$TURN"

    fun limit(registration: Registration): String =
        if (registration.hasRestartedOnSiteCheckInWindow) LIMIT_RESTARTED else LIMIT

    fun turn(registration: Registration): String =
        if (registration.skipsNextTurnWhenUnsigned) TURN else TURN_AFTER_SKIP

    /** The status of the registration: 线上登记·待签到, with the turn it has skipped. */
    fun status(registration: Registration): String =
        if (registration.temporaryAwaySkippedTurns > 0) {
            "线上登记·待签到·已轮空 ${registration.temporaryAwaySkippedTurns} 次"
        } else {
            "线上登记·待签到"
        }

    /** In 结束本轮, while the next group would go past a registration that has not checked in. */
    const val AT_ROUND_END = "立即为线上登记签到"

    const val SCAN = "扫码签到"
    const val ON_TERMINAL = "已到场"

    /** Under the time limit while the phone cannot check in. */
    const val ON_TERMINAL_NOTE = "当前不能扫码签到。本人到场后，请点击“已到场”。"

    internal fun actionLabel(way: OnlineCheckInWay): String = if (way == OnlineCheckInWay.ON_TERMINAL) ON_TERMINAL else SCAN

    /** The outcome of a turn that was skipped because the registration had not checked in. */
    fun skippedOutcome(names: String): String =
        "${names}尚未完成现场签到，本次已轮空并移至队尾；再次轮到时仍未签到，登记将自动移除。"
}
