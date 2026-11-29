package com.abcccc.maimaiqueue.player

import org.json.JSONObject
import java.time.ZoneId
import java.util.UUID

// 线上登记 in the app (screens J4, J4-a and J5): the website's online join on the queue page
// (QueueStatusPanel.vue: queryOnlineProfile, the onlineJoin* computed values, submitOnlineJoin,
// deliverOnlineJoin, pollOnlineJoinCommand) with the same steps, request and sentences. The
// player joins with their own profile (SELF) or, as on the website, looks up someone else's by
// QQ number (OTHER). Ported by reading the page; OnlineJoinTest holds the sentences.

/** A machine as the online join offers it. */
data class OnlineJoinMachine(
    val id: String,
    val stableId: String,
    val groupId: String,
    val name: String,
    val configuration: MachineConfiguration,
    val capacity: Int,
    val operational: Boolean,
    val registrationCount: Int,
    val estimatedWaitMinutes: Int?,
    /** False for the machines taken from the public queue before the profile is looked up. */
    val estimatedWaitKnown: Boolean,
    val available: Boolean,
    val unavailableReason: String?,
    val pairedMachineId: String?
)

data class OnlineJoinProfile(
    val profileId: String?,
    val publicPlayerId: String?,
    val nickname: String,
    val qqNumber: String,
    val gender: String,
    /** SOLO, OPEN_TO_JOIN or ASK_EVERY_TIME. */
    val defaultPreference: String,
    val pairedQueueExplanationShown: Boolean,
    val passingExplanationShown: Boolean,
    val lastAllowsPassing: Boolean,
    val setupComplete: Boolean
)

/** What POST /api/queue-online/profile answers. */
data class OnlineJoinLookup(
    val profile: OnlineJoinProfile,
    val queueId: String?,
    val machineConfigurationRevision: Int,
    val machines: List<OnlineJoinMachine>,
    val groups: List<MachineGroup>,
    /** The player's registration already in the queue, as the server describes it. */
    val existingRegistration: JSONObject?
)

/** One row of the machine list, as the terminal's 选择机台. */
data class OnlineJoinMachineRow(val description: String, val badge: String, val wait: String)

/** A machine group of the list, with its machines. */
data class OnlineJoinGroup(val id: String, val name: String, val machines: List<OnlineJoinMachine>)

/** What the player answered while confirming. */
data class OnlineJoinChoices(
    val machineId: String,
    /** SOLO or OPEN_TO_JOIN; null until chosen where the profile asks every time. */
    val preference: String?,
    /** The tick box for the two machines; offered only where the machine has a pair. */
    val queuesAtBoth: Boolean = false,
    /** The answer to the passing tick box; null until answered, when the profile's last answer shows. */
    val allowsPassingAnswer: Boolean? = null,
    /** The machines whose closing warning was answered with 仍然继续. */
    val closingAcknowledgedMachineIds: Set<String> = emptySet()
)

/** What the queue page holds that the online join checks against. */
data class OnlineJoinContext(
    val queueId: String?,
    val machineConfigurationRevision: Int,
    val machines: List<QueueMachine>,
    val groups: List<MachineGroup>,
    val state: QueuePageState,
    val businessHours: BusinessHours,
    val queueOperations: List<String>?
)

object OnlineJoinRules {
    fun normalizeMachine(source: JSONObject?, pageMachines: List<QueueMachine>): OnlineJoinMachine {
        val s = source ?: JSONObject()
        val id = jsString(jsOr(s.value("id"), "")).uppercase()
        val name = MachineConfigurations.formatMiddleDots(jsString(jsOr(s.value("name"), "机台 $id")))
        val configuration = MachineConfigurations.normalize(s, MachineDefinition(id, name))
        val registrationCount = QueueSnapshot.toNonNegativeInteger(s.either("registration_count", "registrationCount"))?.toInt() ?: 0
        val operational = s.notFalse("operational")
        val pageMachine = pageMachines.firstOrNull { it.id == id }
        return OnlineJoinMachine(
            id = id,
            stableId = QueueSnapshot.normalizeInternalId(s.either("stable_id", "stableId"))
                ?: pageMachine?.stableId?.takeIf(String::isNotEmpty)
                ?: QueueSnapshot.defaultMachineStableId(id),
            groupId = QueueSnapshot.normalizeInternalId(s.either("group_id", "groupId"))
                ?: pageMachine?.groupId?.takeIf(String::isNotEmpty)
                ?: QueueSnapshot.DEFAULT_MACHINE_GROUP_ID,
            name = name,
            configuration = configuration,
            capacity = configuration.capacity,
            operational = operational,
            registrationCount = registrationCount,
            estimatedWaitMinutes = QueueSnapshot.toNonNegativeInteger(s.either("estimated_wait_minutes", "estimatedWaitMinutes"))?.toInt(),
            estimatedWaitKnown = true,
            available = s.flag("available") && operational && registrationCount < 20,
            unavailableReason = (s.either("unavailable_reason", "unavailableReason") as? String)
                ?: when {
                    !operational -> "机台已停止使用"
                    registrationCount >= 20 -> "登记已满"
                    else -> null
                },
            pairedMachineId = QueueSnapshot.normalizePairedMachineId(s.either("paired_machine_id", "pairedMachineId"))
        )
    }

