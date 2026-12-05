package com.abcccc.maimaiqueue.player

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 发现新版本 (P9, design 4.8): when it opens, when it stays quiet, and its sentences. */
class MobileUpdatePromptTest {
    private fun update(code: Long, name: String = "1.1.$code") = MobileUpdate(code, name, "https://venue.example/mobile-updates/v$name/app.apk", "a".repeat(64))

    private fun opens(
        update: MobileUpdate? = update(10),
        downloadStarted: Boolean = false,
        declined: Long = 0L,
        offered: Long? = null,
        otherWindowOpen: Boolean = false
    ) = MobileUpdatePrompt.shouldOpen(update, downloadStarted, declined, offered, otherWindowOpen)

    @Test
    fun aNewerPackageOpensTheSheet() {
        assertTrue(opens())
        assertFalse("nothing found, nothing to offer", opens(update = null))
    }

    @Test
    fun aDeclinedBuildIsNotOfferedAgainButANewerOneIs() {
        assertFalse(opens(update = update(10), declined = 10))
        assertFalse("an older build than the one declined", opens(update = update(9), declined = 10))
        assertTrue(opens(update = update(11), declined = 10))
    }

    @Test
    fun declinedKeepsTheHighestBuild() {
        assertEquals(10L, MobileUpdatePrompt.declined(0L, update(10)))
        assertEquals(12L, MobileUpdatePrompt.declined(12L, update(10)))
        assertEquals(11L, MobileUpdatePrompt.declined(10L, update(11)))
    }

    @Test
    fun afterDownloadItIsNotOfferedAgainUntilTheAppStartsAnew() {
        // 下载更新 tapped: 应用详情 has the download, the sheet does not come back meanwhile.
        assertFalse(opens(downloadStarted = true))
        assertFalse("downloaded and left without installing, same run", opens(offered = 10))
        assertTrue("a newer build than the one offered", opens(update = update(11), offered = 10))
        // Started anew: nothing offered yet, and 下载更新 does not count as declined.
        assertTrue(opens(offered = null, declined = 0))
    }

    @Test
    fun itWaitsForOtherWindowsToClose() {
        assertFalse(opens(otherWindowOpen = true))
        assertTrue(opens(otherWindowOpen = false))
    }

    @Test
    fun theSentencesAreThoseOfTheMockup() {
        assertEquals("发现新版本 1.1.6", MobileUpdatePrompt.title(update(10, "1.1.6")))
        assertEquals("安装包校验通过后才能安装。确认安装后，应用将关闭。", MobileUpdatePrompt.TEXT)
        assertEquals("下载更新", MobileUpdatePrompt.DOWNLOAD)
        assertEquals("暂不更新", MobileUpdatePrompt.LATER)
        assertNull(MobileUpdatePrompt.registrationText(hasRegistration = false, remindersRunning = true))
        assertEquals(
            "登记不受影响。安装完成后，打开移动端即可恢复提醒。",
            MobileUpdatePrompt.registrationText(hasRegistration = true, remindersRunning = true)
        )
        assertEquals("登记不受影响。", MobileUpdatePrompt.registrationText(hasRegistration = true, remindersRunning = false))
        val all = listOf(
            MobileUpdatePrompt.title(update(10)), MobileUpdatePrompt.TEXT, MobileUpdatePrompt.DOWNLOAD, MobileUpdatePrompt.LATER,
            MobileUpdatePrompt.registrationText(true, true).orEmpty()
        ).joinToString()
        for (word in listOf("你", "您", "以后再说")) assertFalse(word, word in all)
    }

    @Test
    fun theQuietCheckRunsOnOpeningThenOnceAnHour() {
        val hour = 60 * 60_000L
        assertEquals(hour, MobileUpdates.QUIET_CHECK_INTERVAL_MS)
        assertTrue("first time since the app was started", MobileUpdates.quietCheckDue(0L, 1_000L))
        assertFalse(MobileUpdates.quietCheckDue(10_000L, 10_000L + hour - 1))
        assertTrue(MobileUpdates.quietCheckDue(10_000L, 10_000L + hour))
        assertTrue("the clock was set back", MobileUpdates.quietCheckDue(10_000L, 5_000L))
    }
}
