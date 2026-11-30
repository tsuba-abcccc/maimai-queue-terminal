package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId

class RemindersTest {
    private val zone = ZoneId.of("Asia/Shanghai")
    private val now = 1_795_862_520_000L // 2026-11-28 18:42 in Asia/Shanghai
    private val all = NotificationSettings(playingPosition = true, machineStatus = true)

    private fun registration(fields: JSONObject.() -> Unit = {}) = AccountRegistration.fromJson(
        JSONObject().put("registration_id", "r1").put("display_id", "北川").put("machine_id", "A")
            .put("machine_name", "左侧·机台 A").put("position", "WAITING").put("position_index", 3)
            .put("estimated_wait_minutes", 12).put("preference", "SOLO").put("created_at", now - 18 * 60_000)
            .apply(fields)
    )

    private fun event(cursor: Long, type: String, category: String, fields: JSONObject.() -> Unit = {}) = AccountEvent.fromJson(
        JSONObject().put("cursor", cursor).put("event_id", "e$cursor").put("type", type).put("title", "队列已更新")
            .put("detail", "“北川”的登记有变化。").put("operation_source", "ON_SITE_TERMINAL")
            .put("notification_categories", JSONArray().put(category)).put("registration_id", "r1").apply(fields)
    )

    private fun decide(
        memory: ReminderMemory,
        registrations: List<AccountRegistration>,
        events: List<AccountEvent> = emptyList(),
        settings: NotificationSettings = all
    ) = Reminders.decide(memory, registrations, events, events.maxOfOrNull { it.cursor } ?: 0L, settings, "北川", now, zone)

    @Test
    fun theFirstReadingOnlyNotesTheEvents() {
        val (reminders, memory) = decide(ReminderMemory(), listOf(registration()), listOf(event(7, "NO_SHOW_DEFERRED", "ABSENCE")))
        assertTrue(reminders.isEmpty())
        assertEquals(7L, memory.lastEventCursor)
    }

    @Test
    fun theNextGroupIsRemindedOncePerRound() {
        val started = ReminderMemory(lastEventCursor = 0)
        val (first, afterFirst) = decide(started, listOf(registration { put("next_group", true).put("position_index", 1) }))
        assertEquals(listOf("北川·即将轮到这份登记"), first.map { it.title })
        assertEquals("这份登记当前在位置 A1。请回到 左侧·机台 A 附近。", first.single().text)
        assertEquals("PLAYING_POSITION", first.single().category)
        // Pushed back and next again in the same round: not again.
        val (_, pushedBack) = decide(afterFirst, listOf(registration { put("next_group", false) }))
        assertTrue(decide(pushedBack, listOf(registration { put("next_group", true) })).first.isEmpty())
        // After a round it counts again.
        val (playing, afterPlaying) = decide(pushedBack, listOf(registration { put("position", "PLAYING").put("position_index", JSONObject.NULL) }))
        assertEquals("现在轮到本人游玩", playing.single().title)
        assertEquals("这份登记已进入游玩位置 A。请前往 左侧·机台 A。", playing.single().text)
        assertTrue("once per round", decide(afterPlaying, listOf(registration { put("position", "PLAYING") })).first.isEmpty())
        val (_, waitingAgain) = decide(afterPlaying, listOf(registration()))
        assertEquals(1, decide(waitingAgain, listOf(registration { put("next_group", true) })).first.size)
    }

    @Test
    fun theProfilesSettingsDecide() {
        val started = ReminderMemory(lastEventCursor = 0)
        val next = listOf(registration { put("next_group", true) })
        assertTrue(decide(started, next, settings = all.copy(playingPosition = false)).first.isEmpty())
        assertTrue(decide(started, next, settings = all.copy(enabled = false)).first.isEmpty())
        val events = listOf(event(1, "MACHINE_STOPPED", "MACHINE_STATUS"), event(2, "NO_SHOW_DEFERRED", "ABSENCE"))
        assertEquals(
            listOf("已被标记为未到场，并已暂缓一次"),
            decide(started, listOf(registration()), events, all.copy(machineStatus = false)).first.map { it.title }
        )
    }

