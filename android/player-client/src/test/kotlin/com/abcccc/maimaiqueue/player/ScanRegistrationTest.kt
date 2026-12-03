package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId

/** The scan flow keeps the website's scan page's steps, request and sentences. */
class ScanRegistrationTest {
    private val zone = ZoneId.of("Asia/Shanghai")
    private val now = 1_795_862_520_000L // 2026-11-28 18:42 in Asia/Shanghai
    private val token = "t".repeat(40)

    private fun profile(fields: JSONObject.() -> Unit = {}) = JSONObject()
        .put("profile_id", "p-1").put("nickname", "北川").put("gender", "MALE")
        .put("default_preference", "SOLO").put("qq_present", true).put("qq_public", false)
        .put("setup_complete", true).put("profile_revision", 4).put("last_allows_passing", true)
        .apply(fields)

    private fun sessionPayload(
        capacity: Int = 2,
        paired: Boolean = false,
        operations: List<String> = listOf("SET_ALLOWS_PASSING", "RENAME_REGISTRATION"),
        closesAt: Long? = null,
        profiles: List<JSONObject> = listOf(profile())
    ) = JSONObject()
        .put(
            "session",
            JSONObject().put("machine_id", "A").put("machine_name", "左侧 · 机台 A")
                .put("machine_configuration", JSONObject().put("capacity", capacity))
                .put("paired_machine_id", if (paired) "B" else JSONObject.NULL)
                .put("paired_machine_name", if (paired) "右侧·机台 B" else JSONObject.NULL)
                .put("paired_machine_queueing_available", paired)
        )
        .put("capabilities", JSONObject().put("queue_operations", JSONArray(operations)))
        .put(
            "machines",
            JSONArray()
                .put(JSONObject().put("id", "A").put("available", true).put("estimated_wait_minutes", 40))
                .put(JSONObject().put("id", "B").put("available", true).put("estimated_wait_minutes", 12.7))
        )
        .put("business_hours", JSONObject().put("enabled", closesAt != null).put("closes_at", closesAt ?: JSONObject.NULL))
        .put("profiles", JSONArray(profiles))

    /** A server that answers each request from [script] in turn. */
    private class ScriptedScan(vararg script: Pair<String, () -> JSONObject>) : ScanTransport {
        val steps = ArrayDeque(script.toList())
        val sent = mutableListOf<JSONObject>()
        private fun next(kind: String): JSONObject {
            val (expected, answer) = steps.removeFirst()
            assertEquals(expected, kind)
            return answer()
        }
        override fun readScanResult(token: String) = next("result")
        override fun readScanSession(token: String) = next("session")
        override fun submitScan(token: String, payload: JSONObject): JSONObject {
            sent += payload
            return next("submit")
        }
    }

    private val noWait = object : DeliveryWaiter {
        override fun sleep(milliseconds: Long) = Unit
    }

    private fun open(server: ScriptedScan) =
        ScanRegistrationFlow(server, token, noWait, newRequestId = { "req-1" }).apply { open() }

    private val open = { JSONObject().put("status", "OPEN") }

    @Test
    fun anOpenSessionGoesStraightToTheOwnProfile() {
        val flow = open(ScriptedScan("result" to open, "session" to { sessionPayload() }))
        assertEquals(ScanStep.CONFIRM, flow.state.step)
        val data = flow.state.data!!
        val session = data.session!!
        assertEquals("左侧·机台 A", session.machineName)
        assertEquals("请确认玩家资料和本次游玩偏好。完成后会加入 左侧·机台 A。", ScanRegistrationRules.confirmationSubtitle(session))
        assertEquals("约 40 分钟", ScanRegistrationRules.newRegistrationWaitSummary(data, session, ScanChoices("SOLO")))
    }

    // The session of the code on the terminal's home page: no machine; the phone chooses one (S7).
    private fun unboundSessionPayload(
        firstAvailable: Boolean = true,
        profiles: List<JSONObject> = listOf(profile())
    ) = sessionPayload(profiles = profiles).apply {
        put(
            "session",
            JSONObject().put("machine_id", JSONObject.NULL).put("machine_name", JSONObject.NULL)
                .put("paired_machine_id", JSONObject.NULL).put("paired_machine_name", JSONObject.NULL)
                .put("paired_machine_queueing_available", true)
        )
        put(
            "machines",
            JSONArray()
                .put(
                    JSONObject().put("id", "A").put("name", "左侧 · 机台 A").put("available", firstAvailable)
                        .put("unavailable_reason", if (firstAvailable) JSONObject.NULL else "登记已满")
                        .put("registration_count", 2).put("estimated_wait_minutes", 18).put("paired_machine_id", "B")
                        .put("configuration", JSONObject().put("capacity", 2))
                )
                .put(
                    JSONObject().put("id", "B").put("name", "右侧·机台 B").put("available", true)
                        .put("registration_count", 0).put("estimated_wait_minutes", 0).put("paired_machine_id", "A")
                        .put("configuration", JSONObject().put("capacity", 1))
                )
        )
    }

