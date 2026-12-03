package com.abcccc.maimaiqueue.player

import org.json.JSONObject
import java.time.ZoneId
import java.util.UUID

// 使用移动设备登记 in the app (screens J1–J3 of the design): the terminal's QR code of step 2 of
// its join flow opens the same session the website's scan page opens
// (public-site/src/queue/MobileRegistrationFlow.vue), with the same steps, the same request and
// the same sentences. The app is always signed in, and the server then answers with the
// player's own profile only (plan S3), so the website's search, profile list and new profile do
// not appear. Ported by reading the page; ScanRegistrationTest holds the sentences.

/** The machine of a scan session, as the session names it. */
data class ScanSession(
    val machineId: String?,
    /** session.machine_name with its middle dots tidied, or 当前机台. */
    val machineName: String,
    val configuration: MachineConfiguration,
    val pairedMachineId: String?,
    val pairedMachineName: String?,
    val pairedQueueingAvailable: Boolean,
    /**
     * The code named no machine (the terminal's on-site code on its home page or step 1, S7):
     * 排队机台 is a choice on the phone (design J1-p2), sent as machine_id with the registration.
     */
    val machineChoice: Boolean = false
) {
    companion object {
        fun fromJson(source: JSONObject): ScanSession {
            val rawName = source.either("machine_name", "machineName")
            val pairedName = source.either("paired_machine_name", "pairedMachineName")
            return ScanSession(
                machineId = source.either("machine_id", "machineId") as? String,
                machineName = MachineConfigurations.formatMiddleDots(jsString(rawName ?: "当前机台")),
                configuration = MachineConfigurations.normalize(
                    source.either("machine_configuration", "machineConfiguration"),
                    MachineDefinition(
                        id = (source.either("machine_id", "machineId") as? String).orEmpty(),
                        name = (rawName as? String).orEmpty()
                    )
                ),
                pairedMachineId = source.either("paired_machine_id", "pairedMachineId") as? String,
                pairedMachineName = pairedName?.takeIf(::jsTruthy)?.let { MachineConfigurations.formatMiddleDots(jsString(it)) },
                pairedQueueingAvailable = source.flag("paired_machine_queueing_available"),
                machineChoice = (source.either("machine_id", "machineId") as? String).isNullOrEmpty()
            )
        }
    }
}

/** A profile as the scan session lists it (the website's normalizeProfile). */
data class ScanProfile(
    val profileId: String,
    val publicPlayerId: String?,
    val nickname: String,
    val gender: String,
    /** SOLO, OPEN_TO_JOIN or ASK_EVERY_TIME. */
    val defaultPreference: String?,
    val qqNumber: String?,
    val qqPresent: Boolean,
    val qqPublic: Boolean,
    val notifications: NotificationSettings,
    val setupComplete: Boolean,
    val pairedQueueExplanationShown: Boolean,
    val passingExplanationShown: Boolean,
    val lastAllowsPassing: Boolean,
    val revision: Int,
    /** The machine the profile joined last, by its letter (last_joined_machine_id); selected again. */
    val lastJoinedMachineId: String? = null
) {
    companion object {
        fun fromJson(source: JSONObject): ScanProfile? {
            val profileId = source.value("profile_id")?.takeIf(::jsTruthy) ?: return null
            val nickname = source.value("nickname")?.takeIf(::jsTruthy) ?: return null
            return ScanProfile(
                profileId = jsString(profileId),
                publicPlayerId = source.string("public_player_id")?.takeIf(String::isNotEmpty),
                nickname = jsString(nickname),
                gender = source.string("gender")?.takeIf(String::isNotEmpty) ?: "UNDISCLOSED",
                defaultPreference = source.string("default_preference"),
                qqNumber = source.string("qq_number")?.takeIf(String::isNotEmpty),
                qqPresent = source.flag("qq_present"),
                qqPublic = source.flag("qq_public"),
                notifications = NotificationSettings.fromJson(source),
                setupComplete = source.flag("setup_complete"),
                pairedQueueExplanationShown = source.flag("paired_machine_queueing_introduced"),
                passingExplanationShown = source.flag("passing_introduced"),
                lastAllowsPassing = source.flag("last_allows_passing"),
                revision = jsNumber(source.value("profile_revision")).let { if (it.isNaN() || it == 0.0) 1 else it.toInt() },
                lastJoinedMachineId = source.string("last_joined_machine_id")?.takeIf(String::isNotEmpty)
            )
        }
    }
}