    @Test
    fun eachEventIsRemindedOnceAndOwnOperationsNotAtAll() {
        val started = ReminderMemory(lastEventCursor = 3)
        val events = listOf(
            event(3, "QUEUE_RESET", "MACHINE_STATUS"),
            event(4, "REGISTRATION_REMOVED", "QUEUE_CHANGES"),
            event(5, "ABSENCE_CHANGED", "ABSENCE") { put("operation_source", Reminders.OWN_OPERATION_SOURCE) },
            event(6, "UNHEARD_OF", "QUEUE_CHANGES") { put("title", "新种类").put("detail", "") .put("machine_name", "机台 A") }
        )
        val (reminders, memory) = decide(started, listOf(registration()), events)
        assertEquals(listOf("这份登记已不在队列中", "新种类"), reminders.map { it.title })
        assertEquals("机台 A", reminders[1].text)
        assertEquals(6L, memory.lastEventCursor)
        assertTrue(decide(memory, listOf(registration()), events).first.isEmpty())
        assertEquals(memory, ReminderMemory.fromJson(JSONObject(memory.toJson().toString())))
    }

    @Test
    fun theCheckInReminderComesOnceBeforeTheLimit() {
        val started = ReminderMemory(lastEventCursor = 0)
        val early = registration { put("online_registration_pending_check_in", true).put("online_check_in_started_at", now - 15 * 60_000) }
        assertTrue(decide(started, listOf(early)).first.isEmpty())
        val late = registration { put("online_registration_pending_check_in", true).put("online_check_in_started_at", now - 21 * 60_000) }
        val (reminders, memory) = decide(started, listOf(late))
        assertEquals("线上登记·请在 18:51 前签到", reminders.single().title)
        // A terminal that says nothing else: 30 minutes, and gone at the first turn.
        assertEquals(
            "轮到进入游玩位置时仍未签到，这份登记将自动移除。请到现场扫描终端首页的二维码，或在现场终端点击本人的登记并选择“已到场”。",
            reminders.single().text
        )
        assertTrue(decide(memory, listOf(late)).first.isEmpty())
    }

    /** Maintainer, 2026-11-30: 45 minutes, the first turn is skipped, the second removes. */
    @Test
    fun theTerminalsOwnCheckInRuleIsFollowed() {
        val rule = JSONObject().put("minutes", 45).put("skipped_turns", 1).put("scan", true)
        fun pending(minutesAgo: Int, fields: JSONObject.() -> Unit = {}) = registration {
            put("online_registration_pending_check_in", true)
            put("online_check_in_started_at", now - minutesAgo * 60_000)
            put("online_check_in", rule)
            fields()
        }
        val started = ReminderMemory(lastEventCursor = 0)
        assertTrue(decide(started, listOf(pending(34))).first.isEmpty())
        val late = decide(started, listOf(pending(36))).first.single()
        assertEquals("线上登记·请在 18:51 前签到", late.title)
        assertEquals("轮到进入游玩位置时仍未签到，这份登记将轮空一次并移至队尾。请到现场扫描终端首页的二维码完成签到。", late.text)
        val next = decide(started, listOf(pending(5) { put("next_group", true) })).first.single()
        assertEquals("ONLINE_CHECK_IN", next.category)
        assertEquals("北川·即将轮到这份登记", next.title)
        assertEquals("这份线上登记尚未签到，请尽快到现场签到。轮到进入游玩位置时仍未签到，这份登记将轮空一次并移至队尾。", next.text)
        val again = decide(started, listOf(pending(5) { put("next_group", true).put("temporary_away_skipped_turns", 1) })).first.single()
        assertEquals("这份线上登记尚未签到，请尽快到现场签到。轮到进入游玩位置时仍未签到，这份登记将自动移除。", again.text)

        val ongoing = Reminders.ongoing(pending(9), "北川", "示例机厅", true, now, zone)
        assertEquals("线上登记·请在 19:18 前签到", ongoing.title)
        assertEquals(0.2, ongoing.progress!!, 1e-9)
        assertEquals(
            "线上登记·即将轮到，请尽快签到",
            Reminders.ongoing(pending(9) { put("next_group", true) }, "北川", "示例机厅", true, now, zone).title
        )
    }

