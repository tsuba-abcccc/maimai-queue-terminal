package com.abcccc.maimaiqueue.player

/**
 * 发现新版本 (P9, design 4.8): the sheet that offers a newer app when the app is opened or comes
 * back to the front (maintainer, 2026-12-05: “以后移动端有新版本时弹窗提示更新。”, mockup
 * docs/mockups/mobile-update-prompt-2026-12.html approved the same day). Its sentences are those
 * of 应用详情 and the terminal's online update; “暂不更新” follows “暂不设置” (N3).
 */
object MobileUpdatePrompt {
    const val DOWNLOAD = "下载更新"
    const val LATER = "暂不更新"

    /** The note of 应用详情, word for word. */
    const val TEXT = "安装包校验通过后才能安装。确认安装后，应用将关闭。"

    fun title(update: MobileUpdate): String = "发现新版本 ${update.versionName}"

    /**
     * The second line while the player has a registration, or null without one: installing closes
     * the app, and reminders (when they run) start again only once it is opened.
     */
    fun registrationText(hasRegistration: Boolean, remindersRunning: Boolean): String? = when {
        !hasRegistration -> null
        remindersRunning -> "登记不受影响。安装完成后，打开移动端即可恢复提醒。"
        else -> "登记不受影响。"
    }

    /**
     * Whether the sheet opens now over the main tabs.
     *
     * - [update]: the newer package the venue offers, as last found; null when there is none.
     * - [downloadStarted]: a download runs or its package is ready (应用详情 has taken over).
     * - [declinedVersionCode]: the highest build closed with 暂不更新 (or by closing the sheet),
     *   kept on the phone; that build and older ones are not offered again, a newer one is.
     * - [offeredVersionCode]: the build whose 下载更新 was tapped since the app was started.
     * - [otherWindowOpen]: another sheet or the system's question is on screen; the sheet waits
     *   for it to close rather than covering it.
     */
    fun shouldOpen(
        update: MobileUpdate?,
        downloadStarted: Boolean,
        declinedVersionCode: Long,
        offeredVersionCode: Long?,
        otherWindowOpen: Boolean
    ): Boolean = update != null &&
        !downloadStarted &&
        update.versionCode > declinedVersionCode &&
        update.versionCode != offeredVersionCode &&
        !otherWindowOpen

    /** What is kept after 暂不更新 for [update]: never lower than a build declined before. */
    fun declined(previousVersionCode: Long, update: MobileUpdate): Long = maxOf(previousVersionCode, update.versionCode)
}
