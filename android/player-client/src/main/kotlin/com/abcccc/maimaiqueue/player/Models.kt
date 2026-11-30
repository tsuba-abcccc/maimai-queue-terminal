package com.abcccc.maimaiqueue.player

import org.json.JSONObject

/** 本次游玩偏好 of a registration, by its name in the server's JSON. */
enum class PlayPreference(val label: String) {
    SOLO("单人游玩"),
    OPEN_TO_JOIN("允许他人加入");

    companion object {
        fun fromWire(value: String?): PlayPreference? = entries.firstOrNull { it.name == value }
    }
}

enum class RegistrationPlace { PLAYING, WAITING }

/** The remote operations on a player's own registration, by their names in the server's JSON. */
enum class QueueOperation {
    DEFER_ONE_ROUND,
    CANCEL_DEFER_ONE_ROUND,
    SKIP_ONE_TURN,
    CANCEL_SKIP_ONE_TURN,
    TEMPORARILY_LEAVE,
    CANCEL_TEMPORARY_LEAVE,
    TRANSFER_MACHINE,
    CHANGE_PLAY_PREFERENCE,
    LEAVE_QUEUE,
    SET_PAIRED_MACHINE_QUEUEING,
    SET_ALLOWS_PASSING,
    CREATE_FIXED_PAIR,
    RENAME_REGISTRATION
}

/**
 * A player's own registration as the account interfaces report it
 * (GET /api/player-account/queue and /status). Field for field what the website reads.
 */
data class AccountRegistration(
    val registrationId: String,
    val displayId: String,
    val machineId: String,
    val machineStableId: String?,
    val machineName: String,
    /** False only when the server says so, as the website reads it. */
    val machineOperational: Boolean,
    val position: RegistrationPlace?,
    val positionIndex: Int?,
    val estimatedWaitMinutes: Int?,
    val estimatedWaitUncertain: Boolean,
    val estimatedWaitUpperMinutes: Int?,
    val estimatedWaitIsOwn: Boolean,
    val waitMinutesIfOnlineMissing: Int?,
    val allowsPassing: Boolean,
    val passingOver: List<String>,
    /** In the group that enters a playing position next; false from older terminals. */
    val nextGroup: Boolean,
    val preference: PlayPreference?,
    val fixedPair: Boolean,
    val fixedPairId: String?,
    val deferredOnce: Boolean,
    val skipsOneTurn: Boolean,
    val temporarilyAway: Boolean,
    val temporaryAwaySkippedTurns: Int,
    val deferOneRoundUsed: Boolean,
    val onlineRegistrationNotPlayed: Boolean,
    val onlineRegistrationPendingCheckIn: Boolean,
    val onlineRegistrationCheckedIn: Boolean,
    val alsoQueuesAtPairedMachine: Boolean,
    val skipsPairedMachineThisRound: Boolean,
    val pairedArrangementAnnounced: Boolean,
    val pairedArrangementNotBefore: Long?,
    val pairedMachineId: String?,
    val machineCapacity: Int,
    /** When the registration was created (milliseconds); null from older servers. */
    val createdAt: Long? = null,
    /** When its time to check in began; null from older servers. */
    val onlineCheckInStartedAt: Long? = null,
    /** How long that is, and how many turns it may miss. */
    val onlineCheckIn: OnlineCheckInRule = OnlineCheckInRule.BEFORE_1_1_0,
    /** In a playing position: since when the round runs. */
    val playingStartedAt: Long? = null,
    /** The nicknames of the other registrations of the same group. */
    val partnerDisplayIds: List<String> = emptyList()
) {
    /** The state as the command's expected_absence_status names it. */
    val absenceStatus: String
        get() = when {
            deferredOnce -> "DEFER_ONE_ROUND"
            skipsOneTurn -> "SKIP_ONE_TURN"
            temporarilyAway -> "TEMPORARILY_AWAY"
            else -> "NONE"
        }

    companion object {
        fun fromJson(source: JSONObject): AccountRegistration = AccountRegistration(
            registrationId = source.string("registration_id").orEmpty(),
            displayId = source.string("display_id").orEmpty(),
            machineId = source.string("machine_id").orEmpty(),
            machineStableId = source.string("machine_stable_id"),
            machineName = source.string("machine_name").orEmpty(),
            machineOperational = source.notFalse("machine_operational"),
            position = RegistrationPlace.entries.firstOrNull { it.name == source.string("position") },
            positionIndex = source.int("position_index"),
            estimatedWaitMinutes = source.int("estimated_wait_minutes"),
            estimatedWaitUncertain = source.flag("estimated_wait_uncertain"),
            estimatedWaitUpperMinutes = source.int("estimated_wait_upper_minutes"),
            estimatedWaitIsOwn = source.flag("estimated_wait_is_own"),
            waitMinutesIfOnlineMissing = source.int("wait_minutes_if_online_missing"),
            allowsPassing = source.flag("allows_passing"),
            passingOver = source.array("passing_over")?.strings().orEmpty(),
            nextGroup = source.flag("next_group"),
            preference = PlayPreference.fromWire(source.string("preference")),
            fixedPair = source.flag("fixed_pair"),
            fixedPairId = source.string("fixed_pair_id"),
            deferredOnce = source.flag("deferred_once"),
            skipsOneTurn = source.flag("skips_one_turn"),
            temporarilyAway = source.flag("temporarily_away"),
            temporaryAwaySkippedTurns = source.int("temporary_away_skipped_turns") ?: 0,
            deferOneRoundUsed = source.flag("defer_one_round_used"),
            onlineRegistrationNotPlayed = source.flag("online_registration_not_played"),
            onlineRegistrationPendingCheckIn = source.flag("online_registration_pending_check_in"),
            onlineRegistrationCheckedIn = source.flag("online_registration_checked_in"),
            alsoQueuesAtPairedMachine = source.flag("also_queues_at_paired_machine"),
            skipsPairedMachineThisRound = source.flag("skips_paired_machine_this_round"),
            pairedArrangementAnnounced = source.flag("paired_arrangement_announced"),
            pairedArrangementNotBefore = source.long("paired_arrangement_not_before"),
            pairedMachineId = source.string("paired_machine_id"),
            machineCapacity = source.int("machine_capacity") ?: 2,
            createdAt = source.long("created_at"),
            onlineCheckInStartedAt = source.long("online_check_in_started_at"),
            onlineCheckIn = OnlineCheckInRule.fromJson(source.obj("online_check_in")),
            playingStartedAt = source.long("playing_started_at"),
            partnerDisplayIds = source.array("partner_display_ids")?.strings().orEmpty()
        )
    }
}