    @Test
    fun theOngoingNotificationFollowsTheRegistration() {
        fun ongoing(online: Boolean = true, fields: JSONObject.() -> Unit = {}) =
            Reminders.ongoing(registration(fields), "北川", "示例机厅", online, now, zone)
        val waiting = ongoing()
        assertEquals("位置 A3·约 12 分钟后游玩", waiting.title)
        assertEquals("北川·示例机厅 左侧·机台 A", waiting.text)
        assertEquals(0.6, waiting.progress!!, 1e-9)
        assertEquals("18:24 创建", waiting.progressStart)
        assertEquals("约 18:54 游玩", waiting.progressEnd)
        assertEquals("位置 A1·即将轮到这份登记", ongoing { put("position_index", 1).put("next_group", true) }.title)
        assertEquals("位置 A3·最快约 12 分钟后游玩", ongoing { put("estimated_wait_uncertain", true) }.title)
        assertEquals(
            OngoingNotification("位置 A3·将暂缓一次", Reminders.DEFERRED_TEXT, action = QueueActionMode.CANCEL_DEFER, actionLabel = "取消暂缓一次"),
            ongoing { put("deferred_once", true) }
        )
        assertEquals(
            OngoingNotification(
                "暂时离开·已轮空 2 次",
                "取消暂时离开后，才能再次进入游玩位置。",
                action = QueueActionMode.CANCEL_TEMPORARY_LEAVE,
                actionLabel = "取消暂时离开"
            ),
            ongoing { put("temporarily_away", true).put("temporary_away_skipped_turns", 2) }
        )
        val checkIn = ongoing { put("online_registration_pending_check_in", true).put("online_check_in_started_at", now - 6 * 60_000) }
        assertEquals("线上登记·请在 19:06 前签到", checkIn.title)
        assertEquals("19:06 签到截止", checkIn.progressEnd)
        assertEquals(0.2, checkIn.progress!!, 1e-9)
        val playing = ongoing {
            put("position", "PLAYING").put("playing_started_at", now - 7 * 60_000).put("partner_display_ids", JSONArray().put("小雨"))
        }
        assertEquals(OngoingNotification("游玩位置 A·已游玩 7 分钟", "与“小雨”共同游玩"), playing)
        assertEquals(OngoingNotification("现场终端暂时离线", "暂时无法确认这份登记的当前状态。"), ongoing(online = false))
        assertNull(ongoing { put("estimated_wait_minutes", JSONObject.NULL) }.progress)
    }

    @Test
    fun theOngoingNotificationsSecondButtonIsTheCardsThirdOne() {
        fun ongoing(online: Boolean = true, fields: JSONObject.() -> Unit = {}) =
            Reminders.ongoing(registration(fields), "北川", "示例机厅", online, now, zone)
        assertEquals(QueueActionMode.POSTPONE to "延后这份登记", ongoing().let { it.action to it.actionLabel })
        assertEquals(QueueActionMode.CANCEL_SKIP_ONE_TURN, ongoing { put("skips_one_turn", true) }.action)
        // Only 查看排队状态 while playing and while the terminal is offline.
        assertNull(ongoing { put("position", "PLAYING") }.action)
        assertNull(ongoing(online = false).action)
        // 扫码签到 while waiting to check in, and only then.
        val pending = ongoing { put("online_registration_pending_check_in", true) }
        assertNull(pending.action)
        assertTrue(pending.scansToCheckIn)
        assertFalse(ongoing().scansToCheckIn)
        assertFalse(ongoing(online = false) { put("online_registration_pending_check_in", true) }.scansToCheckIn)
    }

    @Test
    fun aVenueWithoutANameLeavesNoGapInTheNotification() {
        val text = Reminders.ongoing(registration(), "北川", "", true, now, zone).text
        assertEquals("北川·左侧·机台 A", text)
    }
}
