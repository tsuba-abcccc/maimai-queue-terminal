package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.time.ZoneId

/** The online join keeps the website's steps, request and sentences. */
class OnlineJoinTest {
    private val zone = ZoneId.of("Asia/Shanghai")
    private val now = 1_795_862_520_000L // 2026-11-28 18:42 in Asia/Shanghai
    private val queueId = "44444444-5555-4666-8777-888888888888"
    private val stableA = "1".repeat(32)
    private val stableB = "2".repeat(32)

    private fun registration(id: Char, name: String) = JSONObject()
        .put("registration_id", id.toString().repeat(24)).put("display_id", name).put("preference", "SOLO")
        .put("registration_type", "PLAYER_PROFILE").put("created_at", now - 60_000)

    private fun context(closesAt: Long? = null, revision: Int = 3, stableIdOfA: String = stableA): OnlineJoinContext {
        val snapshot = JSONObject()
            .put("queue_id", queueId).put("machine_configuration_revision", revision).put("received_at", now - 5_000)
            .put("registration_open", true)
            .put("business_hours", JSONObject().put("enabled", closesAt != null).put("closes_at", closesAt ?: JSONObject.NULL))
            .put("capabilities", JSONObject().put("online_registration", true).put("queue_operations", JSONArray().put("SET_ALLOWS_PASSING")))
            .put(
                "machines",
                JSONObject()
                    .put("A", JSONObject().put("name", "左侧·机台 A").put("stable_id", stableIdOfA).put("paired_machine_id", "B")
                        .put("waiting_positions", JSONArray().put(JSONObject().put("registrations", JSONArray().put(registration('c', "小雨"))))))
                    .put("B", JSONObject().put("name", "右侧·机台 B").put("stable_id", stableB).put("paired_machine_id", "A"))
            )
        val read = QueueSnapshot.read(snapshot, now)
        return OnlineJoinContext(
            queueId = read.fields.queueId,
            machineConfigurationRevision = read.fields.machineConfigurationRevision,
            machines = read.machines,
            groups = read.layout.groups,
            state = QueueSnapshot.pageState(read, now),
            businessHours = read.fields.businessHours,
            queueOperations = read.fields.capabilities.queueOperations
        )
    }

    private fun lookupAnswer(defaultPreference: String = "ASK_EVERY_TIME", existing: JSONObject? = null) = JSONObject()
        .put("profile", JSONObject().put("profile_id", "p-1").put("nickname", " 北川 ").put("qq_number", "12345678")
            .put("default_preference", defaultPreference).put("gender", "male").put("last_allows_passing", true).put("setup_version", 1))
        .put("queue_id", queueId).put("machine_configuration_revision", 3)
        .put(
            "machines",
            JSONArray()
                .put(JSONObject().put("id", "b").put("name", "右侧 · 机台 B").put("stable_id", stableB).put("available", true)
                    .put("registration_count", 0).put("estimated_wait_minutes", 0).put("paired_machine_id", "A"))
                .put(JSONObject().put("id", "A").put("name", "左侧·机台 A").put("stable_id", stableA).put("available", true)
                    .put("registration_count", 1).put("estimated_wait_minutes", 50).put("paired_machine_id", "B"))
                .put(JSONObject().put("id", "K").put("available", true))
        )
        .put("existing_registration", existing ?: JSONObject.NULL)

    private class ScriptedJoin(vararg script: Pair<String, () -> JSONObject>) : OnlineJoinTransport {
        val steps = ArrayDeque(script.toList())
        val sent = mutableListOf<JSONObject>()
        private fun next(kind: String): JSONObject {
            val (expected, answer) = steps.removeFirst()
            assertEquals(expected, kind)
            return answer()
        }
        override fun lookupOnlineProfile(qqNumber: String) = next("lookup")
        override fun submitOnlineJoin(payload: JSONObject): JSONObject {
            sent += JSONObject(payload.toString())
            return next("submit")
        }
        override fun readOnlineCommand(commandId: String) = next("command")
    }

    private val noWait = object : DeliveryWaiter {
        override fun sleep(milliseconds: Long) = Unit
    }