/**
 * The four kinds of 排队通知 (docs/plans/notifications-plan-2026-11.md), with the names and lines
 * the terminal and the website show, in their order. [field] is the server's; [olderFields] are
 * the switches of servers up to 1.1.0 that say the same.
 */
enum class NotificationKind(val title: String, val line: String, val field: String, val olderFields: List<String>) {
    TURN("轮到游玩", "即将轮到、进入游玩位置和撤回至等待顺序。", "notify_turn", listOf("notify_playing_position")),
    CHECK_IN("线上登记签到", "签到时限将到，以及未签到时轮空和自动移除。", "notify_check_in", listOf("notify_online_check_in")),
    REGISTRATION(
        "登记变动",
        "未到场、移除、转至其他机台、延后的结果，以及现场对这份登记的其他更改。",
        "notify_registration",
        listOf("notify_queue_changes", "notify_absence")
    ),
    VENUE("机台和登记排队", "所在机台停止、恢复使用，以及登记排队关闭。", "notify_venue", listOf("notify_machine_status"));

    companion object {
        /** The kind the server names in a notice; null for one this app does not know. */
        fun fromWire(value: String?): NotificationKind? = entries.firstOrNull { it.name == value }
    }
}

/** The notification settings of a profile. */
data class NotificationSettings(
    val enabled: Boolean = true,
    val kinds: Set<NotificationKind> = NotificationKind.entries.toSet(),
    /** The server knows the four kinds; those up to 1.1.0 have five older switches instead. */
    val fourKinds: Boolean = true
) {
    /** Whether a reminder of [kind] is wanted. */
    fun wants(kind: NotificationKind): Boolean = enabled && kind in kinds

    fun with(kind: NotificationKind, on: Boolean): NotificationSettings = copy(kinds = if (on) kinds + kind else kinds - kind)

    fun putInto(target: JSONObject): JSONObject = target.put("notification_enabled", enabled).also {
        NotificationKind.entries.forEach { kind -> fieldsOf(kind).forEach { field -> target.put(field, kind in kinds) } }
    }

    /** The fields that set [kind] on the server these settings came from. */
    fun fieldsOf(kind: NotificationKind): List<String> = if (fourKinds) listOf(kind.field) else kind.olderFields

    companion object {
        fun fromJson(source: JSONObject): NotificationSettings {
            val enabled = source.notFalse("notification_enabled")
            if (source.has(NotificationKind.TURN.field)) {
                return NotificationSettings(enabled, NotificationKind.entries.filter { source.notFalse(it.field) }.toSet())
            }
            // A server up to 1.1.0, whose switches are read as the newer ones read them: all four
            // kinds where nobody ever changed them, otherwise as they were chosen.
            val queueChanges = source.notFalse("notify_queue_changes")
            val playingPosition = source.flag("notify_playing_position")
            val onlineCheckIn = source.notFalse("notify_online_check_in")
            val absence = source.notFalse("notify_absence")
            val machineStatus = source.flag("notify_machine_status")
            val unchanged = queueChanges && !playingPosition && onlineCheckIn && absence && !machineStatus
            val kinds = if (unchanged) NotificationKind.entries.toSet() else buildSet {
                if (playingPosition) add(NotificationKind.TURN)
                if (onlineCheckIn) add(NotificationKind.CHECK_IN)
                if (queueChanges || absence) add(NotificationKind.REGISTRATION)
                if (machineStatus) add(NotificationKind.VENUE)
            }
            return NotificationSettings(enabled, kinds, fourKinds = false)
        }
    }
}