    fun normalizeProfile(source: Any?): OnlineJoinProfile? {
        val s = source as? JSONObject ?: return null
        val qqNumber = QueueSnapshot.normalizeQqNumber(s.either("qq_number", "qqNumber"))
        val nickname = jsTrim(jsString(jsOr(s.value("nickname"), "")))
        val defaultPreference = jsString(s.either("default_preference", "defaultPreference") ?: "").uppercase()
        if (qqNumber == null || nickname.isEmpty() || defaultPreference !in setOf("SOLO", "OPEN_TO_JOIN", "ASK_EVERY_TIME")) {
            return null
        }
        return OnlineJoinProfile(
            profileId = s.either("profile_id", "profileId") as? String,
            publicPlayerId = s.either("public_player_id", "publicPlayerId") as? String,
            nickname = nickname,
            qqNumber = qqNumber,
            gender = jsString(jsOr(s.value("gender"), "UNDISCLOSED")).uppercase(),
            defaultPreference = defaultPreference,
            pairedQueueExplanationShown = s.flag("paired_machine_queueing_introduced"),
            passingExplanationShown = s.flag("passing_introduced"),
            lastAllowsPassing = s.flag("last_allows_passing"),
            setupComplete = jsNumber(s.either("setup_version", "setupVersion") ?: 0) >= 1
        )
    }

    /** The answer of the profile lookup; null when the profile is not complete. */
    fun readLookup(data: JSONObject, context: OnlineJoinContext): OnlineJoinLookup? {
        val profile = normalizeProfile(data.value("profile")) ?: return null
        val machines = data.array("machines")?.items().orEmpty()
            .map { normalizeMachine(it as? JSONObject, context.machines) }
            .filter { it.id in QueueSnapshot.SUPPORTED_MACHINE_IDS }
            .sortedBy { QueueSnapshot.SUPPORTED_MACHINE_IDS.indexOf(it.id) }
        return OnlineJoinLookup(
            profile = profile,
            queueId = (data.either("queue_id", "queueId") as? String) ?: context.queueId,
            machineConfigurationRevision = maxOf(
                1,
                QueueSnapshot.toNonNegativeInteger(data.either("machine_configuration_revision", "machineConfigurationRevision"))
                    ?.toInt()?.takeIf { it != 0 } ?: context.machineConfigurationRevision
            ),
            machines = machines,
            groups = normalizeGroups(data, machines, context.groups),
            existingRegistration = data.either("existing_registration", "existingRegistration") as? JSONObject
        )
    }

    fun normalizeGroups(data: JSONObject, remoteMachines: List<OnlineJoinMachine>, configuredGroups: List<MachineGroup>): List<MachineGroup> {
        val groups = mutableListOf<MachineGroup>()
        val seenIds = mutableSetOf<String>()
        data.either("machine_groups", "machineGroups").asArray()?.items()?.forEach { item ->
            val group = item as? JSONObject
            val id = QueueSnapshot.normalizeInternalId(group?.value("id"))
            val name = jsTrim(jsString(jsOr(group?.value("name"), "")))
            if (id != null && name.isNotEmpty() && id !in seenIds) {
                groups += MachineGroup(id, name.take(12))
                seenIds += id
            }
        }
        if (groups.isEmpty()) return configuredGroups
        val usedIds = remoteMachines.map { it.groupId }.toSet()
        return groups.filter { it.id in usedIds }
    }

