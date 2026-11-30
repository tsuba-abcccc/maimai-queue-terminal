package com.abcccc.maimaiqueue

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The sentences are those of docs/plans/notifications-plan-2026-11.md, section 四. */
class PlayerNoticesTest {
    private fun registration(key: Int, name: String = "玩家-$key", preference: PlayPreference = PlayPreference.SOLO) =
        Registration(key = key, displayId = name, preference = preference, isTemporary = false, createdAtMillis = 100L + key)

    private fun positions(queue: MachineQueue): (Int) -> String? = { key ->
        queue.waitingProjection().positionIndexOf(key)?.let { "A${it + 1}" }
    }

    private fun notices(
        before: MachineQueue,
        after: MachineQueue,
        action: QueueAction? = null,
        source: AuditLogSource = AuditLogSource.ON_SITE_TERMINAL,
        eventType: PublicQueueEventType? = null,
        actorKey: Int? = null
    ) = queueChangeNotices(
        before,
        after,
        PlayerNoticeContext(
            machineId = "A",
            machineLabel = "左侧·机台 A",
            source = source,
            action = action,
            eventType = eventType,
            actorKey = actorKey,
            positionBefore = positions(before),
            positionAfter = positions(after),
            clockTime = { "19:45" }
        )
    )

    /** Applies [action] to machine A as the terminal does. */
    private fun change(queue: MachineQueue, action: QueueAction, atMillis: Long = 1_000L): MachineQueue {
        val execution = QueueEngine.execute(
            state = QueueEngineState.single("A", queue),
            action = action,
            context = QueueActionContext(
                atMillis = atMillis,
                policy = QueueEnginePolicy(
                    machineStatuses = mapOf("A" to MachineStatus()),
                    machineCapacities = mapOf("A" to 2),
                    maxRegistrationsPerMachine = 20
                )
            )
        )
        return (execution as QueueActionExecution.Applied).state.queue("A")!!
    }

    private fun PlayerNotice.line() = "$title／$text"

    @Test
    fun aRoundMovingOnIsToldOnlyToThoseItLetsIn() {
        val before = MachineQueue(
            playing = listOf(registration(1)),
            waiting = listOf(registration(2, "北川"), registration(3), registration(4)),
            playingStartedAtMillis = 1L
        )
        val after = change(before, QueueAction.FinishRound("A"))
        val told = notices(before, after, QueueAction.FinishRound("A"))
        assertEquals(listOf(2), told.map { it.registrationKey })
        assertEquals("现在轮到本人游玩／这份登记已进入游玩位置 A。请前往 左侧·机台 A。", told.single().line())
        assertEquals(PlayerNoticeCategory.TURN, told.single().kind.category)
    }

    @Test
    fun thePartnerOfTheRoundIsNamed() {
        val open = PlayPreference.OPEN_TO_JOIN
        val before = MachineQueue(
            playing = listOf(registration(1)),
            waiting = listOf(registration(2, "北川", open), registration(3, "小雨", open)),
            playingStartedAtMillis = 1L
        )
        val told = notices(before, change(before, QueueAction.FinishRound("A")), QueueAction.FinishRound("A"))
        assertEquals(
            "这份登记已进入游玩位置 A，与“小雨”共同游玩。请前往 左侧·机台 A。",
            told.single { it.registrationKey == 2 }.text
        )
    }

    @Test
    fun takingBackIntoTheWaitingOrderIsTold() {
        val before = MachineQueue(
            playing = listOf(registration(1)), waiting = listOf(registration(2)), playingStartedAtMillis = 1L
        )
        val action = QueueAction.ReturnPlayingToWaitingFront("A", setOf(1))
        val told = notices(before, change(before, action), action)
        val notice = told.single { it.registrationKey == 1 }
        assertEquals("登记已撤回至等待顺序／这份登记已由游玩位置 A 撤回，当前在位置 A1。", notice.line())
        assertEquals("这份登记已由游玩位置 A 撤回至等待顺序。", notice.laterText)
    }