/** A machine of the venue with the wait of a new registration, as the session lists it. */
data class ScanMachineEntry(
    val id: String?,
    val available: Boolean,
    val estimatedWaitMinutes: Int?,
    val name: String = "",
    val registrationCount: Int = 0,
    val unavailableReason: String? = null,
    val pairedMachineId: String? = null,
    /** The machine as listed, for its configuration when it is chosen on the phone. */
    val source: JSONObject? = null
)

/** What GET /api/queue-mobile/sessions/{token} answers. */
data class ScanSessionData(
    val session: ScanSession?,
    val queueOperations: List<String>?,
    val machines: List<ScanMachineEntry>,
    /** business_hours.closes_at in milliseconds while the business hours are on, or null. */
    val closesAtMillis: Long?,
    val profiles: List<ScanProfile>,
    /** The QQ Bot's number, for 排队通知's note (bot_qq). */
    val botQq: String? = null
) {
    companion object {
        fun fromJson(payload: JSONObject): ScanSessionData {
            val hours = payload.obj("business_hours")
            val closesAt = (if (hours?.flag("enabled") == true) hours.value("closes_at") else null) as? Number
            return ScanSessionData(
                session = payload.obj("session")?.let(ScanSession::fromJson),
                queueOperations = payload.obj("capabilities")?.array("queue_operations")?.strings(),
                machines = payload.array("machines")?.objects().orEmpty().map { machine ->
                    val minutes = machine.value("estimated_wait_minutes") as? Number
                    ScanMachineEntry(
                        id = machine.string("id"),
                        available = machine.flag("available"),
                        estimatedWaitMinutes = minutes?.toDouble()
                            ?.takeIf { it.isFinite() && it >= 0 }
                            ?.let { kotlin.math.truncate(it).toInt() },
                        name = machine.string("name").orEmpty(),
                        registrationCount = (machine.value("registration_count") as? Number)?.toInt() ?: 0,
                        unavailableReason = machine.string("unavailable_reason")?.takeIf(String::isNotEmpty),
                        pairedMachineId = machine.string("paired_machine_id")?.takeIf(String::isNotEmpty),
                        source = machine
                    )
                },
                closesAtMillis = closesAt?.toDouble()?.takeIf { it.isFinite() }?.toLong()
                    ?.let { if (it < 1_000_000_000_000L) it * 1000 else it },
                profiles = payload.array("profiles")?.objects().orEmpty().mapNotNull(ScanProfile::fromJson),
                botQq = payload.value("bot_qq")?.takeIf(::jsTruthy)?.let(::jsString)
            )
        }
    }
}

/** What the player chose on 确认加入排队. */
data class ScanChoices(
    /** SOLO or OPEN_TO_JOIN; null until chosen where the profile asks every time. */
    val selectedPreference: String?,
    val allowsPairedArrangement: Boolean = false,
    val allowsPassing: Boolean = false,
    val rememberPreference: Boolean = false
)

/** 补全资料 (J1-a), for a profile the terminal created without these. */
data class ScanCompletion(
    val qqNumber: String = "",
    /** TERMINAL_ONLY or PUBLIC_WEBSITE. */
    val qqVisibility: String = "TERMINAL_ONLY",
    val notifications: NotificationSettings = NotificationSettings()
)

/** The rules of 确认加入排队, as the scan page's computed values. */
object ScanRegistrationRules {
    fun singlePlayerMachine(session: ScanSession): Boolean = session.configuration.capacity == 1

    fun needsCurrentPreference(session: ScanSession, profile: ScanProfile): Boolean =
        !singlePlayerMachine(session) && profile.defaultPreference == "ASK_EVERY_TIME"

    /** Under the title 确认加入排队, in the terminal's two sentences. */
    fun confirmationSubtitle(session: ScanSession): String =
        if (singlePlayerMachine(session)) {
            "请确认玩家资料。完成后会以单人游玩加入 ${session.machineName}。"
        } else {
            "请确认玩家资料和本次游玩偏好。完成后会加入 ${session.machineName}。"
        }

