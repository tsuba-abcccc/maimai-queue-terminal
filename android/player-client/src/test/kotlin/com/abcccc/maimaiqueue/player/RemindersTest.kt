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
    private val all = NotificationSettings()

    private fun registration(fields: JSONObject.() -> Unit = {}) = AccountRegistration.fromJson(
        JSONObject().put("registration_id", "r1").put("display_id", "北川").put("machine_id", "A")
            .put("machine_name", "左侧·机台 A").put("position", "WAITING").put("position_index", 3)
            .put("estimated_wait_minutes", 12).put("preference", "SOLO").put("created_at", now - 18 * 60_000)
            .put("machine_operational", true).apply(fields)
    )

    private fun event(cursor: Long, type: String, category: String, fields: JSONObject.() -> Unit = {}) = AccountEvent.fromJson(
        JSONObject().put("cursor", cursor).put("event_id", "e$cursor").put("type", type).put("title", "队列已更新")
            .put("detail", "“北川”的登记有变化。").put("operation_source", "ON_SITE_TERMINAL")
            .put("notification_categories", JSONArray().put(category)).put("registration_id", "r1").apply(fields)
    )

    private fun notice(cursor: Long, kind: String, category: String, topic: String, fields: JSONObject.() -> Unit = {}) = AccountNotice.fromJson(
        JSONObject().put("cursor", cursor).put("notice_id", "n$cursor:0").put("registration_id", "r1").put("kind", kind)
            .put("category", category).put("topic", topic).put("title", "标题 $kind").put("text", "正文 $kind").put("quiet", false).apply(fields)
    )

    private val started = ReminderMemory(lastEventCursor = 0)

    private fun decide(
        memory: ReminderMemory,
        registrations: List<AccountRegistration>,
        events: List<AccountEvent> = emptyList(),
        notices: List<AccountNotice> = emptyList(),
        supported: Boolean? = notices.isNotEmpty(),
        settings: NotificationSettings = all
    ) = Reminders.decide(
        memory, registrations, events, events.maxOfOrNull { it.cursor } ?: 0L, settings, now,
        notices = notices, noticesSupported = supported, zone = zone
    )

    @Test
    fun aTurnThatPassedWithoutPlayingDoesNotCountForTheNextOne() {
        val next = registration { put("next_group", true).put("position_index", 1) }
        val reminded = decide(started, listOf(next)).memory
        fun remindedAgain(memory: ReminderMemory) =
            decide(memory, listOf(next)).reminders.map { it.title } == listOf("即将轮到这份登记")
        assertEquals(false, remindedAgain(reminded))
        for (field in listOf("deferred_once", "skips_one_turn", "temporarily_away")) {
            assertTrue(field, remindedAgain(decide(reminded, listOf(registration { put(field, true) })).memory))
        }
        // Postponed and still next: nothing is reminded over and over.
        val postponedAndNext = registration { put("next_group", true).put("deferred_once", true) }
        assertTrue(decide(reminded, listOf(postponedAndNext)).reminders.isEmpty())
        // Marked as absent.
        for (kind in listOf("NO_SHOW_DEFERRED", "NO_SHOW_PASSED", "NO_SHOW_MOVED")) {
            val absent = decide(reminded, listOf(registration()), notices = listOf(notice(9, kind, "REGISTRATION", "absence")))
            assertTrue(kind, remindedAgain(absent.memory))
        }
        // At another machine.
        val moved = registration { put("next_group", true).put("machine_id", "B").put("machine_name", "右侧·机台 B") }
        assertEquals("即将轮到这份登记", decide(reminded, listOf(moved)).reminders.single().title)
        // Missed while not checked in, or while away: one more turn missed.
        val missed = registration { put("next_group", true).put("temporary_away_skipped_turns", 1) }
        val again = decide(reminded, listOf(missed))
        assertEquals("即将轮到这份登记", again.reminders.single().title)
        assertTrue(decide(ReminderMemory.fromJson(again.memory.toJson()), listOf(missed)).reminders.isEmpty())
    }

    @Test
    fun theNoticeOfBeingAwayGoesWhenThePlayerIsBack() {
        val away = registration { put("temporarily_away", true).put("temporary_away_skipped_turns", 1) }
        val skipped = decide(started, listOf(away), notices = listOf(notice(9, "AWAY_SKIPPED", "REGISTRATION", "absence")))
        assertEquals(ReminderButton.CANCEL_TEMPORARY_LEAVE, skipped.reminders.single().button)
        val kept = ReminderMemory.fromJson(skipped.memory.toJson())
        assertEquals(setOf("r1"), kept.awayShown)
        assertTrue(decide(kept, listOf(away)).cancelled.isEmpty())
        val back = decide(kept, listOf(registration { put("temporary_away_skipped_turns", 1) }))
        assertEquals(setOf("r1:absence"), back.cancelled)
        assertTrue(decide(back.memory, listOf(registration())).cancelled.isEmpty())
        // Another notice has taken its place, which stays.
        val replaced = decide(kept, listOf(away), notices = listOf(notice(10, "NO_SHOW_MOVED", "REGISTRATION", "absence")))
        assertTrue(replaced.memory.awayShown.isEmpty())
        assertTrue(decide(replaced.memory, listOf(registration())).cancelled.isEmpty())
        // Gone from the queue.
        assertEquals(setOf("r1:absence"), decide(kept, emptyList()).cancelled)
    }

    @Test
    fun theFirstReadingOnlyNotesWhatCameBefore() {
        val first = decide(
            ReminderMemory(), listOf(registration()),
            listOf(event(7, "NO_SHOW_DEFERRED", "ABSENCE")), listOf(notice(8, "REMOVED", "REGISTRATION", "end"))
        )
        assertTrue(first.reminders.isEmpty())
        assertEquals(8L, first.memory.lastEventCursor)
        assertTrue(first.memory.noticesSupported)
    }

    @Test
    fun theNextGroupIsRemindedOncePerRoundAndTakenAwayWhenItsTurnIsOver() {
        val next = registration { put("next_group", true).put("position_index", 1) }
        val first = decide(started, listOf(next))
        assertEquals("即将轮到这份登记", first.reminders.single().title)
        assertEquals("这份登记当前在位置 A1，约 12 分钟后游玩。请回到 左侧·机台 A 附近。", first.reminders.single().text)
        assertEquals(NotificationKind.TURN, first.reminders.single().kind)
        assertEquals("r1:turn", first.reminders.single().tag)
        assertEquals(
            "without an estimate",
            "这份登记当前在位置 A1。请回到 左侧·机台 A 附近。",
            decide(started, listOf(registration { put("next_group", true).put("position_index", 1).put("estimated_wait_minutes", JSONObject.NULL) })).reminders.single().text
        )
        // Pushed back: what the shade says no longer holds, and it is not said again this round.
        val pushedBack = decide(first.memory, listOf(registration()))
        assertEquals(setOf("r1:turn"), pushedBack.cancelled)
        assertTrue(decide(pushedBack.memory, listOf(next)).reminders.isEmpty())
        // Its turn takes the place of 即将轮到 and goes when the round is over.
        val playing = decide(first.memory, listOf(registration {
            put("position", "PLAYING").put("position_index", JSONObject.NULL).put("partner_display_ids", JSONArray().put("小雨"))
        }))
        assertEquals("现在轮到本人游玩", playing.reminders.single().title)
        assertEquals("这份登记已进入游玩位置 A，与“小雨”共同游玩。请前往 左侧·机台 A。", playing.reminders.single().text)
        assertEquals("r1:turn", playing.reminders.single().tag)
        assertTrue(playing.cancelled.isEmpty())
        val after = decide(playing.memory, listOf(registration()))
        assertEquals(setOf("r1:turn"), after.cancelled)
        assertEquals("counts again", 1, decide(after.memory, listOf(next)).reminders.size)
        assertEquals("gone from the queue", setOf("r1:turn"), decide(playing.memory, emptyList()).cancelled)
    }

    @Test
    fun aPlayingPositionAloneSaysSo() {
        val playing = decide(started, listOf(registration { put("position", "PLAYING") }))
        assertEquals("这份登记已进入游玩位置 A。请前往 左侧·机台 A。", playing.reminders.single().text)
        assertTrue("once per round", decide(playing.memory, listOf(registration { put("position", "PLAYING") })).reminders.isEmpty())
    }

    @Test
    fun aMoveToTheOtherMachineIsOneReminderInTheTerminalsWords() {
        val moved = decide(
            started, listOf(registration { put("position", "PLAYING").put("machine_id", "B") }),
            notices = listOf(notice(1, "ARRIVED", "TURN", "turn") { put("text", "这份登记已自动转至 右侧·机台 B，并进入游玩位置 B。请前往 右侧·机台 B。") })
        )
        assertEquals(
            listOf("现在轮到本人游玩／这份登记已自动转至 右侧·机台 B，并进入游玩位置 B。请前往 右侧·机台 B。"),
            moved.reminders.map { "${it.title}／${it.text}" }
        )
    }

    @Test
    fun theTerminalsNoticesAreShownOnceByTheirKind() {
        val notices = listOf(
            notice(1, "PLAYING", "TURN", "turn"),
            notice(2, "NO_SHOW_MOVED", "REGISTRATION", "absence"),
            notice(3, "DEFER_DONE", "REGISTRATION", "absence") { put("quiet", true) },
            notice(4, "MACHINE_STOPPED", "VENUE", "venue"),
            notice(5, "AWAY_SKIPPED", "REGISTRATION", "order"),
            notice(6, "SOMETHING_NEW", "NOT_KNOWN", "x")
        )
        val first = decide(started, listOf(registration()), notices = notices)
        // PLAYING the app sees by itself; of two about the same the later; an unknown kind is left.
        assertEquals(listOf("DEFER_DONE", "MACHINE_STOPPED", "AWAY_SKIPPED"), first.reminders.map { it.title.removePrefix("标题 ") })
        assertEquals(listOf(true, false, false), first.reminders.map { it.quiet })
        assertEquals(ReminderButton.CANCEL_TEMPORARY_LEAVE, first.reminders.last().button)
        assertEquals("r1:absence", first.reminders.first().tag)
        assertTrue("once", decide(first.memory, listOf(registration()), notices = notices).reminders.isEmpty())
        // The events of such a terminal are its log, not for the player.
        assertTrue(decide(started, listOf(registration()), listOf(event(9, "QUEUE_REORDERED", "QUEUE_CHANGES")), supported = true).reminders.isEmpty())
        // The short answer does not say; it is as it was.
        assertTrue(decide(first.memory, listOf(registration()), listOf(event(9, "QUEUE_REORDERED", "QUEUE_CHANGES")), supported = null).reminders.isEmpty())
    }

    @Test
    fun theProfilesSettingsDecide() {
        val next = listOf(registration { put("next_group", true) })
        assertTrue(decide(started, next, settings = all.with(NotificationKind.TURN, false)).reminders.isEmpty())
        assertTrue(decide(started, next, settings = all.copy(enabled = false)).reminders.isEmpty())
        val notices = listOf(notice(1, "MACHINE_STOPPED", "VENUE", "venue"), notice(2, "REMOVED", "REGISTRATION", "end"))
        assertEquals(
            listOf("标题 REMOVED"),
            decide(started, listOf(registration()), notices = notices, settings = all.with(NotificationKind.VENUE, false)).reminders.map { it.title }
        )
    }

    @Test
    fun anOlderTerminalsEventsAreShownAsTheyWere() {
        val events = listOf(
            event(3, "QUEUE_RESET", "MACHINE_STATUS"),
            event(4, "REGISTRATION_REMOVED", "QUEUE_CHANGES"),
            event(5, "ABSENCE_CHANGED", "ABSENCE") { put("operation_source", Reminders.OWN_OPERATION_SOURCE) },
            event(6, "UNHEARD_OF", "QUEUE_CHANGES") { put("title", "新种类").put("detail", "").put("machine_name", "机台 A") },
            event(7, "PLAYING_CHANGED", "PLAYING_POSITION")
        )
        val told = decide(ReminderMemory(lastEventCursor = 3), listOf(registration()), events)
        // The round moving on is nobody's news; the own operation was told by the app.
        assertEquals(listOf("这份登记已不在队列中", "新种类"), told.reminders.map { it.title })
        assertEquals("机台 A", told.reminders[1].text)
        assertEquals(7L, told.memory.lastEventCursor)
        assertTrue(decide(told.memory, listOf(registration()), events).reminders.isEmpty())
        assertEquals(told.memory, ReminderMemory.fromJson(JSONObject(told.memory.toJson().toString())))
    }

    @Test
    fun theCheckInReminderComesOnceBeforeTheLimit() {
        val early = registration { put("online_registration_pending_check_in", true).put("online_check_in_started_at", now - 15 * 60_000) }
        assertTrue(decide(started, listOf(early)).reminders.isEmpty())
        val late = registration { put("online_registration_pending_check_in", true).put("online_check_in_started_at", now - 21 * 60_000) }
        val told = decide(started, listOf(late))
        val reminder = told.reminders.single()
        assertEquals("请在 18:51 前签到", reminder.title)
        assertEquals(
            "这份线上登记尚未签到，超过时限将自动移除。请到现场扫描终端首页的二维码，或在现场终端点击本人的登记并选择“已到场”。",
            reminder.text
        )
        assertEquals(ReminderButton.SCAN_TO_CHECK_IN, reminder.button)
        assertEquals(NotificationKind.CHECK_IN, reminder.kind)
        assertTrue(decide(told.memory, listOf(late)).reminders.isEmpty())
        assertEquals("checked in", setOf("r1:check_in"), decide(told.memory, listOf(registration())).cancelled)
    }

    @Test
    fun theTerminalsOwnCheckInRuleIsFollowed() {
        val rule = JSONObject().put("minutes", 45).put("skipped_turns", 1).put("scan", true)
        fun pending(minutesAgo: Int, fields: JSONObject.() -> Unit = {}) = registration {
            put("online_registration_pending_check_in", true)
            put("online_check_in_started_at", now - minutesAgo * 60_000)
            put("online_check_in", rule)
            fields()
        }
        assertTrue(decide(started, listOf(pending(34))).reminders.isEmpty())
        val late = decide(started, listOf(pending(36))).reminders.single()
        assertEquals("请在 18:51 前签到", late.title)
        assertEquals("这份线上登记尚未签到，超过时限将自动移除。请到现场扫描终端首页的二维码完成签到。", late.text)
        val next = decide(started, listOf(pending(5) { put("next_group", true) })).reminders.single()
        assertEquals(NotificationKind.CHECK_IN, next.kind)
        assertEquals("r1:check_in", next.tag)
        assertEquals("即将轮到，请尽快签到", next.title)
        assertEquals("这份线上登记尚未签到。轮到进入游玩位置时仍未签到，这份登记将轮空一次并移至队尾。", next.text)
        val again = decide(started, listOf(pending(5) { put("next_group", true).put("temporary_away_skipped_turns", 1) })).reminders.single()
        assertEquals("这份线上登记尚未签到。轮到进入游玩位置时仍未签到，这份登记将自动移除。", again.text)

        val ongoing = Reminders.ongoing(pending(9), true, now, zone)
        assertEquals("请在 19:18 前签到", ongoing.title)
        assertEquals(0.2, ongoing.progress!!, 1e-9)
        assertEquals(
            "即将轮到，请尽快签到",
            Reminders.ongoing(pending(9) { put("next_group", true) }, true, now, zone).title
        )
    }

    @Test
    fun theOngoingNotificationSaysTheTimeFirst() {
        fun ongoing(online: Boolean = true, fields: JSONObject.() -> Unit = {}) =
            Reminders.ongoing(registration(fields), online, now, zone)
        val waiting = ongoing()
        assertEquals("约 12 分钟后游玩·位置 A3", waiting.title)
        assertEquals("左侧·机台 A·约 18:54 游玩", waiting.text)
        assertEquals(0.6, waiting.progress!!, 1e-9)
        val next = ongoing { put("position_index", 1).put("next_group", true) }
        assertEquals("即将轮到·位置 A1／请回到 左侧·机台 A 附近。", "${next.title}／${next.text}")
        val uncertain = ongoing { put("estimated_wait_uncertain", true) }
        assertEquals("最快约 12 分钟后游玩·位置 A3／左侧·机台 A·最快约 18:54 游玩", "${uncertain.title}／${uncertain.text}")
        val long = ongoing { put("estimated_wait_minutes", 150) }
        assertEquals("2 小时以上后游玩·位置 A3／左侧·机台 A", "${long.title}／${long.text}")
        val soon = ongoing { put("estimated_wait_minutes", 0) }
        assertEquals("预计很快可以游玩·位置 A3／左侧·机台 A", "${soon.title}／${soon.text}")
        val stopped = ongoing { put("machine_operational", false) }
        assertEquals("机台已停止使用·位置 A3／机台恢复使用后重新估算", "${stopped.title}／${stopped.text}")
        assertEquals(
            OngoingNotification("将暂缓一次·位置 A3", Reminders.DEFERRED_TEXT, action = QueueActionMode.CANCEL_DEFER, actionLabel = "取消暂缓一次"),
            ongoing { put("deferred_once", true) }
        )
        assertEquals("将轮空一次·位置 A3", ongoing { put("skips_one_turn", true) }.title)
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
        assertEquals("请在 19:06 前签到", checkIn.title)
        assertEquals(0.2, checkIn.progress!!, 1e-9)
        val playing = ongoing {
            put("position", "PLAYING").put("playing_started_at", now - 7 * 60_000).put("partner_display_ids", JSONArray().put("小雨"))
        }
        assertEquals(OngoingNotification("游玩位置 A·已游玩 7 分钟", "左侧·机台 A·与“小雨”共同游玩"), playing)
        assertEquals(OngoingNotification("现场终端暂时离线", "暂时无法确认这份登记的当前状态。"), ongoing(online = false))
        val unknown = ongoing { put("estimated_wait_minutes", JSONObject.NULL) }
        assertEquals("暂时无法估算·位置 A3／左侧·机台 A", "${unknown.title}／${unknown.text}")
        assertNull(unknown.progress)
    }

    @Test
    fun theOngoingNotificationsSecondButtonIsTheCardsThirdOne() {
        fun ongoing(online: Boolean = true, fields: JSONObject.() -> Unit = {}) =
            Reminders.ongoing(registration(fields), online, now, zone)
        assertEquals(QueueActionMode.POSTPONE to "延后游玩", ongoing().let { it.action to it.actionLabel })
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
    fun theSettingsOfAnOlderServerAreReadAndSentInItsOwnSwitches() {
        fun older(queue: Boolean, playing: Boolean, checkIn: Boolean, absence: Boolean, machine: Boolean) = NotificationSettings.fromJson(
            JSONObject().put("notification_enabled", true).put("notify_queue_changes", queue).put("notify_playing_position", playing)
                .put("notify_online_check_in", checkIn).put("notify_absence", absence).put("notify_machine_status", machine)
        )
        assertEquals("nobody ever changed them", NotificationKind.entries.toSet(), older(true, false, true, true, false).kinds)
        assertEquals(setOf(NotificationKind.CHECK_IN, NotificationKind.REGISTRATION), older(false, false, true, true, false).kinds)
        val sent = older(true, true, true, true, true).with(NotificationKind.REGISTRATION, false).putInto(JSONObject())
        assertEquals(
            setOf("notification_enabled", "notify_queue_changes", "notify_playing_position", "notify_online_check_in", "notify_absence", "notify_machine_status"),
            sent.keys().asSequence().toSet()
        )
        assertFalse(sent.getBoolean("notify_queue_changes"))
        assertFalse(sent.getBoolean("notify_absence"))
        val newer = NotificationSettings.fromJson(JSONObject().put("notification_enabled", true).put("notify_turn", false).put("notify_check_in", true).put("notify_registration", true).put("notify_venue", true))
        assertFalse(newer.wants(NotificationKind.TURN))
        assertTrue(newer.wants(NotificationKind.VENUE))
        assertEquals(
            setOf("notification_enabled", "notify_turn", "notify_check_in", "notify_registration", "notify_venue"),
            newer.putInto(JSONObject()).keys().asSequence().toSet()
        )
    }
}