    @Test
    fun anUnsignedTurnIsSkippedOnceAndThenRemoves() {
        val pending = registration(2).copy(requiresOnSiteCheckIn = true, createdAtMillis = 500L)
        val before = MachineQueue(
            playing = listOf(registration(1)), waiting = listOf(pending, registration(3)), playingStartedAtMillis = 1L
        )
        val skipped = change(before, QueueAction.FinishRound("A"))
        val first = notices(before, skipped, QueueAction.FinishRound("A")).single { it.registrationKey == 2 }
        assertEquals(
            "未签到，已轮空一次／轮到进入游玩位置时尚未签到，这份登记已移至 左侧·机台 A 的队尾。" +
                "请在 19:45 前签到，再次轮到时仍未签到，登记将自动移除。",
            first.line()
        )
        assertFalse(first.quiet)
        val removed = skipped.copy(waiting = skipped.waiting.filterNot { it.key == 2 })
        assertEquals(
            "登记已自动移除／再次轮到进入游玩位置时仍未签到，这份线上登记已自动移除。仍需游玩时，请重新加入排队。",
            notices(skipped, removed, QueueAction.FinishRound("A")).single { it.registrationKey == 2 }.line()
        )
        assertEquals(
            "登记已自动移除／这份线上登记未在 19:45 前签到，已自动移除。仍需游玩时，请重新加入排队。",
            notices(
                skipped, removed, QueueAction.RemoveExpiredOnlineRegistrations("A"),
                AuditLogSource.SYSTEM_AUTOMATIC, PublicQueueEventType.ONLINE_CHECK_IN_TIMED_OUT
            ).single { it.registrationKey == 2 }.line()
        )
    }

    @Test
    fun aCheckInIsToldQuietlyUnlessThePlayerDidIt() {
        val pending = registration(2).copy(requiresOnSiteCheckIn = true)
        val before = MachineQueue(playing = listOf(registration(1)), waiting = listOf(pending))
        val action = QueueAction.CheckIn("A", 2)
        val after = change(before, action)
        val notice = notices(before, after, action).single()
        assertEquals("线上登记已完成签到／已在现场终端完成签到。这份登记保持当前顺序，并开始正常轮候。", notice.line())
        assertTrue(notice.quiet)
        assertEquals(PlayerNoticeCategory.CHECK_IN, notice.kind.category)
        assertTrue(notices(before, after, action, AuditLogSource.MOBILE_APP, actorKey = 2).isEmpty())
        assertEquals(
            "已由管理端完成签到。这份登记保持当前顺序，并开始正常轮候。",
            notices(before, after, action, AuditLogSource.MANAGEMENT_APP).single().text
        )
    }

    @Test
    fun aNoShowSaysWhatBecameOfTheRegistration() {
        val before = MachineQueue(
            playing = listOf(registration(1)), waiting = listOf(registration(2), registration(3)), playingStartedAtMillis = 1L
        )
        fun noShow(resolution: NoShowResolution, type: PublicQueueEventType): PlayerNotice {
            val action = QueueAction.MarkNoShow("A", setOf(1), resolution)
            return notices(before, change(before, action), action, eventType = type).single { it.registrationKey == 1 }
        }
        assertEquals(
            "未到场，已移至队尾／轮到这份登记时，现场玩家报告未到场。这份登记已移至 左侧·机台 A 的队尾。",
            noShow(NoShowResolution.MOVE_TO_TAIL, PublicQueueEventType.NO_SHOW_MOVED_TO_TAIL).line()
        )
        assertEquals(
            "未到场，登记已移除／轮到这份登记时，现场玩家报告未到场，这份登记已移除。仍需游玩时，请重新加入排队。",
            noShow(NoShowResolution.REMOVE, PublicQueueEventType.NO_SHOW_REMOVED).line()
        )
        val deferred = noShow(NoShowResolution.DEFER_ONE_ROUND, PublicQueueEventType.NO_SHOW_DEFERRED)
        assertTrue(deferred.title, deferred.title in setOf("未到场，已暂缓一次", "未到场，本次机会已跳过"))
        assertFalse(deferred.quiet)
    }