    fun showsPairedTickBox(session: ScanSession): Boolean =
        session.pairedQueueingAvailable && !session.pairedMachineName.isNullOrEmpty()

    /** This registration's play preference, as it will be submitted. */
    fun effectivePreference(session: ScanSession, profile: ScanProfile, choices: ScanChoices): String? = when {
        singlePlayerMachine(session) -> "SOLO"
        needsCurrentPreference(session, profile) -> choices.selectedPreference
        else -> profile.defaultPreference
    }

    fun passingAvailable(session: ScanSession, queueOperations: List<String>?): Boolean =
        !singlePlayerMachine(session) && SoloPassCopy.terminalSupportsQueueOperation(queueOperations, "SET_ALLOWS_PASSING")

    fun showsPassingTickBox(data: ScanSessionData, session: ScanSession, profile: ScanProfile, choices: ScanChoices): Boolean =
        passingAvailable(session, data.queueOperations) && effectivePreference(session, profile, choices) == "SOLO"

    /** A profile that always plays alone gets the tick box on its own. */
    fun passingForSoloDefault(data: ScanSessionData, session: ScanSession, profile: ScanProfile, choices: ScanChoices): Boolean =
        showsPassingTickBox(data, session, profile, choices) && !needsCurrentPreference(session, profile)

    fun rememberOffered(data: ScanSessionData, session: ScanSession, profile: ScanProfile): Boolean =
        QueueActions.rememberPreferenceOffered(needsCurrentPreference(session, profile), data.queueOperations)

    private fun machineEntry(data: ScanSessionData, machineId: String?): ScanMachineEntry? =
        if (machineId.isNullOrEmpty()) null else data.machines.firstOrNull { it.id == machineId }

    /**
     * 新登记预计等待 of the session's machine. With the tick box for the two machines on, the other
     * machine's wait is shown when it is the earlier one, as the earliest.
     */
    fun newRegistrationWaitSummary(data: ScanSessionData, session: ScanSession, choices: ScanChoices): String? {
        val machine = machineEntry(data, session.machineId)
        if (machine?.available != true) return null
        val paired = if (showsPairedTickBox(session) && choices.allowsPairedArrangement) {
            machineEntry(data, session.pairedMachineId)
        } else {
            null
        }
        return WaitEstimateCopy.newRegistrationWaitTextWithPaired(
            machine.estimatedWaitMinutes,
            if (paired?.available == true) paired.estimatedWaitMinutes else null
        )
    }

    fun closingWarningSentence(data: ScanSessionData, session: ScanSession, zone: ZoneId = ZoneId.systemDefault()): String =
        WaitEstimateCopy.closingWarningText(
            session.machineName,
            machineEntry(data, session.machineId)?.estimatedWaitMinutes,
            data.closesAtMillis?.let { PairedQueueCopy.clockTime(it, zone) },
            emptyList()
        )

    /** Whether 可能无法在闭店前游玩 is asked before the registration is sent; 仍然继续 is not asked again. */
    fun needsClosingWarning(data: ScanSessionData, session: ScanSession, acknowledged: Boolean, nowMillis: Long): Boolean =
        !acknowledged && WaitEstimateCopy.waitExtendsPastClosing(
            machineEntry(data, session.machineId)?.estimatedWaitMinutes, data.closesAtMillis, nowMillis
        )

    /** The choices a profile starts with: the preference it plays by, and its last answer to passing. */
    fun initialChoices(session: ScanSession, profile: ScanProfile): ScanChoices = ScanChoices(
        selectedPreference = when {
            singlePlayerMachine(session) -> "SOLO"
            profile.defaultPreference == "ASK_EVERY_TIME" -> null
            else -> profile.defaultPreference
        },
        allowsPassing = profile.lastAllowsPassing
    )

    /** 补全资料 starts from the profile's own settings. */
    fun initialCompletion(profile: ScanProfile): ScanCompletion = ScanCompletion(
        qqVisibility = if (profile.qqPublic) "PUBLIC_WEBSITE" else "TERMINAL_ONLY",
        notifications = profile.notifications
    )