    /** The machines offered: those of the lookup, or before it the machines of the public queue. */
    fun machineOptions(lookup: OnlineJoinLookup?, context: OnlineJoinContext): List<OnlineJoinMachine> {
        lookup?.machines?.takeIf { it.isNotEmpty() }?.let { return it }
        return context.machines.map { machine ->
            OnlineJoinMachine(
                id = machine.id,
                stableId = machine.stableId.orEmpty(),
                groupId = machine.groupId.orEmpty(),
                name = machine.name,
                configuration = machine.configuration,
                capacity = machine.capacity,
                operational = machine.operational,
                registrationCount = machine.registrationCount,
                // The public queue carries no wait of a new registration.
                estimatedWaitMinutes = null,
                estimatedWaitKnown = false,
                available = !context.state.closingGrace && machine.synced && machine.operational && machine.registrationCount < 20,
                unavailableReason = when {
                    !machine.operational -> "机台已停止使用"
                    machine.registrationCount >= 20 -> "登记已满"
                    else -> null
                },
                pairedMachineId = null
            )
        }
    }

    fun firstAvailableMachineId(options: List<OnlineJoinMachine>, context: OnlineJoinContext): String =
        options.firstOrNull { it.available }?.id ?: options.firstOrNull()?.id ?: context.machines.firstOrNull()?.id ?: "A"

    /** The machine groups of the list, each with its machines; groups without machines are left out. */
    fun machineGroups(lookup: OnlineJoinLookup?, context: OnlineJoinContext): List<OnlineJoinGroup> {
        val groups = lookup?.groups?.takeIf { it.isNotEmpty() } ?: context.groups
        val fallbackGroup = groups.firstOrNull() ?: MachineGroup(QueueSnapshot.DEFAULT_MACHINE_GROUP_ID, "分组 1")
        val validGroupIds = groups.map { it.id }.toSet()
        val options = machineOptions(lookup, context)
        return groups.map { group ->
            OnlineJoinGroup(group.id, group.name, options.filter { machine ->
                (if (machine.groupId in validGroupIds) machine.groupId else fallbackGroup.id) == group.id
            })
        }.filter { it.machines.isNotEmpty() }
    }

    fun machineRow(machine: OnlineJoinMachine, context: OnlineJoinContext): OnlineJoinMachineRow {
        if (context.state.snapshotStale) return OnlineJoinMachineRow("队列数据已过期", "", "")
        if (!context.state.terminalOnline) return OnlineJoinMachineRow("现场终端离线", "", "")
        if (!machine.operational) {
            val pageMachine = context.machines.firstOrNull { it.id == machine.id }
            return OnlineJoinMachineRow(
                "机台已停止使用：${QueueSnapshot.stopReasonLabel(pageMachine?.stopReason, pageMachine?.stopReasonDetail)}。",
                "已停止使用",
                ""
            )
        }
        if (machine.registrationCount >= 20) {
            return OnlineJoinMachineRow("机台已有 20 份登记，暂不能创建新的登记。", "登记已满", "")
        }
        if (!machine.available) return OnlineJoinMachineRow(machine.unavailableReason?.takeIf(String::isNotEmpty) ?: "当前不可加入", "", "")
        return OnlineJoinMachineRow(
            WaitEstimateCopy.machineQueueSummary(
                machine.registrationCount,
                QueueSnapshot.waitingPositionCounts(context.machines)[machine.id],
                "当前没有登记，可以直接开始。"
            ),
            "",
            if (!machine.estimatedWaitKnown) "" else WaitEstimateCopy.newRegistrationWaitText(machine.estimatedWaitMinutes)
        )
    }

    fun singlePlayerMachine(machine: OnlineJoinMachine?): Boolean = machine?.capacity == 1

    fun needsPreference(machine: OnlineJoinMachine?, profile: OnlineJoinProfile?): Boolean =
        !singlePlayerMachine(machine) && profile?.defaultPreference == "ASK_EVERY_TIME"

    fun pairedMachine(machine: OnlineJoinMachine?, options: List<OnlineJoinMachine>): OnlineJoinMachine? {
        val pairedMachineId = machine?.pairedMachineId?.takeIf(String::isNotEmpty) ?: return null
        return options.firstOrNull { it.id == pairedMachineId }
    }