    @Test
    fun aCodeWithoutAMachineStartsWithTheMachineJoinedLast() {
        // As the terminal's confirm page selects it (join-flow-redesign-2026-12), although B waits less.
        val server = ScriptedScan(
            "result" to open,
            "session" to { unboundSessionPayload(profiles = listOf(profile { put("last_joined_machine_id", "A") })) },
            "submit" to { JSONObject().put("status", "PENDING") }
        )
        val flow = open(server)
        assertEquals(ScanStep.CONFIRM, flow.state.step)
        assertEquals(ScanRegistrationRules.LAST_JOINED_CAPTION, flow.state.machineCaption)
        val session = flow.state.data!!.session!!
        assertTrue(session.machineChoice)
        assertEquals("A", session.machineId)
        assertEquals("左侧·机台 A", session.machineName)
        assertEquals("右侧·机台 B", session.pairedMachineName)
        val machines = flow.state.data!!.machines
        assertEquals("2 份登记", ScanRegistrationRules.machineChoiceDescription(machines[0]))
        assertEquals("当前没有登记，可以直接开始。", ScanRegistrationRules.machineChoiceDescription(machines[1]))
        assertEquals("很快可以游玩", ScanRegistrationRules.machineChoiceWait(machines[1]))
        // Machine B takes one player: the registration plays alone there.
        flow.chooseMachine("B")
        assertEquals(ScanRegistrationRules.CHOSEN_CAPTION, flow.state.machineCaption)
        val chosen = flow.state.data!!.session!!
        assertEquals("B", chosen.machineId)
        assertTrue(ScanRegistrationRules.singlePlayerMachine(chosen))
        assertEquals("请确认玩家资料。完成后会以单人游玩加入 右侧·机台 B。", ScanRegistrationRules.confirmationSubtitle(chosen))
        flow.submit(ScanChoices("SOLO"), null)
        assertEquals("B", server.sent.single().getString("machine_id"))
        assertEquals("SOLO", server.sent.single().getString("preference"))
    }

    @Test
    fun withoutARecordTheShortestWaitIsSelected() {
        val flow = open(ScriptedScan("result" to open, "session" to { unboundSessionPayload() }))
        assertEquals("B", flow.state.data!!.session!!.machineId)
        assertEquals(ScanRegistrationRules.NO_RECORD_CAPTION, flow.state.machineCaption)
    }

    @Test
    fun aMachineThatMayEndAfterClosingIsNotSelected() {
        // A, joined last, waits 18 minutes and the venue closes in 10: B is selected instead.
        val payload = unboundSessionPayload(profiles = listOf(profile { put("last_joined_machine_id", "A") }))
            .put("business_hours", JSONObject().put("enabled", true).put("closes_at", now + 10 * 60_000L))
        val flow = ScanRegistrationFlow(
            ScriptedScan("result" to open, "session" to { payload }), token, noWait,
            newRequestId = { "req-1" }, clock = { now }
        ).apply { open() }
        assertEquals("B", flow.state.data!!.session!!.machineId)
        assertEquals(ScanRegistrationRules.SHORTEST_CAPTION, flow.state.machineCaption)
    }

    @Test
    fun aMachineThatCannotBeJoinedIsNeitherChosenFirstNorChosenLater() {
        val flow = open(ScriptedScan("result" to open, "session" to { unboundSessionPayload(firstAvailable = false) }))
        assertEquals("B", flow.state.data!!.session!!.machineId)
        flow.chooseMachine("A")
        assertEquals("B", flow.state.data!!.session!!.machineId)
        assertEquals("登记已满", ScanRegistrationRules.machineChoiceDescription(flow.state.data!!.machines[0]))
        assertEquals("", ScanRegistrationRules.machineChoiceWait(flow.state.data!!.machines[0]))
    }

    @Test
    fun theCodeOfStep2SendsNoMachine() {
        val server = ScriptedScan("result" to open, "session" to { sessionPayload() }, "submit" to { JSONObject().put("status", "PENDING") })
        val flow = open(server)
        assertFalse(flow.state.data!!.session!!.machineChoice)
        flow.chooseMachine("B")
        assertEquals("A", flow.state.data!!.session!!.machineId)
        flow.submit(ScanChoices("SOLO"), null)
        assertFalse(server.sent.single().has("machine_id"))
    }