    private val QQ_NUMBER = Regex("^\\d{5,12}$")

    fun completionValid(profile: ScanProfile, completion: ScanCompletion): Boolean =
        profile.qqPresent || QQ_NUMBER.matches(jsTrim(completion.qqNumber))

    /** The request of 完成并加入排队, or null when the play preference is still to be chosen. */
    fun payload(
        requestId: String,
        data: ScanSessionData,
        session: ScanSession,
        profile: ScanProfile,
        choices: ScanChoices,
        completion: ScanCompletion?
    ): JSONObject? {
        val preference = effectivePreference(session, profile, choices)
        if (preference != "SOLO" && preference != "OPEN_TO_JOIN") return null
        val payload = JSONObject().put("request_id", requestId).put("preference", preference)
        // A code without a machine: the server takes the machine chosen on the phone (S7).
        if (session.machineChoice) payload.put("machine_id", session.machineId ?: return null)
        // Sent only when ticked: the terminal then stores the chosen preference as the default.
        if (rememberOffered(data, session, profile) && choices.rememberPreference) payload.put("remember_preference", true)
        // The tick box belongs to this registration alone, and is sent only where it was offered.
        if (showsPairedTickBox(session)) payload.put("also_queues_at_paired_machine", choices.allowsPairedArrangement)
        // Sent, ticked or not, wherever the box was offered; the profile remembers the answer.
        if (passingAvailable(session, data.queueOperations) && preference == "SOLO") {
            payload.put("allows_passing", choices.allowsPassing)
        }
        payload.put("profile_id", profile.profileId)
        payload.put("expected_profile_revision", profile.revision)
        if (completion != null) {
            val profileCompletion = completion.notifications.putInto(JSONObject().put("qq_visibility", completion.qqVisibility))
            if (!profile.qqPresent) profileCompletion.put("qq_number", jsTrim(completion.qqNumber))
            payload.put("profile_completion", profileCompletion)
        }
        return payload
    }

    /**
     * The session with [machineId] as its machine, chosen on the phone (design J1-p2; the
     * website's applyChosenMachine). Null when that machine cannot be joined now.
     */
    fun sessionWithMachine(data: ScanSessionData, session: ScanSession, machineId: String): ScanSession? {
        val machine = data.machines.firstOrNull { it.id == machineId && it.available } ?: return null
        val paired = machine.pairedMachineId?.let { id -> data.machines.firstOrNull { it.id == id } }
        return session.copy(
            machineId = machineId,
            machineName = MachineConfigurations.formatMiddleDots(machine.name.ifEmpty { machineId }),
            configuration = MachineConfigurations.normalize(machine.source, MachineDefinition(id = machineId, name = machine.name)),
            pairedMachineId = paired?.id,
            pairedMachineName = paired?.let { MachineConfigurations.formatMiddleDots(it.name.ifEmpty { it.id.orEmpty() }) }
        )
    }

    /**
     * The machine a code without one starts with, and why (join-flow-redesign-2026-12, as the
     * terminal's confirm page and the website): the one the profile joined last, else the shortest
     * new wait; never one that cannot be joined or may end after closing time. Null when no
     * machine can be selected so: the player then chooses one.
     */
    fun preselectedMachine(data: ScanSessionData, profile: ScanProfile?, nowMillis: Long): Pair<String, String>? {
        val candidates = data.machines.filter { machine ->
            machine.available && !machine.id.isNullOrEmpty() &&
                !WaitEstimateCopy.waitExtendsPastClosing(machine.estimatedWaitMinutes, data.closesAtMillis, nowMillis)
        }
        candidates.firstOrNull { it.id == profile?.lastJoinedMachineId }?.let { return it.id!! to LAST_JOINED_CAPTION }
        val shortest = candidates.minByOrNull { it.estimatedWaitMinutes ?: Int.MAX_VALUE } ?: return null
        return shortest.id!! to if (profile != null && profile.lastJoinedMachineId == null) NO_RECORD_CAPTION else SHORTEST_CAPTION
    }