    fun soloByDefault(machine: OnlineJoinMachine?, profile: OnlineJoinProfile?): Boolean =
        !singlePlayerMachine(machine) && profile?.defaultPreference == "SOLO"

    /** The tick box that lets others pass, inside 单人游玩, where the terminal knows the choice. */
    fun passingAvailable(machine: OnlineJoinMachine?, profile: OnlineJoinProfile?, queueOperations: List<String>?): Boolean =
        (needsPreference(machine, profile) || soloByDefault(machine, profile)) &&
            SoloPassCopy.terminalSupportsQueueOperation(queueOperations, "SET_ALLOWS_PASSING")

    /** Whether the passing tick box is ticked: the player's answer, or else the profile's last answer. */
    fun passingTicked(machine: OnlineJoinMachine?, profile: OnlineJoinProfile?, choices: OnlineJoinChoices, queueOperations: List<String>?): Boolean {
        if (!passingAvailable(machine, profile, queueOperations)) return false
        if (!soloByDefault(machine, profile) && choices.preference != "SOLO") return false
        return choices.allowsPassingAnswer ?: (profile?.lastAllowsPassing == true)
    }

    fun canSubmit(machine: OnlineJoinMachine?, profile: OnlineJoinProfile?, choices: OnlineJoinChoices): Boolean =
        machine?.available == true &&
            (!needsPreference(machine, profile) || choices.preference == "SOLO" || choices.preference == "OPEN_TO_JOIN")

    /** 新登记预计等待 of the chosen machine; with the tick box on, the other machine's when earlier. */
    fun waitSummary(machine: OnlineJoinMachine?, options: List<OnlineJoinMachine>, choices: OnlineJoinChoices): String? {
        if (machine?.available != true) return null
        val paired = if (choices.queuesAtBoth) pairedMachine(machine, options) else null
        return WaitEstimateCopy.newRegistrationWaitTextWithPaired(
            machine.estimatedWaitMinutes,
            if (paired?.available == true) paired.estimatedWaitMinutes else null
        )
    }

    fun confirmSubtitle(machine: OnlineJoinMachine?): String {
        val machineName = machine?.name?.takeIf(String::isNotEmpty) ?: return ""
        return if (singlePlayerMachine(machine)) {
            "请确认玩家资料。完成后会以单人游玩加入 $machineName。"
        } else {
            "请确认玩家资料和本次游玩偏好。完成后会加入 $machineName。"
        }
    }

    /** The preference a machine starts with for [profile]. */
    fun initialPreference(machine: OnlineJoinMachine?, profile: OnlineJoinProfile?): String? = when {
        machine?.capacity == 1 -> "SOLO"
        profile?.defaultPreference == "ASK_EVERY_TIME" -> null
        else -> profile?.defaultPreference
    }

    private fun closesAt(context: OnlineJoinContext): Long? = QueueSnapshot.parseDate(context.businessHours.closesAt)

    fun likelyAfterClosing(machine: OnlineJoinMachine?, context: OnlineJoinContext, nowMillis: Long): Boolean =
        WaitEstimateCopy.waitExtendsPastClosing(machine?.estimatedWaitMinutes, closesAt(context), nowMillis)

    fun needsClosingWarning(machine: OnlineJoinMachine?, choices: OnlineJoinChoices, context: OnlineJoinContext, nowMillis: Long): Boolean =
        machine != null && machine.id !in choices.closingAcknowledgedMachineIds && likelyAfterClosing(machine, context, nowMillis)

    /** The closing warning for [machine]; other machines are offered only where they are not late as well. */
    fun closingWarningText(
        machine: OnlineJoinMachine,
        options: List<OnlineJoinMachine>,
        context: OnlineJoinContext,
        nowMillis: Long,
        zone: ZoneId = ZoneId.systemDefault()
    ): String = WaitEstimateCopy.closingWarningText(
        machine.name,
        machine.estimatedWaitMinutes,
        closesAt(context)?.let { PairedQueueCopy.clockTime(it, zone) },
        options.filter { it.available && it.id != machine.id && !likelyAfterClosing(it, context, nowMillis) }.map { it.name }
    )