/** A machine as the account and online-join interfaces list it (serialize_remote_machine). */
data class RemoteMachine(
    val id: String,
    val stableId: String?,
    val groupId: String?,
    val name: String,
    /** False only when the server says so. */
    val operational: Boolean,
    val registrationCount: Int,
    /** The wait of a registration that joins the tail; null when it cannot be estimated. */
    val estimatedWaitMinutes: Int?,
    val capacity: Int,
    /** False only when the server says so (stopped, or 20 registrations). */
    val available: Boolean,
    val unavailableReason: String?,
    val pairedMachineId: String?
) {
    companion object {
        fun fromJson(source: JSONObject): RemoteMachine = RemoteMachine(
            id = source.string("id").orEmpty(),
            stableId = source.string("stable_id"),
            groupId = source.string("group_id"),
            name = source.string("name").orEmpty(),
            operational = source.notFalse("operational"),
            registrationCount = source.int("registration_count") ?: 0,
            estimatedWaitMinutes = source.int("estimated_wait_minutes"),
            capacity = source.int("capacity") ?: 2,
            available = source.notFalse("available"),
            unavailableReason = source.string("unavailable_reason"),
            pairedMachineId = source.string("paired_machine_id")
        )
    }
}

/** The venue's rules that players' requests depend on; each is off only when the server says so. */
data class QueueRules(
    val allowDeferOneRound: Boolean = true,
    val allowTemporaryLeave: Boolean = true,
    val allowOnlineRegistration: Boolean = true
) {
    companion object {
        fun fromJson(source: JSONObject?): QueueRules = QueueRules(
            allowDeferOneRound = source?.notFalse("allow_defer_one_round") ?: true,
            allowTemporaryLeave = source?.notFalse("allow_temporary_leave") ?: true,
            allowOnlineRegistration = source?.notFalse("allow_online_registration") ?: true
        )
    }
}

/** The queue as the account interfaces describe it beside the player's registrations. */
data class AccountQueueContext(
    val queueId: String,
    val revision: Long,
    val machineConfigurationRevision: Int,
    val receivedAtMillis: Long,
    val terminalOnline: Boolean,
    val remoteActions: Boolean,
    val fixedPairPassingSupported: Boolean,
    val rules: QueueRules,
    val machines: List<RemoteMachine>
) {
    companion object {
        fun fromJson(source: JSONObject): AccountQueueContext = AccountQueueContext(
            queueId = source.string("queue_id").orEmpty(),
            revision = source.long("revision") ?: 0L,
            machineConfigurationRevision = source.int("machine_configuration_revision") ?: 1,
            receivedAtMillis = source.long("received_at") ?: 0L,
            terminalOnline = source.flag("terminal_online"),
            remoteActions = source.flag("remote_actions"),
            fixedPairPassingSupported = source.flag("fixed_pair_passing_supported"),
            rules = QueueRules.fromJson(source.obj("queue_rules")),
            machines = source.array("machines")?.objects().orEmpty().map(RemoteMachine::fromJson)
        )
    }
}

/** GET /api/player-account/queue: the queue context, or null before the terminal has synced. */
data class AccountQueue(
    val queue: AccountQueueContext?,
    val registrations: List<AccountRegistration>
) {
    companion object {
        fun fromJson(source: JSONObject): AccountQueue = AccountQueue(
            queue = source.obj("queue")?.let(AccountQueueContext::fromJson),
            registrations = source.array("registrations")?.objects().orEmpty()
                .map(AccountRegistration::fromJson)
        )
    }
}