    @Test
    fun aSessionOpenedAMomentAgoIsReadAtOnce() {
        // No question for its result first: one request less between the scan and the page.
        val flow = ScanRegistrationFlow(ScriptedScan("session" to { sessionPayload() }), token, noWait)
        assertEquals(ScanStep.CONFIRM, flow.open(justOpened = true).step)
        val ended = ScanRegistrationFlow(
            ScriptedScan("session" to { throw PlayerApiException("二维码已过期，请在现场终端重新显示二维码。", status = 410) }), token, noWait
        )
        assertEquals(ScanStep.REJECTED, ended.open(justOpened = true).step)
        assertEquals("二维码已过期，请在现场终端重新显示二维码。", ended.state.resultDetail)
    }

    @Test
    fun anEndedSessionShowsItsResult() {
        val flow = open(ScriptedScan("result" to { JSONObject().put("status", "APPLIED").put("result_detail", "已加入 机台 A。") }))
        assertEquals(ScanStep.SUCCESS, flow.state.step)
        assertEquals("已加入 机台 A。", flow.state.resultDetail)
        val expired = open(ScriptedScan("result" to { throw PlayerApiException("二维码已过期，请在现场终端重新显示二维码。", status = 410) }))
        assertEquals(ScanStep.REJECTED, expired.state.step)
        assertEquals("二维码已过期，请在现场终端重新显示二维码。", expired.state.resultDetail)
        val down = open(ScriptedScan("result" to { throw PlayerApiException("", status = 503) }))
        assertEquals(ScanStep.ERROR, down.state.step)
        assertEquals("无法打开这次移动设备登记。", down.state.errorDetail)
    }

    @Test
    fun aSignInTheServerNoLongerAcceptsAsksToSignIn() {
        val flow = open(
            ScriptedScan("result" to open, "session" to { throw PlayerApiException("登录已失效，请重新登录。", status = 401) })
        )
        assertEquals(ScanStep.ERROR, flow.state.step)
        assertTrue(flow.state.signInNeeded)
        val ended = open(ScriptedScan("result" to { throw PlayerApiException("二维码已过期。", status = 410) }))
        assertFalse(ended.state.signInNeeded)
    }

    @Test
    fun withoutTheOwnProfileTheAppSaysSo() {
        val flow = open(ScriptedScan("result" to open, "session" to { sessionPayload(profiles = emptyList()) }))
        assertEquals(ScanStep.ERROR, flow.state.step)
        assertEquals(ScanRegistrationFlow.OWN_PROFILE_MISSING, flow.state.errorDetail)
    }

    @Test
    fun theRequestCarriesOnlyWhatWasOffered() {
        val server = ScriptedScan(
            "result" to open,
            "session" to { sessionPayload(paired = true, profiles = listOf(profile { put("default_preference", "ASK_EVERY_TIME") })) },
            "submit" to { JSONObject().put("status", "PENDING") },
            "result" to { JSONObject().put("status", "APPLIED") }
        )
        val flow = open(server)
        val data = flow.state.data!!
        val session = data.session!!
        val profile = flow.state.profile!!
        val choices = ScanRegistrationRules.initialChoices(session, profile)
        assertNull("asks every time: nothing chosen yet", choices.selectedPreference)
        assertTrue("the last answer to passing", choices.allowsPassing)
        assertTrue(ScanRegistrationRules.rememberOffered(data, session, profile))
        assertTrue(ScanRegistrationRules.showsPairedTickBox(session))

        // Nothing chosen: the page asks for a choice and sends nothing.
        assertEquals("请选择本次游玩偏好。", flow.submit(choices, null).errorDetail)
        assertTrue(server.sent.isEmpty())

        val chosen = choices.copy(selectedPreference = "SOLO", allowsPairedArrangement = true, rememberPreference = true)
        assertEquals("最快约 12 分钟", ScanRegistrationRules.newRegistrationWaitSummary(data, session, chosen))
        assertFalse(ScanRegistrationRules.passingForSoloDefault(data, session, profile, chosen))
        assertEquals(ScanStep.PENDING, flow.submit(chosen, null).step)
        assertEquals("正在等待现场终端确认。", flow.state.resultDetail)
        assertEquals(
            JSONObject().put("request_id", "req-1").put("preference", "SOLO").put("remember_preference", true)
                .put("also_queues_at_paired_machine", true).put("allows_passing", true)
                .put("profile_id", "p-1").put("expected_profile_revision", 4).toString(),
            server.sent.single().toString()
        )
        assertEquals(ScanStep.SUCCESS, flow.pollResult().step)
        assertEquals("已通过移动设备加入排队。", flow.state.resultDetail)
    }

