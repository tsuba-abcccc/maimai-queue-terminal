package com.abcccc.maimaiqueue.player

// The public queue (GET /api/queue-status) as the website's queue page holds it after reading a
// snapshot: field for field the objects of public-site/src/queue/queueSnapshot.js, under the same
// names. QueueSnapshot reads them; QueuePageParityTest compares them with the website's.

/** A machine before its snapshot is read: its letter and default name, then its place. */
data class MachineDefinition(
    val id: String,
    val name: String,
    val stableId: String? = null,
    val groupId: String? = null
)

/** The registration a position is expected to play with (common_play_preview). */
data class CommonPlayPreview(val registrationId: String?, val displayId: String)

/** A registration of the public queue. Times are as the snapshot gives them (milliseconds). */
data class QueueRegistration(
    val displayId: String,
    val registrationId: String?,
    /** SOLO or OPEN_TO_JOIN, upper case as the snapshot names it. */
    val preference: String,
    val deferredOnce: Boolean = false,
    val skipsOneTurn: Boolean = false,
    val temporarilyAway: Boolean = false,
    val temporaryAwaySkippedTurns: Int = 0,
    val fixedPair: Boolean = false,
    val fixedPairId: String? = null,
    val noShowCount: Int = 0,
    val lastNoShowActionWasDefer: Boolean = false,
    val onlineRegistrationPendingCheckIn: Boolean = false,
    val onlineRegistrationCheckedIn: Boolean = false,
    val alsoQueuesAtPairedMachine: Boolean = false,
    val skipsPairedMachineThisRound: Boolean = false,
    val pairedArrangementAnnounced: Boolean = false,
    val pairedArrangementNotBefore: Long? = null,
    /** PLAYER_PROFILE or TEMPORARY. */
    val registrationType: String = "TEMPORARY",
    val qqNumber: String? = null,
    val createdAt: Long? = null,
    val onlineCheckInStartedAt: Long? = null,
    val lastPlayedAt: Long? = null,
    val waitMinutesIfOnlineMissing: Int? = null,
    val ownEstimatedWaitMinutes: Int? = null,
    val ownEstimatedWaitUncertain: Boolean = false,
    val ownEstimatedWaitUpperMinutes: Int? = null,
    val estimatedWaitHereMinutes: Int? = null,
    val estimatedWaitHereUncertain: Boolean = false,
    val allowsPassing: Boolean = false,
    val passingOver: List<String> = emptyList(),
    /** Set only on a preview at the other machine of a pair: the machine it is registered at. */
    val homeMachineId: String? = null
)

/** A waiting position. [pairedPreviews] is set only where the machine shows the other one's. */
data class QueuePosition(
    val registrations: List<QueueRegistration>,
    val pairedPreviews: List<QueueRegistration>? = null,
    val fixedPair: Boolean,
    val estimatedWaitMinutes: Int?,
    val estimatedWaitUncertain: Boolean,
    val estimatedWaitUpperMinutes: Int?,
    val capacity: Int,
    val positionId: String?,
    val commonPlayPreview: CommonPlayPreview?,
    val index: Int
)

data class QueueMachine(
    val id: String,
    val name: String,
    val stableId: String?,
    val groupId: String?,
    val remark: String,
    val configuration: MachineConfiguration,
    val capacity: Int,
    /** False for a machine the terminal has not sent. */
    val synced: Boolean,
    val operational: Boolean,
    val stopReason: String?,
    val stopReasonDetail: String?,
    val playingStartedAt: Long?,
    val playing: List<QueueRegistration>,
    val waitingPositions: List<QueuePosition>,
    val registrationCount: Int,
    val pairedMachineId: String?,
    /** 新登记预计等待 as the terminal sends it (new_registration_estimated_wait_minutes); null without. */
    val newRegistrationWaitMinutes: Long? = null,
    /** The machine's own grouping, kept where [waitingPositions] includes the other machine's previews. */
    val ownWaitingPositions: List<QueuePosition>? = null,
    /** paired_waiting_positions as sent; only read while the snapshot is read. */
    internal val pairedWaitingSource: Any? = null
)

data class MachineGroup(val id: String, val name: String)

data class MachineLayout(
    val definitions: List<MachineDefinition>,
    val groups: List<MachineGroup>,
    val defaultGroupId: String
)

data class BusinessHours(
    val enabled: Boolean = false,
    val outside: Boolean = false,
    val closingSoon: Boolean = false,
    val closingGrace: Boolean = false,
    val closesAt: Long? = null,
    val registrationClosesAt: Long? = null
)