    const val LAST_JOINED_CAPTION = "已选择上次加入的机台"
    const val NO_RECORD_CAPTION = "没有上次加入的记录，已选择新登记预计等待最短的机台"
    const val SHORTEST_CAPTION = "已选择新登记预计等待最短的机台"
    const val CHOSEN_CAPTION = "已改选"

    /** The line under a machine's name in the choice (the website's machineChoices). */
    fun machineChoiceDescription(machine: ScanMachineEntry): String = when {
        !machine.available -> machine.unavailableReason ?: "当前不可加入"
        machine.registrationCount == 0 -> "当前没有登记，可以直接开始。"
        else -> "${machine.registrationCount} 份登记"
    }

    /** 新登记预计等待 of a machine in the choice; empty where it is not shown. */
    fun machineChoiceWait(machine: ScanMachineEntry): String =
        if (machine.available && machine.estimatedWaitMinutes != null) {
            WaitEstimateCopy.newRegistrationWaitText(machine.estimatedWaitMinutes)
        } else {
            ""
        }

    const val CHOOSE_PREFERENCE = "请选择本次游玩偏好。"
}

/** Where the scan flow stands, as the scan page's steps. */
enum class ScanStep { LOADING, CONFIRM, COMPLETE, SUBMITTING, PENDING, SUCCESS, REJECTED, ERROR, SUBMIT_ERROR, RESULT_ERROR }

data class ScanState(
    val step: ScanStep,
    /** The sentence of a result (PENDING, SUCCESS, REJECTED, SUBMIT_ERROR, RESULT_ERROR). */
    val resultDetail: String = "",
    /** The sentence of a problem shown on CONFIRM, COMPLETE or ERROR. */
    val errorDetail: String = "",
    /** While a request or a reading gets no answer and is made again (正在确认提交结果). */
    val confirming: Boolean = false,
    val data: ScanSessionData? = null,
    val profile: ScanProfile? = null,
    /** The server no longer accepts the app's sign-in (401): the player is to sign in first (C2-c). */
    val signInNeeded: Boolean = false,
    /** Why 排队机台 selected its machine, for a code without one (已选择上次加入的机台). */
    val machineCaption: String = ""
)

/** The requests of a scan session (PlayerApi). */
interface ScanTransport {
    fun readScanResult(token: String): JSONObject
    fun readScanSession(token: String): JSONObject
    fun submitScan(token: String, payload: JSONObject): JSONObject
}

/**
 * The scan flow for one QR code. Each call blocks; run it off the main thread. While a result
 * is pending the caller asks [pollResult] every [RESULT_POLL_INTERVAL_MS], as the page does.
 */
