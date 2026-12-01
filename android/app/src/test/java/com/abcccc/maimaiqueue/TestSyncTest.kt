package com.abcccc.maimaiqueue

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

class TestSyncTest {
    @Test
    fun everyTestHasPreferencesOfItsOwn() {
        assertEquals("test_sync.one.queue_state", testPreferencesName("one", "queue_state"))
        assertNotEquals(testPreferencesName("one", "queue_state"), testPreferencesName("two", "queue_state"))
    }

    /** What is deleted is told by the name alone, so it must never match the venue's own. */
    @Test
    fun onlyTheFilesOfTestsAreDeleted() {
        assertEquals(
            listOf("test_sync.one.queue_state", "test_sync.two.player_profiles"),
            testPreferenceNames(
                listOf(
                    "queue_state.xml",
                    "player_profiles.xml",
                    "synced_settings.xml",
                    "test_sync.one.queue_state.xml",
                    "test_sync.one.queue_state.xml.bak",
                    "test_sync.two.player_profiles.xml.bak",
                    "terminal_identity.xml",
                    "my_test_sync.one.xml"
                )
            )
        )
        assertEquals(emptyList<String>(), testPreferenceNames(emptyList()))
    }

    @Test
    fun aTestNeverTakesOverAndIsAlwaysConnected() {
        val official = QueueRuleSettings(
            websiteSyncEnabled = false,
            syncMode = QueueSyncMode.TAKEOVER,
            queueSyncEndpoint = "https://example.com/api/queue-status",
            queueSyncToken = "a".repeat(32),
            allowDeferOneRound = false
        )
        val settings = testSyncSettings(official)
        assertTrue(settings.websiteSyncEnabled)
        assertEquals(QueueSyncMode.UNSPECIFIED, settings.syncMode)
        assertEquals(official.queueSyncEndpoint, settings.queueSyncEndpoint)
        assertEquals(official.queueSyncToken, settings.queueSyncToken)
        assertFalse(settings.allowDeferOneRound)
    }

    /** The settings a test starts with give way to the server's without a question. */
    @Test
    fun theServersSettingsAreTakenOverWhenATestStarts() {
        val settings = testSyncSettings(QueueRuleSettings())
        val local = settings.toSyncedSettings(DEFAULT_TERMINAL_SIZE_LEVEL)
        val kept = KeptSettings(
            settings = local.copy(allowTemporaryLeave = !local.allowTemporaryLeave),
            revision = 1L,
            updatedAtMillis = 1L,
            terminalName = null
        )
        assertTrue(
            decideSettingsSync(
                "venue",
                SyncedSettingsBase("venue", revision = 0L, settings = local),
                local,
                kept,
                changedHere = false
            ) is SettingsSyncStep.Adopt
        )
    }

    @Test
    fun theStatusSaysWhoseTestRuns() {
        val own = parseTestSyncStatus(
            JSONObject(
                """{"ok":true,"active":{"session_id":"s","this_terminal":true},
                "official":{"online":true,"this_terminal":false,"registration_count":4}}"""
            )
        )
        assertEquals("s", own.sessionId)
        assertFalse(own.otherTerminalTesting)
        assertEquals(TestSyncOfficialQueue(online = true, thisTerminal = false, registrationCount = 4), own.official)

        val other = parseTestSyncStatus(
            JSONObject("""{"ok":true,"active":{"session_id":null,"this_terminal":false},"official":null}""")
        )
        assertNull(other.sessionId)
        assertTrue(other.otherTerminalTesting)
        assertNull(other.official)

        val none = parseTestSyncStatus(JSONObject("""{"ok":true,"active":null,"official":null}"""))
        assertNull(none.sessionId)
        assertFalse(none.otherTerminalTesting)
    }

    @Test
    fun theSecondConfirmationIsAskedWhenTheVenueIsInUse() {
        fun warning(online: Boolean, own: Boolean, count: Int) =
            testSyncOfficialWarning(TestSyncOfficialQueue(online, own, count))
        assertNull(testSyncOfficialWarning(null))
        assertNull(warning(online = false, own = false, count = 5))
        assertNull(warning(online = true, own = true, count = 0))
        assertTrue(warning(online = true, own = false, count = 5).orEmpty().contains("队列中有 5 份登记"))
        assertTrue(warning(online = true, own = false, count = 0).orEmpty().contains("目前没有登记"))
        assertTrue(warning(online = true, own = true, count = 2).orEmpty().startsWith("本机正在作为正式终端同步"))
    }

    @Test
    fun theFirstConfirmationNamesTheTerminalsOwnRegistrations() {
        assertFalse(testSyncStartMessage(0).contains("本机现有的"))
        assertTrue(testSyncStartMessage(3).contains("本机现有的 3 份登记"))
    }

    /** An upload whose caller is gone is still waited for: it would end the test at once. */
    @Test
    fun uploadsUnderWayAreWaitedFor() = runBlocking {
        val caller = launch {
            withContext(Dispatchers.IO) { QueueUploads.track { Thread.sleep(400) } }
        }
        delay(100)
        assertNull(withTimeoutOrNull(100) { QueueUploads.awaitNone(); true })
        QueueUploads.awaitNone()
        assertEquals(true, withTimeoutOrNull(100) { QueueUploads.awaitNone(); true })
        caller.cancelAndJoin()
    }

    /** Terminals up to 1.1.2 kept 测试同步 as a setting; it is not one any more. */
    @Test
    fun theOldTestModeIsNotASetting() {
        assertEquals(
            listOf("UNSPECIFIED", "TAKEOVER"),
            QueueSyncMode.entries.map { it.name }
        )
    }
}