data class QueueVenue(val name: String, val code: String)

/** What the terminal can do, as the snapshot's capabilities say. */
data class SnapshotCapabilities(
    val onlineRegistration: Boolean = false,
    /** null where an older terminal names none. */
    val queueOperations: List<String>? = null
)

/** The fields of a snapshot beside its machines. */
data class SnapshotFields(
    val queueId: String?,
    val machineConfigurationRevision: Int,
    /** False only when the snapshot says so. */
    val registrationOpen: Boolean,
    val businessHours: BusinessHours,
    /** The terminal reports itself offline (terminal.online is false). */
    val terminalReportsOffline: Boolean,
    val venue: QueueVenue?,
    val capabilities: SnapshotCapabilities,
    val testData: Boolean,
    /** When the server received the snapshot; null when the time cannot be read. */
    val capturedAt: Long?,
    val onlineCheckIn: OnlineCheckInRule = OnlineCheckInRule.BEFORE_1_1_0
)

/** A snapshot as read: its fields, its machine groups and its machines. */
data class QueueSnapshotData(
    val fields: SnapshotFields,
    val layout: MachineLayout,
    val machines: List<QueueMachine>
)

data class WaitEstimate(val minutes: Int?, val uncertain: Boolean, val upper: Int?)

/** Where a registration is: in a playing position or a waiting one, as the page names it. */
data class RegistrationLocation(
    val registration: QueueRegistration,
    val machine: QueueMachine,
    val kind: RegistrationPlace,
    val label: String,
    /** 0 in a playing position. */
    val estimate: Int?,
    val estimateUncertain: Boolean,
    val estimateUpper: Int?,
    /** The registrations of the same position (playing or waiting), this one included. */
    val registrations: List<QueueRegistration>,
    val commonPlayPreview: CommonPlayPreview?
)

/** Where the page shows one of the account's registrations. */
data class PagePlace(
    val machineId: String,
    val playing: Boolean,
    val label: String,
    val estimate: Int?,
    val estimateUncertain: Boolean,
    val estimateUpper: Int?,
    val previewPosition: String?,
    val fixedPartnerName: String?,
    val checkInRestarted: Boolean
)

data class SelfResolution(val location: RegistrationLocation?, val ambiguous: Boolean)

/** A notice above the queue (连接暂时中断, 不在营业时间, …) and its colour. */
data class Availability(val label: String, val tone: String)

data class VenueHeading(val name: String, val code: String?)

/** An entry of the venue's log (GET /api/queue-logs) or of the account's events. */
data class LogEvent(
    val cursor: Long?,
    val eventId: String?,
    val occurredAt: Long?,
    val machineId: String?,
    val machineStableId: String?,
    val machineName: String?,
    val type: String,
    val title: String,
    val detail: String,
    val operationSource: String,
    val registrationIds: List<String>
)

/** What the page holds besides the machines, for the notices about the snapshot. */
data class QueuePageState(
    val hasSnapshot: Boolean,
    val loading: Boolean,
    val loadError: Boolean,
    val snapshotStale: Boolean,
    val terminalOnline: Boolean,
    val capabilities: SnapshotCapabilities,
    val businessHours: BusinessHours,
    val closingGrace: Boolean,
    val outsideBusinessHours: Boolean,
    val registrationOpen: Boolean,
    val machines: List<QueueMachine>,
    val onlineCheckIn: OnlineCheckInRule = OnlineCheckInRule.BEFORE_1_1_0
)

/** How fresh the snapshot is, for the estimates. */
data class EstimateState(val snapshotStale: Boolean, val terminalOnline: Boolean)

/** A registration the browser marked as the player's own (the website without an account). */
data class SelfIdentity(val queueId: String?, val displayId: String?)

/** What the three texts of 我的排队 read. */
data class SelfState(
    val location: RegistrationLocation?,
    /** The account's identity or the browser's mark; null when there is neither. */
    val identity: SelfIdentity?,
    /** The browser's mark; null for an account. */
    val markedSelf: SelfIdentity?,
    val terminalOnline: Boolean,
    val snapshotStale: Boolean,
    val ambiguous: Boolean,
    val accountSessionActive: Boolean,
    val queueId: String?,
    val lastEvent: LogEvent?,
    val partnerText: String?,
    val onlineCheckIn: OnlineCheckInRule = OnlineCheckInRule.BEFORE_1_1_0
)