    @Test
    fun aMachineForOnePlaysAloneAndOffersNoPassing() {
        val server = ScriptedScan(
            "result" to open,
            "session" to { sessionPayload(capacity = 1, profiles = listOf(profile { put("default_preference", "OPEN_TO_JOIN") })) },
            "submit" to { JSONObject().put("status", "REJECTED").put("result_detail", "这名玩家已在队列中。") }
        )
        val flow = open(server)
        val session = flow.state.data!!.session!!
        assertEquals("请确认玩家资料。完成后会以单人游玩加入 左侧·机台 A。", ScanRegistrationRules.confirmationSubtitle(session))
        val choices = ScanRegistrationRules.initialChoices(session, flow.state.profile!!)
        assertEquals("SOLO", choices.selectedPreference)
        assertEquals(ScanStep.REJECTED, flow.submit(choices, null).step)
        assertEquals("这名玩家已在队列中。", flow.state.resultDetail)
        assertFalse(server.sent.single().has("allows_passing"))
    }

    @Test
    fun anIncompleteProfileIsCompletedFirst() {
        val server = ScriptedScan(
            "result" to open,
            "session" to { sessionPayload(profiles = listOf(profile { put("setup_complete", false).put("qq_present", false).put("qq_public", true) })) },
            "submit" to { throw PlayerApiException("这个 QQ 号已被其他玩家资料使用。", code = "QQ_ALREADY_USED", status = 409) }
        )
        val flow = open(server)
        assertEquals(ScanStep.COMPLETE, flow.state.step)
        val profile = flow.state.profile!!
        val completion = ScanRegistrationRules.initialCompletion(profile)
        assertEquals("PUBLIC_WEBSITE", completion.qqVisibility)
        assertFalse(ScanRegistrationRules.completionValid(profile, completion))
        assertEquals(ScanStep.COMPLETE, flow.continueCompletion(completion).step)
        val filled = completion.copy(qqNumber = " 23456789 ")
        assertEquals(ScanStep.CONFIRM, flow.continueCompletion(filled).step)
        val state = flow.submit(ScanRegistrationRules.initialChoices(flow.state.data!!.session!!, profile), filled)
        assertEquals(ScanStep.COMPLETE, state.step)
        assertEquals("这个 QQ 号已被其他玩家资料使用。", state.errorDetail)
        val sentCompletion = server.sent.single().getJSONObject("profile_completion")
        assertEquals("23456789", sentCompletion.getString("qq_number"))
        assertEquals("PUBLIC_WEBSITE", sentCompletion.getString("qq_visibility"))
        assertTrue("a server up to 1.1.0", sentCompletion.getBoolean("notify_queue_changes"))
    }

    @Test
    fun aLostAnswerIsSentAgainWithTheSameRequest() {
        var attempts = 0
        val server = ScriptedScan(
            "result" to open,
            "session" to { sessionPayload() },
            "submit" to { attempts++; throw ConnectionLostException() },
            *Array(6) { "submit" to { attempts++; throw ConnectionLostException() } },
            "submit" to { JSONObject().put("status", "APPLIED") }
        )
        var confirmations = 0
        val flow = ScanRegistrationFlow(server, token, noWait, newRequestId = { "req-1" }, onConfirming = { confirmations++ })
        flow.open()
        val state = flow.submit(ScanRegistrationRules.initialChoices(flow.state.data!!.session!!, flow.state.profile!!), null)
        assertEquals(ScanStep.SUBMIT_ERROR, state.step)
        assertEquals("暂时无法确认登记是否已经提交。", state.resultDetail)
        assertEquals(7, attempts)
        assertEquals(6, confirmations)
        assertEquals(ScanStep.SUCCESS, flow.resend().step)
        assertEquals(setOf("req-1"), server.sent.map { it.getString("request_id") }.toSet())
    }

    @Test
    fun theClosingWarningIsAskedOnce() {
        val closesAt = now + 30 * 60_000
        val flow = open(ScriptedScan("result" to open, "session" to { sessionPayload(closesAt = closesAt) }))
        val data = flow.state.data!!
        val session = data.session!!
        assertTrue(ScanRegistrationRules.needsClosingWarning(data, session, acknowledged = false, nowMillis = now))
        assertFalse(ScanRegistrationRules.needsClosingWarning(data, session, acknowledged = true, nowMillis = now))
        assertEquals(
            WaitEstimateCopy.closingWarningText("左侧·机台 A", 40, "19:12", emptyList()),
            ScanRegistrationRules.closingWarningSentence(data, session, zone)
        )
    }
}