class ScanRegistrationFlow(
    private val transport: ScanTransport,
    private val token: String,
    private val waiter: DeliveryWaiter,
    private val newRequestId: () -> String = { UUID.randomUUID().toString() },
    private val onConfirming: () -> Unit = {},
    private val clock: () -> Long = System::currentTimeMillis
) {
    var state: ScanState = ScanState(ScanStep.LOADING)
        private set
    private val requestId = newRequestId()
    private var submittedPayload: JSONObject? = null

    /**
     * Opens the session: an ended one shows its result; an open one goes to the player's own
     * profile. [justOpened]: the server opened it a moment ago (the on-site code), so whether it
     * has ended is not asked first; reading it says so where it has.
     */
    fun open(justOpened: Boolean = false): ScanState {
        state = ScanState(ScanStep.LOADING)
        state = try {
            if (!justOpened) {
                val result = transport.readScanResult(token)
                if (result.string("status") != "OPEN") return applyResult(result)
            }
            val read = ScanSessionData.fromJson(transport.readScanSession(token))
            val profile = read.profiles.firstOrNull()
            val (data, caption) = read.withMachinePreselected(profile)
            when {
                data.session == null -> ScanState(ScanStep.ERROR, errorDetail = SESSION_UNREADABLE)
                profile == null -> ScanState(ScanStep.ERROR, errorDetail = OWN_PROFILE_MISSING, data = data)
                profile.setupComplete -> ScanState(ScanStep.CONFIRM, data = data, profile = profile, machineCaption = caption)
                else -> ScanState(ScanStep.COMPLETE, data = data, profile = profile, machineCaption = caption)
            }
        } catch (error: Exception) {
            if ((error as? PlayerApiException)?.status == 401) {
                ScanState(ScanStep.ERROR, errorDetail = messageOf(error) ?: SESSION_UNREADABLE, signInNeeded = true)
            } else if (isTemporary(error)) {
                ScanState(ScanStep.ERROR, errorDetail = messageOf(error) ?: "无法打开这次移动设备登记。")
            } else {
                ScanState(ScanStep.REJECTED, resultDetail = messageOf(error) ?: "这次移动设备登记已经结束。")
            }
        }
        return state
    }

    /** A machine chosen in 排队机台 of a code without one (design J1-p2). */
    fun chooseMachine(machineId: String): ScanState {
        val data = state.data ?: return state
        val session = data.session?.takeIf { it.machineChoice } ?: return state
        if (session.machineId == machineId) return state
        val chosen = ScanRegistrationRules.sessionWithMachine(data, session, machineId) ?: return state
        state = state.copy(
            data = data.copy(session = chosen),
            errorDetail = "",
            machineCaption = ScanRegistrationRules.CHOSEN_CAPTION
        )
        return state
    }

    // A code without a machine starts with the machine the terminal would select
    // (ScanRegistrationRules.preselectedMachine), or with none.
    private fun ScanSessionData.withMachinePreselected(profile: ScanProfile?): Pair<ScanSessionData, String> {
        val session = session?.takeIf { it.machineChoice && it.machineId.isNullOrEmpty() } ?: return this to ""
        val (machineId, caption) = ScanRegistrationRules.preselectedMachine(this, profile, clock()) ?: return this to ""
        val chosen = ScanRegistrationRules.sessionWithMachine(this, session, machineId) ?: return this to ""
        return copy(session = chosen) to caption
    }

    /** 补全资料 done: on to 确认加入排队. */
    fun continueCompletion(completion: ScanCompletion): ScanState {
        val profile = state.profile ?: return state
        if (!ScanRegistrationRules.completionValid(profile, completion)) return state
        state = state.copy(step = ScanStep.CONFIRM, errorDetail = "")
        return state
    }

    /** 完成并加入排队. Ask [ScanRegistrationRules.needsClosingWarning] first. */
    fun submit(choices: ScanChoices, completion: ScanCompletion?): ScanState {
        val data = state.data ?: return state
        val session = data.session ?: return state
        val profile = state.profile ?: return state
        // 完成并加入排队 stays off until a machine is chosen; nothing to send without one.
        if (session.machineChoice && session.machineId.isNullOrEmpty()) return state
        val payload = ScanRegistrationRules.payload(requestId, data, session, profile, choices, completion)
            ?: return state.copy(errorDetail = ScanRegistrationRules.CHOOSE_PREFERENCE).also { state = it }
        return send(payload, completion != null)
    }

    /** 重新提交 when the result is unknown: the same request, with the same request_id. */
    fun resend(): ScanState = submittedPayload?.let { send(it, it.has("profile_completion"), resending = true) } ?: state

    private fun send(payload: JSONObject, completing: Boolean, resending: Boolean = false): ScanState {
        submittedPayload = payload
        state = state.copy(step = ScanStep.SUBMITTING, confirming = resending, errorDetail = "")
        state = try {
            val result = CommandDelivery.retryWhileConnectionLost(waiter, onConnectionLost = { markConfirming() }) {
                transport.submitScan(token, payload)
            }
            state = state.copy(confirming = false)
            return applyResult(result)
        } catch (error: Exception) {
            val code = (error as? PlayerApiException)?.code
            val base = state.copy(confirming = false)
            when {
                code in PROFILE_FORM_ERROR_CODES && completing ->
                    base.copy(step = ScanStep.COMPLETE, errorDetail = messageOf(error).orEmpty())
                code == "PLAYER_ALREADY_REGISTERED" || code == "PLAYER_OPERATION_PENDING" ->
                    base.copy(step = ScanStep.CONFIRM, errorDetail = messageOf(error).orEmpty())
                CommandDelivery.isConnectionLost(error) ->
                    base.copy(step = ScanStep.SUBMIT_ERROR, resultDetail = "暂时无法确认登记是否已经提交。")
                isTemporary(error) ->
                    base.copy(step = ScanStep.SUBMIT_ERROR, resultDetail = messageOf(error) ?: "暂时无法确认登记是否已经提交。")
                else -> base.copy(step = ScanStep.ERROR, errorDetail = messageOf(error) ?: "这次登记未能提交，请重新核对资料。")
            }
        }
        return state
    }

    /** One reading of a pending result. */
    fun pollResult(): ScanState {
        state = try {
            val result = CommandDelivery.retryWhileConnectionLost(waiter, onConnectionLost = { markConfirming() }) {
                transport.readScanResult(token)
            }
            state = state.copy(confirming = false)
            return applyResult(result)
        } catch (error: Exception) {
            if (isTemporary(error)) {
                state.copy(step = ScanStep.RESULT_ERROR, confirming = false, resultDetail = messageOf(error) ?: "暂时无法读取终端处理结果。")
            } else {
                state.copy(step = ScanStep.REJECTED, confirming = false, resultDetail = messageOf(error) ?: "这次移动设备登记已经结束。")
            }
        }
        return state
    }

    /** 重新读取处理结果. */
    fun retryResult(): ScanState {
        state = state.copy(step = ScanStep.PENDING, resultDetail = "正在重新读取现场终端的处理结果。")
        return pollResult()
    }

    private fun markConfirming() {
        state = state.copy(confirming = true)
        onConfirming()
    }

    private fun applyResult(result: JSONObject): ScanState {
        val detail = result.string("result_detail")?.takeIf(String::isNotEmpty)
        state = when (result.string("status")) {
            "PENDING", "CLAIMED" -> state.copy(step = ScanStep.PENDING, resultDetail = "正在等待现场终端确认。")
            "APPLIED" -> state.copy(step = ScanStep.SUCCESS, resultDetail = detail ?: "已通过移动设备加入排队。")
            "REJECTED", "TIMED_OUT", "UNAVAILABLE" ->
                state.copy(step = ScanStep.REJECTED, resultDetail = detail ?: "现场终端没有执行这次登记。")
            else -> state.copy(step = ScanStep.ERROR, errorDetail = "这次移动设备登记的状态无法识别，请在终端重新打开。")
        }
        return state
    }

    private fun isTemporary(error: Exception): Boolean {
        val status = (error as? PlayerApiException)?.status
        return status == null || status >= 500
    }

    private fun messageOf(error: Exception): String? = when (error) {
        is PlayerApiException -> error.message?.takeIf(String::isNotEmpty)
        is ConnectionLostException -> CommandDelivery.CONNECTION_LOST_MESSAGE
        else -> null
    }

    companion object {
        const val RESULT_POLL_INTERVAL_MS = 1_500L
        const val REQUEST_FALLBACK = "请求暂时无法完成。"
        const val SESSION_UNREADABLE = "无法打开这次移动设备登记。"

        /** New in the app (copy table 二之三): the website lets the player choose a profile instead. */
        const val OWN_PROFILE_MISSING = "当前登录的玩家资料暂未出现在当前机厅的玩家资料库中，请重新登录后再试。"

        private val PROFILE_FORM_ERROR_CODES = setOf(
            "QQ_ALREADY_USED", "NICKNAME_ALREADY_USED", "NICKNAME_IN_QUEUE", "PROFILE_SETTINGS_INVALID"
        )
    }
}