    /** Where the registration the player already has stands, as the page names it. */
    fun existingRegistrationText(existing: JSONObject?, locations: List<RegistrationLocation>): String {
        if (existing == null) return ""
        val machineId = existing.either("machine_id", "machineId")?.let(::jsString)
        val position = existing.value("position")
        val positionIndex = existing.either("position_index", "positionIndex")
        val registrationId = existing.either("registration_id", "registrationId") as? String
        val location = registrationId?.takeIf(String::isNotEmpty)?.let { id ->
            locations.firstOrNull { it.registration.registrationId == id }
        }
        if (location != null && location.machine.id == machineId &&
            (location.kind == RegistrationPlace.PLAYING) == (position == "PLAYING")
        ) {
            return location.label
        }
        if (position == "PLAYING") return "游玩位置 $machineId"
        return "位置 $machineId${if (jsTruthy(positionIndex)) jsString(positionIndex) else ""}"
    }

    const val INVALIDATED = "登记确认信息已经失效，请重新查询玩家资料后再提交。"
    const val CONTEXT_CHANGED = "现场队列或机台配置已更新，请重新查询玩家资料后再提交。"
    const val MACHINE_CHANGED = "所选机台已经变化，请重新查询玩家资料后再提交。"
    const val MACHINE_UNAVAILABLE = "所选机台当前不能接收新的登记，请重新查询。"
    const val QQ_INVALID = "请输入 5 至 12 位数字的 QQ 号。"
    const val CHOOSE_AVAILABLE_MACHINE = "请选择当前可以接收新登记的机台。"
    const val PROFILE_INCOMPLETE = "服务器返回的玩家资料不完整，请在现场终端检查资料。"
    const val LOOKUP_FAILED = "暂时无法查询玩家资料，请稍后重试。"
    const val SUBMIT_FAILED = "线上登记暂时无法提交，请稍后重试。"
    const val LEGACY_FIELD_REFUSAL = "请求包含不支持的线上登记字段"

    /** The sentence when online registration is not open, with the page's ending. */
    fun notAvailableMessage(context: OnlineJoinContext): String =
        "${QueueSnapshot.onlineRegistrationSummary(context.state)}，请等待页面刷新后重试。"
}

enum class OnlineJoinAudience { SELF, OTHER }

enum class OnlineJoinStep { LOOKUP, SELF_LOADING, SELF_ERROR, CONFIRM, EXISTING, PENDING, SUCCESS, REJECTED, UNKNOWN }

data class OnlineJoinState(
    val audience: OnlineJoinAudience,
    val step: OnlineJoinStep,
    val lookup: OnlineJoinLookup? = null,
    val error: String = "",
    val resultDetail: String = "",
    val resultRegistrationId: String? = null,
    /** While a request or a reading gets no answer and is made again. */
    val confirming: Boolean = false,
    /** The request being followed, kept for 重新提交. */
    val commandId: String? = null
)

/** The requests of the online join (PlayerApi). */
interface OnlineJoinTransport {
    fun lookupOnlineProfile(qqNumber: String): JSONObject
    fun submitOnlineJoin(payload: JSONObject): JSONObject
    fun readOnlineCommand(commandId: String): JSONObject
}

/**
 * The online join for one player. Each call blocks; run it off the main thread. While the result
 * is pending the caller asks [pollCommand] every [COMMAND_POLL_INTERVAL_MS].
 */
