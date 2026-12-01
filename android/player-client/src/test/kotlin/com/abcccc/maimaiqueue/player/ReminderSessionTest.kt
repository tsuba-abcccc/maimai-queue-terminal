package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId

/** Reminders through a test sync of the terminal: what the venue's registrations were reminded of stays. */
class ReminderSessionTest {
    private val now = 1_795_862_520_000L
    private var kept = ReminderMemory(lastEventCursor = 50)
    private val session = ReminderSession({ kept }, { kept = it })

    private fun registration(id: String, fields: JSONObject.() -> Unit = {}) = AccountRegistration.fromJson(
        JSONObject().put("registration_id", id).put("display_id", "北川").put("machine_id", "A")
            .put("machine_name", "左侧·机台 A").put("position", "WAITING").put("position_index", 1)
            .put("preference", "SOLO").put("created_at", now - 18 * 60_000)
            .put("machine_operational", true).apply(fields)
    )

    private fun notice(cursor: Long, registrationId: String) = AccountNotice.fromJson(
        JSONObject().put("cursor", cursor).put("notice_id", "n$cursor").put("registration_id", registrationId)
            .put("kind", "REMOVED").put("category", "REGISTRATION").put("topic", "registration")
            .put("title", "登记已移除").put("text", "正文 $cursor").put("quiet", false)
    )

    private fun reading(
        testData: Boolean,
        registrations: List<AccountRegistration>,
        notices: List<AccountNotice> = emptyList(),
        latest: Long = notices.maxOfOrNull { it.cursor } ?: 0L
    ): List<String> {
        session.reading(testData)
        val decision = Reminders.decide(
            session.memory, registrations, emptyList(), latest, NotificationSettings(), now,
            notices = notices, noticesSupported = true, zone = ZoneId.of("Asia/Shanghai")
        )
        session.decided(decision.memory, registrations)
        return decision.reminders.map { it.title }
    }

    @Test
    fun theVenuesRegistrationIsNotRemindedASecondTimeAfterATest() {
        val own = listOf(registration("r1") { put("next_group", true) })
        assertEquals(listOf("即将轮到这份登记"), reading(false, own))
        assertFalse(session.over(own))
        // Hidden by the test: the reminders wait for it.
        assertEquals(emptyList<String>(), reading(true, emptyList()))
        assertFalse(session.over(emptyList()))
        // Back again.
        assertEquals(emptyList<String>(), reading(false, own))
        assertFalse(session.over(own))
        reading(false, emptyList())
        assertTrue(session.over(emptyList()))
    }

    @Test
    fun aRegistrationOfTheTestIsRemindedAndGoneWithIt() {
        reading(false, emptyList())
        val before = kept
        val ofTest = listOf(registration("t1") { put("next_group", true) })
        assertEquals(listOf("即将轮到这份登记"), reading(true, ofTest))
        assertFalse(session.over(ofTest))
        // What came before the test is only noted; what the test brings is said.
        assertEquals(listOf("登记已移除"), reading(true, ofTest, listOf(notice(80, "t1"))))
        assertEquals(before, kept)
        // Nothing of the venue's waits: without a registration of the test it is over.
        assertTrue(session.over(emptyList()))
        reading(false, emptyList())
        assertTrue(session.over(emptyList()))
    }

    @Test
    fun theVenuesNoticesOfMeanwhileFollowAfterTheTest() {
        val own = listOf(registration("r1"))
        reading(false, own, latest = 50)
        reading(true, emptyList(), listOf(notice(60, "t1")))
        reading(true, emptyList(), listOf(notice(61, "t1")))
        // The server keeps the venue's ids after those of the test.
        assertEquals(listOf("登记已移除"), reading(false, emptyList(), listOf(notice(100_051, "r1"))))
        assertEquals(100_051L, kept.lastEventCursor)
    }

    @Test
    fun theStatusSaysWhetherATestIsShown() {
        fun status(fields: JSONObject.() -> Unit) =
            AccountStatus.fromJson(JSONObject().put("changed", true).put("registrations", JSONArray()).apply(fields)).testData
        assertTrue(status { put("test_data", true) })
        assertFalse(status { put("test_data", false) })
        // Servers up to 1.1.2 do not say.
        assertFalse(status { })
    }
}