    @Test
    fun thoseWhoTookARegistrationOutAreNamed() {
        val before = MachineQueue(playing = listOf(registration(1)), waiting = listOf(registration(2)))
        val remove = QueueAction.RemoveRegistrations("A", setOf(2))
        val removed = change(before, remove)
        assertEquals(
            "登记已被移除／这份登记已由现场终端移除。仍需游玩时，请重新加入排队。",
            notices(before, removed, remove).single().line()
        )
        assertEquals(
            "这份登记已由管理端移除。仍需游玩时，请重新加入排队。",
            notices(before, removed, remove, AuditLogSource.MANAGEMENT_APP).single().text
        )
        val leave = QueueAction.LeaveQueue("A", 2)
        assertEquals("登记已退出排队／这份登记已在现场终端退出排队。", notices(before, change(before, leave), leave).single().line())
        assertTrue(notices(before, removed, leave, AuditLogSource.WEBSITE_REMOTE, actorKey = 2).isEmpty())
    }

    @Test
    fun postponingIsToldQuietlyAndTheThirdSkippedTurnIsNot() {
        fun kept(old: Registration, new: Registration) =
            notices(MachineQueue(waiting = listOf(old, registration(9))), MachineQueue(waiting = listOf(registration(9), new))).single { it.registrationKey == old.key }
        val away = registration(2).copy(absenceStatus = QueueAbsenceStatus.TEMPORARILY_AWAY, temporaryAwaySkippedTurns = 0)
        val once = kept(away, away.copy(temporaryAwaySkippedTurns = 1))
        assertEquals("暂时离开，已轮空 1 次／轮到时这份登记仍为暂时离开，已移至 左侧·机台 A 的队尾。返回后，请取消暂时离开。", once.line())
        assertTrue(once.quiet)
        val third = kept(away.copy(temporaryAwaySkippedTurns = 2), away.copy(temporaryAwaySkippedTurns = 3))
        assertEquals(
            "已轮空 3 次／这份登记已移至 左侧·机台 A 的队尾。下一次轮到时，如果仍设置了轮空一次或暂时离开，登记会被自动移除。",
            third.line()
        )
        assertFalse(third.quiet)
        val skip = registration(2).copy(absenceStatus = QueueAbsenceStatus.SKIP_ONE_TURN)
        assertEquals(
            "已轮空一次／这份登记已移至 左侧·机台 A 的队尾，已轮空 1 次。",
            kept(skip, skip.copy(absenceStatus = QueueAbsenceStatus.NONE, temporaryAwaySkippedTurns = 1)).line()
        )
        val defer = registration(2).copy(absenceStatus = QueueAbsenceStatus.DEFER_ONE_ROUND)
        assertEquals(
            "暂缓一次已完成／这份登记已跳过一次机会，暂缓已解除，等待顺序不变。",
            kept(defer, defer.copy(absenceStatus = QueueAbsenceStatus.NONE, deferOneRoundUsed = true)).line()
        )
        assertEquals("登记已取消暂缓一次／这份登记已在现场终端更改。", kept(defer, defer.copy(absenceStatus = QueueAbsenceStatus.NONE)).line())
        assertEquals("登记将轮空一次", kept(registration(2), skip).title)
        assertEquals("登记已设为暂时离开", kept(registration(2), away).title)
    }

    @Test
    fun theLastTurnOfAnAwayRegistrationRemovesIt() {
        val away = registration(2).copy(absenceStatus = QueueAbsenceStatus.TEMPORARILY_AWAY, temporaryAwaySkippedTurns = 3)
        val before = MachineQueue(waiting = listOf(away, registration(3)))
        val told = notices(before, MachineQueue(waiting = listOf(registration(3))), QueueAction.FinishRound("A"))
        assertEquals("登记已自动移除／暂时离开期间第 4 次轮到，这份登记已自动移除。仍需游玩时，请重新加入排队。", told.single().line())
    }

