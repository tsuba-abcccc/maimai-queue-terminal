package com.abcccc.maimaiqueue.player.app.reminders

/**
 * 排队期间在这台手机上提醒 and the system's permission to post notifications. The switch is on
 * until the player switches it off, but nothing shows before the system allows it, so the app asks
 * once (design 3.5): after the first join from the app (J3), or when it first sees a registration
 * made elsewhere (maintainer, 2026-12-01: “要，现在改”).
 */
object ReminderPermission {
    /** [canAsk]: the system has such a permission to ask for (Android 13 and later). */
    fun shouldAsk(hasRegistration: Boolean, enabled: Boolean, allowed: Boolean, asked: Boolean, canAsk: Boolean): Boolean =
        hasRegistration && enabled && !allowed && !asked && canAsk

    /**
     * The player wants reminders, but the system was asked and does not allow them (any more): the
     * switch is shown off, with the reason under it (design 4.6).
     */
    fun isBlocked(enabled: Boolean, allowed: Boolean, asked: Boolean): Boolean = enabled && !allowed && asked
}