    @Test
    fun theOwnProfileIsLookedUpAndConfirmed() {
        val context = context()
        val server = ScriptedJoin("lookup" to { lookupAnswer() })
        val flow = OnlineJoinFlow(server, noWait, OnlineJoinAudience.SELF) { "req-1" }
        val state = flow.lookUp("12345678", context)
        assertEquals(OnlineJoinStep.CONFIRM, state.step)
        val lookup = state.lookup!!
        assertEquals("北川", lookup.profile.nickname)
        assertEquals("MALE", lookup.profile.gender)
        assertEquals(listOf("A", "B"), lookup.machines.map { it.id })
        assertEquals("右侧·机台 B", lookup.machines[1].name)
        val options = OnlineJoinRules.machineOptions(lookup, context)
        val machineA = options.first()
        assertNull("asks every time", OnlineJoinRules.initialPreference(machineA, lookup.profile))
        assertEquals("请确认玩家资料和本次游玩偏好。完成后会加入 左侧·机台 A。", OnlineJoinRules.confirmSubtitle(machineA))
        assertEquals(
            OnlineJoinMachineRow(WaitEstimateCopy.machineQueueSummary(1, 1, "当前没有登记，可以直接开始。"), "", WaitEstimateCopy.newRegistrationWaitText(50)),
            OnlineJoinRules.machineRow(machineA, context)
        )
        val choices = OnlineJoinChoices("A", preference = "SOLO", queuesAtBoth = true)
        assertEquals(WaitEstimateCopy.newRegistrationWaitTextWithPaired(50, 0), OnlineJoinRules.waitSummary(machineA, options, choices))
        assertTrue("the profile's last answer", OnlineJoinRules.passingTicked(machineA, lookup.profile, choices, context.queueOperations))
        assertFalse(OnlineJoinRules.passingTicked(machineA, lookup.profile, choices.copy(preference = "OPEN_TO_JOIN"), context.queueOperations))
    }

    @Test
    fun theRequestCarriesTheGuardsAndTheOfferedAnswers() {
        val context = context()
        val server = ScriptedJoin(
            "lookup" to { lookupAnswer() },
            "submit" to { throw PlayerApiException(OnlineJoinRules.LEGACY_FIELD_REFUSAL, status = 400) },
            "submit" to { JSONObject().put("command_id", "c7").put("status", "PENDING") },
            "command" to { JSONObject().put("status", "PENDING") },
            "command" to { JSONObject().put("status", "APPLIED").put("result_registration_id", "r".repeat(24)) }
        )
        val flow = OnlineJoinFlow(server, noWait, OnlineJoinAudience.OTHER) { "req-1" }
        flow.lookUp("12345678", context)
        assertEquals("请选择本次游玩偏好。", flow.submit(OnlineJoinChoices("A", preference = null), context).error)
        assertTrue(server.sent.isEmpty())
        val state = flow.submit(OnlineJoinChoices("A", preference = "SOLO", queuesAtBoth = true, allowsPassingAnswer = false), context)
        assertEquals(OnlineJoinStep.PENDING, state.step)
        assertEquals("c7", state.commandId)
        assertEquals(
            JSONObject().put("request_id", "req-1").put("qq", "12345678").put("machine_id", "A").put("preference", "SOLO")
                .put("expected_queue_id", queueId).put("expected_machine_configuration_revision", 3)
                .put("expected_machine_stable_id", stableA).put("also_queues_at_paired_machine", true).put("allows_passing", false)
                .toString(),
            server.sent[0].toString()
        )
        assertFalse("an older server gets the request without the stable id", server.sent[1].has("expected_machine_stable_id"))
        assertEquals(OnlineJoinStep.PENDING, flow.pollCommand().step)
        val success = flow.pollCommand()
        assertEquals(OnlineJoinStep.SUCCESS, success.step)
        assertEquals("线上登记已经加入等待顺序。", success.resultDetail)
        assertEquals("r".repeat(24), success.resultRegistrationId)
    }

    @Test
    fun aChangedQueueAsksForANewLookup() {
        val server = ScriptedJoin("lookup" to { lookupAnswer("SOLO") })
        val flow = OnlineJoinFlow(server, noWait, OnlineJoinAudience.SELF) { "req-1" }
        flow.lookUp("12345678", context())
        val changed = flow.submit(OnlineJoinChoices("A", preference = "SOLO"), context(revision = 4))
        assertEquals(OnlineJoinStep.SELF_ERROR, changed.step)
        assertEquals(OnlineJoinRules.CONTEXT_CHANGED, changed.error)
        assertNull(changed.lookup)

        val other = OnlineJoinFlow(ScriptedJoin("lookup" to { lookupAnswer("SOLO") }), noWait, OnlineJoinAudience.OTHER) { "req-2" }
        other.lookUp("12345678", context())
        val moved = other.submit(OnlineJoinChoices("A", preference = "SOLO"), context(stableIdOfA = "3".repeat(32)))
        assertEquals(OnlineJoinStep.LOOKUP, moved.step)
        assertEquals(OnlineJoinRules.MACHINE_CHANGED, moved.error)
    }