    @Test
    fun onlyThoseMovedByHandOrBackAreToldOfANewOrder() {
        val queue = MachineQueue(
            playing = listOf(registration(1)),
            waiting = listOf(registration(2), registration(3), registration(4))
        )
        val reordered = listOf(registration(1), registration(4), registration(2), registration(3))
        val action = QueueAction.ReplaceOrder("A", reordered, movedRegistrationKeys = setOf(4))
        val after = queue.copy(waiting = reordered.drop(1))
        val told = notices(queue, after, action).associateBy { it.registrationKey }
        assertEquals("现场调整了等待顺序，这份登记由位置 A3 移至位置 A1。", told.getValue(4).text)
        assertTrue("moved up", told.getValue(4).quiet)
        assertEquals("现场调整了等待顺序，这份登记由位置 A1 移至位置 A2。", told.getValue(2).text)
        assertFalse("moved back", told.getValue(2).quiet)
        assertEquals("现场调整了等待顺序，这份登记已后移。", told.getValue(2).laterText)
        // 3 was passed by 4 as well; 1 plays.
        assertEquals(setOf(2, 3, 4), told.keys)
        val back = notices(after, queue, QueueAction.ReplaceOrder("A", queue.allRegistrations, setOf(4)))
        assertEquals("those who only move up with it are not told", listOf(4), back.map { it.registrationKey })
    }

    @Test
    fun aPairIsToldToBothButNotToTheOneWhoAsked() {
        val open = PlayPreference.OPEN_TO_JOIN
        val before = MachineQueue(playing = listOf(registration(1)), waiting = listOf(registration(2, "北川", open), registration(3, "小雨", open)))
        val action = QueueAction.CreateFixedPair("A", 2, 3)
        val after = change(before, action)
        assertEquals(
            listOf("已与“小雨”组成固定组合／这份登记将与“小雨”共同游玩。", "已与“北川”组成固定组合／这份登记将与“北川”共同游玩。"),
            notices(before, after, action).map { it.line() }
        )
        assertEquals(listOf(3), notices(before, after, action, AuditLogSource.MOBILE_APP, actorKey = 2).map { it.registrationKey })
        val released = after.copy(waiting = after.waiting.filterNot { it.key == 3 }.map { it.copy(fixedPartnerKey = null) })
        assertEquals(
            "固定组合已解除／这份登记的固定组合已解除，本次游玩偏好为“允许他人加入”。",
            notices(after, released, QueueAction.RemoveRegistrations("A", setOf(3))).single { it.registrationKey == 2 }.line()
        )
    }

    @Test
    fun undoingARemovalGivesTheRegistrationBack() {
        val before = MachineQueue(playing = listOf(registration(2)))
        val after = MachineQueue(playing = listOf(registration(1)), waiting = listOf(registration(2)))
        val told = notices(before, after, eventType = PublicQueueEventType.QUEUE_RESTORED).associateBy { it.registrationKey }
        assertEquals("登记已恢复／现场已撤销上一步操作，这份登记已恢复，当前在游玩位置 A。", told.getValue(1).line())
        assertEquals("登记已撤回至等待顺序／这份登记已由游玩位置 A 撤回，当前在位置 A1。", told.getValue(2).line())
    }