class OnlineJoinFlow(
    private val transport: OnlineJoinTransport,
    private val waiter: DeliveryWaiter,
    audience: OnlineJoinAudience,
    private val newRequestId: () -> String = { UUID.randomUUID().toString() }
) {
    var state = OnlineJoinState(audience, if (audience == OnlineJoinAudience.SELF) OnlineJoinStep.SELF_LOADING else OnlineJoinStep.LOOKUP)
        private set
    private var pendingPayload: JSONObject? = null
    private var pollFailures = 0

    /** Looks up the profile of [qqText] (the own QQ number for SELF). [machineId] is the machine chosen so far. */
    fun lookUp(qqText: String, context: OnlineJoinContext): OnlineJoinState {
        if (!QueueSnapshot.onlineRegistrationAvailable(context.state)) {
            state = state.copy(error = OnlineJoinRules.notAvailableMessage(context))
            return state
        }
        val qqNumber = QueueSnapshot.normalizeQqNumber(qqText) ?: run {
            state = state.copy(error = OnlineJoinRules.QQ_INVALID)
            return state
        }
        val options = OnlineJoinRules.machineOptions(null, context)
        if (options.none { it.available }) {
            state = state.copy(error = OnlineJoinRules.CHOOSE_AVAILABLE_MACHINE)
            return state
        }
        state = state.copy(error = "")
        state = try {
            val lookup = OnlineJoinRules.readLookup(transport.lookupOnlineProfile(qqNumber), context)
                ?: throw PlayerApiException(OnlineJoinRules.PROFILE_INCOMPLETE)
            state.copy(
                step = if (lookup.existingRegistration != null) OnlineJoinStep.EXISTING else OnlineJoinStep.CONFIRM,
                lookup = lookup,
                commandId = null
            )
        } catch (error: Exception) {
            val step = if (state.audience == OnlineJoinAudience.SELF && state.step == OnlineJoinStep.SELF_LOADING) {
                OnlineJoinStep.SELF_ERROR
            } else {
                state.step
            }
            state.copy(step = step, error = messageOf(error) ?: OnlineJoinRules.LOOKUP_FAILED)
        }
        return state
    }

    /** An answer changed on the confirmation: a later submission is another request. */
    fun answersChanged() {
        state = state.copy(commandId = null, error = "")
    }

    /**
     * 完成并加入排队. Ask [OnlineJoinRules.needsClosingWarning] for the chosen machine first, and add
     * it to the acknowledged machines on 仍然继续.
     */
    fun submit(choices: OnlineJoinChoices, context: OnlineJoinContext): OnlineJoinState {
        if (!QueueSnapshot.onlineRegistrationAvailable(context.state)) {
            state = state.copy(error = OnlineJoinRules.notAvailableMessage(context))
            return state
        }
        val lookup = state.lookup
        val profile = lookup?.profile
        val options = OnlineJoinRules.machineOptions(lookup, context)
        val machine = options.firstOrNull { it.id == choices.machineId }
        if (profile == null || machine?.available != true) {
            state = state.copy(error = OnlineJoinRules.MACHINE_UNAVAILABLE)
            return state
        }
        if (lookup.queueId.isNullOrEmpty()) return invalidate(OnlineJoinRules.INVALIDATED)
        if (context.queueId != lookup.queueId || context.machineConfigurationRevision != lookup.machineConfigurationRevision) {
            return invalidate(OnlineJoinRules.CONTEXT_CHANGED)
        }
        val currentMachine = context.machines.firstOrNull { it.id == machine.id }
        if (currentMachine == null || currentMachine.stableId != machine.stableId) return invalidate(OnlineJoinRules.MACHINE_CHANGED)
        val preference = when {
            machine.capacity == 1 -> "SOLO"
            OnlineJoinRules.needsPreference(machine, profile) -> choices.preference
            else -> profile.defaultPreference
        }
        if (preference != "SOLO" && preference != "OPEN_TO_JOIN") {
            state = state.copy(error = ScanRegistrationRules.CHOOSE_PREFERENCE)
            return state
        }
        val requestId = state.commandId ?: newRequestId()
        state = state.copy(commandId = requestId)
        val payload = JSONObject()
            .put("request_id", requestId)
            .put("qq", profile.qqNumber)
            .put("machine_id", machine.id)
            .put("preference", preference)
            .put("expected_queue_id", lookup.queueId)
            .put("expected_machine_configuration_revision", lookup.machineConfigurationRevision)
            .put("expected_machine_stable_id", machine.stableId)
        // The tick box belongs to this registration alone, and is sent only where it was offered.
        if (OnlineJoinRules.pairedMachine(machine, options) != null) payload.put("also_queues_at_paired_machine", choices.queuesAtBoth)
        // Sent, ticked or not, wherever the box was offered.
        if (preference == "SOLO" && OnlineJoinRules.passingAvailable(machine, profile, context.queueOperations)) {
            payload.put("allows_passing", OnlineJoinRules.passingTicked(machine, profile, choices, context.queueOperations))
        }
        return deliver(requestId, payload)
    }

    /** 重新提交 when the result is unknown: the same request, with the same request_id. */
    fun resend(): OnlineJoinState {
        val payload = pendingPayload ?: return state
        val requestId = payload.optString("request_id")
        if (requestId != state.commandId) return state
        state = state.copy(step = OnlineJoinStep.PENDING)
        return deliver(requestId, payload, resending = true)
    }

    private fun send(payload: JSONObject): JSONObject {
        pendingPayload = payload
        return CommandDelivery.retryWhileConnectionLost(
            waiter,
            onConnectionLost = { state = state.copy(confirming = true, step = OnlineJoinStep.PENDING) }
        ) { transport.submitOnlineJoin(payload) }
    }

    private fun deliver(requestId: String, payload: JSONObject, resending: Boolean = false): OnlineJoinState {
        state = state.copy(confirming = resending, error = "")
        try {
            val command = try {
                send(payload)
            } catch (error: PlayerApiException) {
                if (error.status != 400 || error.message != OnlineJoinRules.LEGACY_FIELD_REFUSAL) throw error
                // An older server knows no expected_machine_stable_id.
                send(JSONObject(payload.toString()).apply { remove("expected_machine_stable_id") })
            }
            pollFailures = 0
            state = state.copy(
                confirming = false,
                commandId = command.string("command_id")?.takeIf(String::isNotEmpty) ?: requestId,
                step = OnlineJoinStep.PENDING
            )
            val status = command.string("status")
            if (status == "APPLIED" || status == "REJECTED") return pollCommand()
        } catch (error: Exception) {
            state = state.copy(confirming = false)
            if (CommandDelivery.isConnectionLost(error)) {
                // The registration may have been created.
                state = state.copy(step = OnlineJoinStep.UNKNOWN)
                return state
            }
            // The server answered and refused the request: the confirmation is shown again.
            if (state.step == OnlineJoinStep.PENDING || state.step == OnlineJoinStep.UNKNOWN) {
                state = state.copy(step = OnlineJoinStep.CONFIRM)
            }
            state = if ((error as? PlayerApiException)?.code == "QUEUE_CONTEXT_CHANGED") {
                invalidate(messageOf(error) ?: OnlineJoinRules.CONTEXT_CHANGED)
            } else {
                state.copy(error = messageOf(error) ?: OnlineJoinRules.SUBMIT_FAILED)
            }
        }
        return state
    }

    /** One reading of the command. A reading that gets no answer waits a little longer each time. */
    fun pollCommand(): OnlineJoinState {
        val commandId = state.commandId ?: return state
        try {
            val command = transport.readOnlineCommand(commandId)
            pollFailures = 0
            state = state.copy(confirming = false)
            when (command.string("status")) {
                "PENDING" -> Unit
                "APPLIED" -> state = state.copy(
                    step = OnlineJoinStep.SUCCESS,
                    resultDetail = command.string("result_detail")?.takeIf(String::isNotEmpty) ?: "线上登记已经加入等待顺序。",
                    resultRegistrationId = (command.either("result_registration_id", "resultRegistrationId") as? String)
                        ?.takeIf(String::isNotEmpty),
                    commandId = null
                )
                else -> state = state.copy(
                    step = OnlineJoinStep.REJECTED,
                    resultDetail = command.string("result_detail")?.takeIf(String::isNotEmpty) ?: "现场终端没有执行这次线上登记。",
                    resultRegistrationId = null,
                    commandId = null
                )
            }
        } catch (error: Exception) {
            if (!CommandDelivery.isConnectionLost(error)) return state
            pollFailures += 1
            state = state.copy(confirming = true)
            waiter.waitForConnection(CommandDelivery.retryDelay(pollFailures))
        }
        return state
    }

    private fun invalidate(message: String): OnlineJoinState {
        if (state.step != OnlineJoinStep.CONFIRM && state.step != OnlineJoinStep.EXISTING) return state
        state = state.copy(
            step = if (state.audience == OnlineJoinAudience.SELF) OnlineJoinStep.SELF_ERROR else OnlineJoinStep.LOOKUP,
            lookup = null,
            commandId = null,
            resultRegistrationId = null,
            error = message
        )
        return state
    }

    private fun messageOf(error: Exception): String? = when (error) {
        is PlayerApiException -> error.message?.takeIf(String::isNotEmpty)
        is ConnectionLostException -> CommandDelivery.CONNECTION_LOST_MESSAGE
        else -> null
    }

    companion object {
        const val COMMAND_POLL_INTERVAL_MS = 1_500L
    }
}