    @Test
    fun aLostAnswerLeavesTheResultUnknownUntilSentAgain() {
        val server = ScriptedJoin(
            "lookup" to { lookupAnswer("OPEN_TO_JOIN") },
            *Array(7) { "submit" to { throw ConnectionLostException() } },
            "submit" to { JSONObject().put("status", "REJECTED") },
            "command" to { JSONObject().put("status", "REJECTED").put("result_detail", "这名玩家已在队列中。") }
        )
        val flow = OnlineJoinFlow(server, noWait, OnlineJoinAudience.SELF) { "req-1" }
        flow.lookUp("12345678", context())
        assertEquals(OnlineJoinStep.UNKNOWN, flow.submit(OnlineJoinChoices("A", preference = null), context()).step)
        val rejected = flow.resend()
        assertEquals(OnlineJoinStep.REJECTED, rejected.step)
        assertEquals("这名玩家已在队列中。", rejected.resultDetail)
        assertEquals(setOf("req-1"), server.sent.map { it.getString("request_id") }.toSet())
        assertFalse("OPEN_TO_JOIN offers no passing", server.sent.last().has("allows_passing"))
    }

    @Test
    fun lookupProblemsUseTheWebsitesSentences() {
        val flow = OnlineJoinFlow(ScriptedJoin(), noWait, OnlineJoinAudience.OTHER)
        assertEquals("请输入 5 至 12 位数字的 QQ 号。", flow.lookUp("1234", context()).error)
        val incomplete = OnlineJoinFlow(
            ScriptedJoin("lookup" to { JSONObject().put("profile", JSONObject().put("nickname", "北川")) }),
            noWait, OnlineJoinAudience.SELF
        )
        val state = incomplete.lookUp("12345678", context())
        assertEquals(OnlineJoinStep.SELF_ERROR, state.step)
        assertEquals("服务器返回的玩家资料不完整，请在现场终端检查资料。", state.error)
    }

    @Test
    fun theClosingWarningNamesMachinesThatAreNotLate() {
        val closesAt = now + 30 * 60_000
        val context = context(closesAt = closesAt)
        val flow = OnlineJoinFlow(ScriptedJoin("lookup" to { lookupAnswer() }), noWait, OnlineJoinAudience.SELF)
        val lookup = flow.lookUp("12345678", context).lookup!!
        val options = OnlineJoinRules.machineOptions(lookup, context)
        val machineA = options.first { it.id == "A" }
        assertTrue(OnlineJoinRules.needsClosingWarning(machineA, OnlineJoinChoices("A", null), context, now))
        assertFalse(OnlineJoinRules.needsClosingWarning(machineA, OnlineJoinChoices("A", null, closingAcknowledgedMachineIds = setOf("A")), context, now))
        assertEquals(
            WaitEstimateCopy.closingWarningText("左侧·机台 A", 50, "19:12", listOf("右侧·机台 B")),
            OnlineJoinRules.closingWarningText(machineA, options, context, now, zone)
        )
    }

    @Test
    fun anExistingRegistrationIsNamedAsThePageNamesIt() {
        val context = context()
        val locations = QueueSnapshot.registrationLocations(context.machines)
        val existing = JSONObject().put("registration_id", "c".repeat(24)).put("machine_id", "A").put("position", "WAITING").put("position_index", 1)
        assertEquals("位置 A1", OnlineJoinRules.existingRegistrationText(existing, locations))
        assertEquals("位置 B2", OnlineJoinRules.existingRegistrationText(JSONObject().put("machine_id", "B").put("position_index", 2), locations))
        assertEquals("游玩位置 B", OnlineJoinRules.existingRegistrationText(JSONObject().put("machine_id", "B").put("position", "PLAYING"), locations))
        val flow = OnlineJoinFlow(ScriptedJoin("lookup" to { lookupAnswer(existing = existing) }), noWait, OnlineJoinAudience.SELF)
        assertEquals(OnlineJoinStep.EXISTING, flow.lookUp("12345678", context).step)
    }
}