    @Test
    fun aTransferNamesBothMachinesAndWhatChangedWithIt() {
        val pair = registration(2, "北川").copy(fixedPartnerKey = 3, preference = PlayPreference.OPEN_TO_JOIN)
        val partner = registration(3, "小雨").copy(fixedPartnerKey = 2, preference = PlayPreference.OPEN_TO_JOIN)
        val entry = createMachineTransferAuditLog(
            category = AuditLogCategory.MACHINE_A,
            sourceMachineLabel = "左侧·机台 A",
            destinationMachineLabel = "右侧·机台 B",
            registrations = listOf(pair),
            releasedPartnerRegistrations = listOf(partner),
            destinationMachineCapacity = 1
        )!!
        assertEquals(
            listOf(
                "登记已转至 右侧·机台 B／这份登记已由现场终端从 左侧·机台 A 转至 右侧·机台 B 的队尾。" +
                    "原固定组合已解除，本次游玩偏好恢复为“允许他人加入”。目标机台仅能容纳一人游玩，本次登记已改为“单人游玩”。",
                "固定组合已解除／这份登记的固定组合已解除，本次游玩偏好为“允许他人加入”。"
            ),
            entry.playerNotices.map { it.line() }
        )
    }

    @Test
    fun theSystemsMovesAcrossAPairAreTold() {
        val arrived = createPairedPlaceArrivalAuditLog(
            category = AuditLogCategory.MACHINE_B,
            sourceMachineLabel = "左侧·机台 A",
            destinationMachineLabel = "右侧·机台 B",
            registrations = listOf(registration(9, "北川")),
            playing = listOf(registration(9, "北川"), registration(8, "小雨"))
        )!!
        assertEquals(
            "现在轮到本人游玩／这份登记已自动转至 右侧·机台 B，并进入游玩位置 B，与“小雨”共同游玩。请前往 右侧·机台 B。",
            arrived.playerNotices.single().line()
        )
        val announced = createPairedArrangementNoticeAuditLog(
            category = AuditLogCategory.MACHINE_A,
            homeMachineLabel = "左侧·机台 A",
            pairedMachineLabel = "右侧·机台 B",
            registration = registration(9),
            earliestArrangementClockTime = "21:52"
        )
        assertEquals(
            "登记可能自动转至 右侧·机台 B／右侧·机台 B 能够更早安排这份登记游玩。最早 21:52 之后，" +
                "这份登记可能自动转至该机台，请合理安排时间。可以在“更改游玩偏好”中取消。",
            announced.playerNotices.single().line()
        )
    }

    @Test
    fun theVenuesNoticesSpeakOfThisRegistration() {
        val pending = registration(2).copy(requiresOnSiteCheckIn = true)
        assertEquals(
            listOf(
                "左侧·机台 A 已停止使用／原因：机台断网。这份登记及其顺序已保留，停止期间不会推进队列。",
                "左侧·机台 A 已停止使用／原因：机台断网。这份登记及其顺序已保留，停止期间不会推进队列。签到计时已暂停，恢复正常使用后会从头开始。"
            ),
            machineStoppedNotices("左侧·机台 A", "机台断网", listOf(registration(1), pending)).map { it.line() }
        )
        assertEquals(
            "左侧·机台 A 已恢复正常使用／保留的登记顺序已经恢复。请在 20:30 前签到。",
            machineRestoredNotices("左侧·机台 A", listOf(pending)) { "20:30" }.single().line()
        )
        assertTrue(registrationClosedNotices(listOf(registration(1)), atBusinessEnd = true).single().quiet)
        assertFalse(registrationClosedNotices(listOf(registration(1)), atBusinessEnd = false).single().quiet)
        assertNull(newQueueNotice().registrationKey)
    }

    @Test
    fun noticesSurviveBeingKeptWithTheLog() {
        val entry = createAuditLogEntry(
            category = AuditLogCategory.MACHINE_A,
            title = "左侧·机台 A 已停止使用",
            detail = "原因：机台断网。",
            publicEventType = PublicQueueEventType.MACHINE_STOPPED,
            affectedRegistrationKeys = listOf(2)
        ).copy(
            playerNotices = machineStoppedNotices("左侧·机台 A", "机台断网", listOf(registration(2))) +
                PlayerNotice(2, PlayerNoticeKind.ORDER_CHANGED, "等待顺序已调整", "a", "b", quiet = true) + newQueueNotice()
        )
        assertEquals(entry.playerNotices, deserializeAuditLogs(serializeAuditLogs(listOf(entry))).single().playerNotices)
    }
}
