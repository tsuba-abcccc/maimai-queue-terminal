package com.abcccc.maimaiqueue

import android.content.Context
import android.util.Log
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Job
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.Dispatchers
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.ConnectException
import java.net.SocketException
import java.net.SocketTimeoutException
import java.net.UnknownHostException
import java.net.URL
import java.security.MessageDigest
import java.util.Locale
import java.util.UUID
import javax.net.ssl.SSLException

enum class QueueCloudSyncPhase {
    DISABLED,
    NOT_CONFIGURED,
    CONFIGURED,
    SYNCING,
    SYNCED,
    WAITING_TO_RETRY
}

data class QueueCloudSyncStatus(
    val phase: QueueCloudSyncPhase,
    val lastSuccessfulAtMillis: Long? = null,
    val retryStartedAtMillis: Long? = null,
    val lastErrorAtMillis: Long? = null,
    val retryDetail: String? = null,
    val syncMode: QueueSyncMode = QueueSyncMode.UNSPECIFIED
)

internal fun combinedQueueCloudSyncStatus(
    publicStatus: QueueCloudSyncStatus,
    privateFailureDetail: String?,
    privateFailureRetryStartedAtMillis: Long? = null,
    privateFailureLastErrorAtMillis: Long? = privateFailureRetryStartedAtMillis
): QueueCloudSyncStatus {
    val privateDetail = privateFailureDetail?.trim()?.takeIf { it.isNotEmpty() }
    val combinedLastErrorAtMillis = listOfNotNull(
        publicStatus.lastErrorAtMillis,
        privateFailureLastErrorAtMillis
    ).maxOrNull()
    if (privateDetail == null) {
        return publicStatus.copy(lastErrorAtMillis = combinedLastErrorAtMillis)
    }
    if (publicStatus.phase == QueueCloudSyncPhase.DISABLED ||
        publicStatus.phase == QueueCloudSyncPhase.NOT_CONFIGURED
    ) {
        return publicStatus.copy(lastErrorAtMillis = combinedLastErrorAtMillis)
    }
    val combinedDetail = listOfNotNull(
        publicStatus.retryDetail?.takeIf {
            publicStatus.phase == QueueCloudSyncPhase.WAITING_TO_RETRY
        },
        "资料与命令同步：$privateDetail"
    ).distinct().joinToString("；")
    return publicStatus.copy(
        phase = QueueCloudSyncPhase.WAITING_TO_RETRY,
        retryStartedAtMillis = listOfNotNull(
            publicStatus.retryStartedAtMillis,
            privateFailureRetryStartedAtMillis
        ).minOrNull(),
        lastErrorAtMillis = combinedLastErrorAtMillis,
        retryDetail = combinedDetail
    )
}

internal sealed interface QueuePublishResult {
    data object Success : QueuePublishResult
    data class Failure(val detail: String) : QueuePublishResult
}

internal sealed interface RemoteTerminalCommand {
    val commandId: String
}

internal data class PlayerProfileUpdateCommand(
    override val commandId: String,
    val profileId: String,
    val qqNumber: String,
    val source: RemoteQueueOperationSource = RemoteQueueOperationSource.QQ_BOT,
    val expectedUpdatedAtMillis: Long,
    val nickname: String,
    val gender: PlayerGender,
    val defaultPreference: ProfilePlayPreference,
    val qqVisibility: QqVisibility = QqVisibility.TERMINAL_ONLY,
    val notificationPreferences: QueueNotificationPreferences =
        QueueNotificationPreferences(),
    val terminalEditingAllowed: Boolean? = null,
    val visitedVenuesPublic: Boolean? = null,
    val setupVersion: Int = 0,
    val expectedRevision: Long = 1L
) : RemoteTerminalCommand

internal data class PlayerProfileDeleteCommand(
    override val commandId: String,
    val profileId: String,
    val expectedUpdatedAtMillis: Long,
    val expectedRevision: Long,
    val reason: String?
) : RemoteTerminalCommand

internal data class TerminalPolicyUpdateCommand(
    override val commandId: String,
    val createdAtMillis: Long,
    val queueId: String,
    val expectedPolicyRevision: Long,
    val nextPolicyRevision: Long,
    val managementAppBound: Boolean,
    val allowOnlineRegistration: Boolean,
    val allowDeferOneRound: Boolean,
    val allowTemporaryLeave: Boolean,
    val oneBotSyncEnabled: Boolean,
    val reason: String?
) : RemoteTerminalCommand

internal data class RegistrationAvailabilityCommand(
    override val commandId: String,
    val createdAtMillis: Long,
    val queueId: String,
    val expectedQueueRevision: Long,
    val expectedPolicyRevision: Long? = null,
    val expectedMachineConfigurationRevision: Long,
    val expectedRegistrationOpen: Boolean,
    val registrationOpen: Boolean,
    val expectedRegistrationIds: Set<String>,
    val reason: String?
) : RemoteTerminalCommand

internal data class TerminalSettingsUpdateCommand(
    override val commandId: String,
    val createdAtMillis: Long,
    val queueId: String,
    val expectedSettingsRevision: Long,
    val nextSettingsRevision: Long,
    val expectedPolicyRevision: Long,
    val expectedMachineConfigurationRevision: Long,
    val expectedRegistrationOpen: Boolean,
    val showCommonPlayPreview: Boolean,
    val businessHours: BusinessHoursSettings,
    val configuredMachineCount: Int,
    val machineConfigurations: Map<MachineId, MachineConfiguration>,
    val machineStableIds: Map<MachineId, String>,
    val machineGroupAssignments: Map<MachineId, String>,
    val machineGroups: List<MachineGroupConfiguration>,
    val defaultMachineGroupId: String,
    val reason: String?,
    /**
     * The setting for queueing at two machines; null when the command does not mention it, in
     * which case the terminal keeps its own.
     */
    val pairedMachineQueue: PairedMachineQueueConfiguration? = null
) : RemoteTerminalCommand

/** Whether registrations may queue at two machines, and the pairs, by machine stable id. */
internal data class PairedMachineQueueConfiguration(
    val enabled: Boolean,
    val pairs: List<Pair<String, String>>
) {
    /** The pairs without regard to the order of pairs or of the machines in one. */
    val unorderedPairs: Set<Set<String>>
        get() = pairs.mapTo(mutableSetOf()) { setOf(it.first, it.second) }
}

/** Why the command cannot be applied to the terminal's current state; null when it can. */
internal fun TerminalSettingsUpdateCommand.rejectionDetail(
    currentQueueId: String,
    settings: QueueRuleSettings,
    registrationOpen: Boolean
): String? = when {
    queueId != currentQueueId -> "现场已开始新的队列，请刷新后重试。"
    !settings.managementAppBound -> "现场终端已经解除管理端接管，请重新绑定后再提交。"
    expectedPolicyRevision != settings.managementPolicyRevision ->
        "由管理端接管的设置已经更新，请管理端刷新后重试。"
    expectedSettingsRevision != settings.managementSettingsRevision ->
        "终端设置已经更新，请刷新后重试。"
    nextSettingsRevision != expectedSettingsRevision + 1L -> "终端设置版本无效，未应用这次修改。"
    expectedMachineConfigurationRevision != settings.machineConfigurationRevision ->
        "现场机台配置已经更新，请管理端刷新后重试。"
    expectedRegistrationOpen != registrationOpen -> "登记排队状态已经更新，请管理端刷新后重试。"
    else -> null
}

/** The settings the command asks for, on top of [current]. */
internal fun TerminalSettingsUpdateCommand.requestedSettings(
    current: QueueRuleSettings
): QueueRuleSettings = current.copy(
    showCommonPlayPreview = showCommonPlayPreview,
    businessHours = businessHours,
    configuredMachineCount = configuredMachineCount,
    machineConfigurations = MachineId.entries.associateWith { machineId ->
        machineConfigurations[machineId] ?: DEFAULT_MACHINE_CONFIGURATIONS.getValue(machineId)
    },
    machineStableIds = MachineId.entries.associateWith { machineId ->
        machineStableIds[machineId] ?: defaultMachineStableId(machineId)
    },
    machineGroupAssignments = MachineId.entries.associateWith { machineId ->
        machineGroupAssignments[machineId] ?: defaultMachineGroupId
    },
    machineGroups = machineGroups,
    defaultMachineGroupId = defaultMachineGroupId,
    pairedMachineQueueEnabled = pairedMachineQueue?.enabled ?: current.pairedMachineQueueEnabled,
    pairedMachineStableIds = pairedMachineQueue?.pairs ?: current.pairedMachineStableIds,
    managementSettingsRevision = nextSettingsRevision
)

internal data class MachineStatusUpdateCommand(
    override val commandId: String,
    val createdAtMillis: Long,
    val queueId: String,
    val expectedPolicyRevision: Long? = null,
    val expectedMachineConfigurationRevision: Long,
    val machineId: MachineId,
    val machineStableId: String,
    val expectedOperational: Boolean,
    val operational: Boolean,
    val stopReason: MachineStopReason?,
    val stopReasonDetail: String?,
    val reason: String?
) : RemoteTerminalCommand

internal sealed interface PlayerProfileCommandDecision {
    data class Apply(val profile: PlayerProfile) : PlayerProfileCommandDecision
    data object AlreadyApplied : PlayerProfileCommandDecision
    data class Reject(val detail: String) : PlayerProfileCommandDecision
}

internal fun decidePlayerProfileUpdate(
    command: PlayerProfileUpdateCommand,
    profiles: List<PlayerProfile>,
    nicknameConflictsWithQueue: (nickname: String, profileId: String) -> Boolean,
    nowMillis: Long = System.currentTimeMillis()
): PlayerProfileCommandDecision {
    val profile = profiles.firstOrNull { it.id == command.profileId }
        ?: return PlayerProfileCommandDecision.Reject("玩家资料已不存在。")
    if (
        command.source != RemoteQueueOperationSource.MANAGEMENT_APP &&
        profile.normalizedQqNumber() != command.qqNumber
    ) {
        return PlayerProfileCommandDecision.Reject("玩家资料绑定的 QQ 已发生变化。")
    }
    val desiredAlreadyPresent = profile.nickname == command.nickname &&
        profile.gender == command.gender &&
        profile.defaultPreference == command.defaultPreference &&
        profile.qqVisibility == command.qqVisibility &&
        profile.notificationPreferences == command.notificationPreferences &&
        (command.terminalEditingAllowed == null ||
            profile.terminalEditingAllowed == command.terminalEditingAllowed) &&
        (command.visitedVenuesPublic == null ||
            profile.visitedVenuesPublic == command.visitedVenuesPublic) &&
        profile.setupVersion == command.setupVersion
    if (
        profile.revision != command.expectedRevision ||
        profile.updatedAtMillis != command.expectedUpdatedAtMillis
    ) {
        return if (desiredAlreadyPresent) {
            PlayerProfileCommandDecision.AlreadyApplied
        } else {
            PlayerProfileCommandDecision.Reject("玩家资料已经更新，请刷新后重新提交修改。")
        }
    }
    if (profiles.any {
            it.id != profile.id && it.nickname.equals(command.nickname, ignoreCase = true)
        }
    ) {
        return PlayerProfileCommandDecision.Reject("这个昵称已经用于其他玩家资料。")
    }
    if (nicknameConflictsWithQueue(command.nickname, profile.id)) {
        return PlayerProfileCommandDecision.Reject("这个昵称已经用于当前队列中的其他登记。")
    }
    return if (desiredAlreadyPresent) {
        PlayerProfileCommandDecision.AlreadyApplied
    } else {
        PlayerProfileCommandDecision.Apply(
            profile.copy(
                nickname = command.nickname,
                gender = command.gender,
                defaultPreference = command.defaultPreference,
                qqVisibility = command.qqVisibility,
                notificationPreferences = command.notificationPreferences,
                terminalEditingAllowed = command.terminalEditingAllowed
                    ?: profile.terminalEditingAllowed,
                visitedVenuesPublic = command.visitedVenuesPublic
                    ?: profile.visitedVenuesPublic,
                setupVersion = command.setupVersion,
                revision = profile.revision + 1L,
                updatedAtMillis = nowMillis
            )
        )
    }
}

internal interface QueueCommandClient {
    val isConfigured: Boolean
    val profileSyncFailureDetail: String?
    val profileSyncLastErrorAtMillis: Long?
    val commandSyncFailureDetail: String?
    val commandSyncLastErrorAtMillis: Long?
    suspend fun fetchPlayerProfiles(expectedVenueId: String?): PlayerProfileSyncPayload?
    suspend fun fetchPendingCommands(expectedVenueId: String?): List<RemoteTerminalCommand>?
    suspend fun createMobileRegistrationSession(
        expectedVenueId: String?,
        requestId: String,
        queueId: String,
        machineId: String,
        machineStableId: String
    ): MobileRegistrationSession?
    suspend fun createPlayerProfileCreationSession(
        expectedVenueId: String?,
        requestId: String
    ): PlayerProfileCreationSession?

    /**
     * What the terminal needs to draw its on-site codes (S7): the website's address, the length of
     * a minute and the server's clock. Null where the server does not offer them (before 1.1.0)
     * or cannot be reached; the join flow then falls back to the server's mobile sessions.
     */
    suspend fun fetchOnSiteCodes(expectedVenueId: String?): OnSiteCodes? = null
    /** [checkIn]: opened from 扫码签到, so that completing it also checks the registration in. */
    suspend fun createPlayerAccountBindingSession(
        expectedVenueId: String?,
        profileId: String,
        checkIn: Boolean = false
    ): PlayerAccountBindingSession?
    suspend fun complete(
        expectedVenueId: String?,
        commandId: String,
        applied: Boolean,
        detail: String,
        resultRegistrationId: String? = null
    ): Boolean
}

internal data class PlayerProfileSyncPayload(
    val profiles: List<PlayerProfile>,
    val profileAliases: Map<String, String>,
    val botQqNumber: String?
)

internal data class MobileRegistrationSession(
    val sessionId: String,
    val registrationUrl: String,
    val expiresAtMillis: Long
)

internal data class PlayerProfileCreationSession(
    val sessionId: String,
    val profileCreationUrl: String,
    val expiresAtMillis: Long
)

internal interface QueueStatePublisher {
    val isConfigured: Boolean
    suspend fun publish(
        state: PersistedQueueState,
        auditLogs: List<AuditLogEntry> = emptyList(),
        displaySettings: QueuePublicDisplaySettings = QueuePublicDisplaySettings(),
        playerProfiles: List<PlayerProfile> = emptyList(),
        installationIdentity: TerminalInstallationIdentity? = null
    ): QueuePublishResult
}

internal data class QueuePublicDisplaySettings(
    val machineRemarks: Map<MachineId, String> = DEFAULT_MACHINE_REMARKS,
    val machineConfigurations: Map<MachineId, MachineConfiguration> = emptyMap(),
    val machineStableIds: Map<MachineId, String> = DEFAULT_MACHINE_STABLE_IDS,
    val machineGroupAssignments: Map<MachineId, String> = DEFAULT_MACHINE_GROUP_ASSIGNMENTS,
    val machineGroups: List<MachineGroupConfiguration> = DEFAULT_MACHINE_GROUPS,
    val defaultMachineGroupId: String = DEFAULT_MACHINE_GROUP_ID,
    val machineConfigurationRevision: Long = 1L,
    val websiteRemoteEnabled: Boolean = true,
    val oneBotSyncEnabled: Boolean = true,
    val syncMode: QueueSyncMode = QueueSyncMode.UNSPECIFIED,
    val allowDeferOneRound: Boolean = true,
    val allowTemporaryLeave: Boolean = true,
    val allowOnlineRegistration: Boolean = true,
    val showCommonPlayPreview: Boolean = true,
    val managementPolicySupported: Boolean = false,
    val managementAppBound: Boolean = false,
    val managementPolicyRevision: Long = 0L,
    val managementSettingsSupported: Boolean = false,
    val managementSettingsRevision: Long = 0L,
    val businessHoursSettings: BusinessHoursSettings = BusinessHoursSettings(),
    val businessHours: QueuePublicBusinessHours = QueuePublicBusinessHours(),
    /** Machines whose registrations may queue at both, in both directions. */
    val machinePartners: Map<MachineId, MachineId> = emptyMap(),
    /**
     * The venue setting behind [machinePartners], reported so that the management app can show
     * and change it; null leaves it out of the snapshot.
     */
    val pairedMachineQueueSettings: PairedMachineQueueConfiguration? = null
) {
    fun machineConfiguration(machineId: MachineId): MachineConfiguration =
        machineConfigurations[machineId]?.let { configuration ->
            normalizeMachineConfiguration(machineId, configuration)
        } ?: normalizeMachineConfiguration(
            machineId,
            DEFAULT_MACHINE_CONFIGURATIONS.getValue(machineId).copy(
                remark = machineRemarks[machineId]
                    ?: DEFAULT_MACHINE_REMARKS.getValue(machineId)
            )
        )

    fun machineRemark(machineId: MachineId): String = machineConfiguration(machineId).remark

    fun machineStableId(machineId: MachineId): String = normalizeMachineInternalId(
        machineStableIds[machineId],
        defaultMachineStableId(machineId)
    )

    fun machineGroupId(machineId: MachineId): String {
        val validGroupIds = machineGroups.mapTo(mutableSetOf()) { it.id }
        return machineGroupAssignments[machineId]
            ?.takeIf(validGroupIds::contains)
            ?: defaultMachineGroupId.takeIf(validGroupIds::contains)
            ?: machineGroups.firstOrNull()?.id
            ?: DEFAULT_MACHINE_GROUP_ID
    }
}

internal data class QueuePublicBusinessHours(
    val enabled: Boolean = false,
    val outsideBusinessHours: Boolean = false,
    val closingSoon: Boolean = false,
    val closingGracePeriod: Boolean = false,
    val closesAtMillis: Long? = null,
    val registrationClosesAtMillis: Long? = null
)

private data class QueuePublishPayload(
    val state: PersistedQueueState,
    val auditLogs: List<AuditLogEntry>,
    val displaySettings: QueuePublicDisplaySettings,
    val playerProfiles: List<PlayerProfile>,
    val installationIdentity: TerminalInstallationIdentity?
)

internal data class PlayerAccountBindingSession(
    val bindingId: String,
    val bindingUrl: String,
    val expiresAtMillis: Long,
    val profileNickname: String,
    val publicPlayerId: String?,
    val qqNumber: String
)

internal data class QueueConnectionConfiguration(
    val endpoint: String,
    val token: String
) {
    val isValid: Boolean
        get() = normalizeQueueSyncEndpoint(endpoint) == endpoint &&
            isValidQueueSyncToken(token)
}

/** Keeps all requests on one negotiated protocol version for this connection. */
internal class QueueSchemaNegotiator(
    private val initialVersion: Int = CURRENT_SCHEMA_VERSION
) {
    init {
        require(initialVersion in LEGACY_SCHEMA_VERSION..CURRENT_SCHEMA_VERSION)
    }

    private var negotiationKey: String? = null
    private var negotiatedVersion = initialVersion

    @Synchronized
    fun versionFor(
        configuration: QueueConnectionConfiguration,
        currentSchemaAllowed: Boolean
    ): Int {
        resetIfNegotiationBoundaryChanged(configuration, currentSchemaAllowed)
        return negotiatedVersion
    }

    @Synchronized
    fun downgrade(
        configuration: QueueConnectionConfiguration,
        currentSchemaAllowed: Boolean
    ): Boolean {
        resetIfNegotiationBoundaryChanged(configuration, currentSchemaAllowed)
        if (negotiatedVersion <= LEGACY_SCHEMA_VERSION) return false
        negotiatedVersion = LEGACY_SCHEMA_VERSION
        return true
    }

    @Synchronized
    private fun resetIfNegotiationBoundaryChanged(
        configuration: QueueConnectionConfiguration,
        currentSchemaAllowed: Boolean
    ) {
        val key = "${configuration.endpoint}\u0000${configuration.token}\u0000$currentSchemaAllowed"
        if (negotiationKey != key) {
            negotiationKey = key
            negotiatedVersion = if (currentSchemaAllowed) {
                initialVersion
            } else {
                LEGACY_SCHEMA_VERSION
            }
        }
    }
}

internal fun isUnsupportedQueueSchemaVersion(error: Throwable): Boolean =
    error is QueueEndpointException &&
        error.statusCode == 400 &&
        error.serverMessage?.trim() in UNSUPPORTED_SCHEMA_MESSAGES

internal val remoteTerminalCommandPollMutex = Mutex()

internal class HttpQueueStatePublisher(
    context: Context,
    endpoint: String,
    token: String,
    private val schemaNegotiator: QueueSchemaNegotiator = QueueSchemaNegotiator()
) : QueueStatePublisher {
    private val terminalIdentity = LocalTerminalIdentity(context).getOrCreateRuntimeIdentity()

    @Volatile
    private var configuration = QueueConnectionConfiguration(
        endpoint = endpoint.trim(),
        token = token.trim()
    )

    override val isConfigured: Boolean
        get() = configuration.isValid

    fun updateConfiguration(endpoint: String, token: String) {
        configuration = QueueConnectionConfiguration(
            endpoint = endpoint.trim(),
            token = token.trim()
        )
    }

    override suspend fun publish(
        state: PersistedQueueState,
        auditLogs: List<AuditLogEntry>,
        displaySettings: QueuePublicDisplaySettings,
        playerProfiles: List<PlayerProfile>,
        installationIdentity: TerminalInstallationIdentity?
    ): QueuePublishResult {
        // Capture the complete connection boundary before dispatching blocking
        // I/O. If settings change while this request is running, it may finish
        // only against the former endpoint and can never carry an old venue
        // identity to the newly configured server.
        val requestConfiguration = configuration
        val currentSchemaAllowed = !installationIdentity?.venueId.isNullOrBlank()
        return withContext(Dispatchers.IO) {
            runCatching { QueueUploads.track {
                try {
                    publishOnce(
                        configuration = requestConfiguration,
                        schemaVersion = schemaNegotiator.versionFor(
                            requestConfiguration,
                            currentSchemaAllowed
                        ),
                        state = state,
                        auditLogs = auditLogs,
                        displaySettings = displaySettings,
                        playerProfiles = playerProfiles,
                        installationIdentity = installationIdentity
                    )
                } catch (error: QueueEndpointException) {
                    if (!isUnsupportedQueueSchemaVersion(error) ||
                        !schemaNegotiator.downgrade(
                            requestConfiguration,
                            currentSchemaAllowed
                        )
                    ) {
                        throw error
                    }
                    publishOnce(
                        configuration = requestConfiguration,
                        schemaVersion = LEGACY_SCHEMA_VERSION,
                        state = state,
                        auditLogs = auditLogs,
                        displaySettings = displaySettings,
                        playerProfiles = playerProfiles,
                        installationIdentity = installationIdentity
                    )
                }
            } }.fold(
                onSuccess = { QueuePublishResult.Success },
                onFailure = { error ->
                    if (error is CancellationException) throw error
                    Log.w(LOG_TAG, "Queue snapshot publish failed", error)
                    QueuePublishResult.Failure(queuePublishFailureDetail(error))
                }
            )
        }
    }

    private fun publishOnce(
        configuration: QueueConnectionConfiguration,
        schemaVersion: Int,
        state: PersistedQueueState,
        auditLogs: List<AuditLogEntry>,
        displaySettings: QueuePublicDisplaySettings,
        playerProfiles: List<PlayerProfile>,
        installationIdentity: TerminalInstallationIdentity?
    ) {
        val body = buildQueueSyncSnapshot(
            state = state,
            terminalId = terminalIdentity.terminalId,
            capturedAtMillis = System.currentTimeMillis(),
            auditLogs = auditLogs,
            displaySettings = displaySettings,
            playerProfiles = playerProfiles,
            schemaVersion = schemaVersion,
            venueId = installationIdentity?.venueId,
            terminalName = installationIdentity?.terminalName
        ).toString().toByteArray(Charsets.UTF_8)
        val connection = (URL(configuration.endpoint).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = NETWORK_TIMEOUT_MILLIS
            readTimeout = NETWORK_TIMEOUT_MILLIS
            doOutput = true
            useCaches = false
            setFixedLengthStreamingMode(body.size)
            setRequestProperty("Accept", "application/json")
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
            setRequestProperty("Authorization", "Bearer ${configuration.token}")
            setTerminalIdentityHeaders(terminalIdentity)
            setQueueSchemaHeaders(schemaVersion, installationIdentity?.venueId)
            displaySettings.syncMode.headerValue?.let { mode ->
                setRequestProperty("X-Queue-Sync-Mode", mode)
            }
        }
        try {
            connection.outputStream.use { it.write(body) }
            requireSuccessfulResponse(connection)
        } finally {
            connection.disconnect()
        }
    }

    private companion object {
        const val LOG_TAG = "QueueCloudSync"
        const val MAX_ERROR_BODY_LENGTH = 4_096
    }
}

internal class HttpQueueCommandClient(
    context: Context,
    queueStatusEndpoint: String,
    token: String,
    private val schemaNegotiator: QueueSchemaNegotiator = QueueSchemaNegotiator()
) : QueueCommandClient {
    private val terminalIdentity = LocalTerminalIdentity(context).getOrCreateRuntimeIdentity()

    @Volatile
    private var configuration = QueueConnectionConfiguration(
        endpoint = queueStatusEndpoint.trim(),
        token = token.trim()
    )

    private fun terminalEndpoint(configuration: QueueConnectionConfiguration, path: String): String =
        configuration.endpoint.trimEnd('/').substringBeforeLast('/') + path

    @Volatile
    override var profileSyncFailureDetail: String? = null
        private set

    @Volatile
    override var profileSyncLastErrorAtMillis: Long? = null
        private set

    @Volatile
    override var commandSyncFailureDetail: String? = null
        private set

    @Volatile
    override var commandSyncLastErrorAtMillis: Long? = null
        private set

    override val isConfigured: Boolean
        get() = configuration.isValid

    fun updateConfiguration(queueStatusEndpoint: String, token: String) {
        configuration = QueueConnectionConfiguration(
            endpoint = queueStatusEndpoint.trim(),
            token = token.trim()
        )
        profileSyncFailureDetail = null
        profileSyncLastErrorAtMillis = null
        commandSyncFailureDetail = null
        commandSyncLastErrorAtMillis = null
    }

    override suspend fun fetchPlayerProfiles(
        expectedVenueId: String?
    ): PlayerProfileSyncPayload? =
        withContext(Dispatchers.IO) {
            runCatching {
                val requestConfiguration = configuration
                withSchemaFallback(requestConfiguration, expectedVenueId) { schemaVersion ->
                    val connection = openConnection(
                        terminalEndpoint(requestConfiguration, "/queue-terminal/profiles"),
                        "GET",
                        requestConfiguration.token,
                        schemaVersion,
                        expectedVenueId
                    )
                    try {
                        requireSuccessfulResponse(connection)
                        val response = connection.inputStream.bufferedReader(Charsets.UTF_8)
                            .use { it.readText() }
                        parsePlayerProfileSyncPayload(response)
                    } finally {
                        connection.disconnect()
                    }
                }
            }.fold(
                onSuccess = { profiles ->
                    profileSyncFailureDetail = null
                    profiles
                },
                onFailure = { error ->
                    if (error is CancellationException) throw error
                    Log.w(LOG_TAG, "Player profile fetch failed", error)
                    profileSyncFailureDetail = queuePublishFailureDetail(error)
                    profileSyncLastErrorAtMillis = System.currentTimeMillis()
                    null
                }
            )
        }

    override suspend fun fetchPendingCommands(
        expectedVenueId: String?
    ): List<RemoteTerminalCommand>? =
        withContext(Dispatchers.IO) {
            runCatching {
                val requestConfiguration = configuration
                withSchemaFallback(requestConfiguration, expectedVenueId) { schemaVersion ->
                    val connection = openConnection(
                        terminalEndpoint(requestConfiguration, "/queue-terminal/commands"),
                        "GET",
                        requestConfiguration.token,
                        schemaVersion,
                        expectedVenueId
                    )
                    try {
                        requireSuccessfulResponse(connection)
                        val response = connection.inputStream.bufferedReader(Charsets.UTF_8)
                            .use { it.readText() }
                        parseRemoteTerminalCommands(response)
                    } finally {
                        connection.disconnect()
                    }
                }
            }.fold(
                onSuccess = { commands ->
                    commandSyncFailureDetail = null
                    commands
                },
                onFailure = { error ->
                    if (error is CancellationException) throw error
                    Log.w(LOG_TAG, "Queue command fetch failed", error)
                    commandSyncFailureDetail = queuePublishFailureDetail(error)
                    commandSyncLastErrorAtMillis = System.currentTimeMillis()
                    null
                }
            )
        }

    override suspend fun fetchOnSiteCodes(expectedVenueId: String?): OnSiteCodes? =
        withContext(Dispatchers.IO) {
            runCatching {
                val requestConfiguration = configuration
                withSchemaFallback(requestConfiguration, expectedVenueId) { schemaVersion ->
                    val sentAt = System.currentTimeMillis()
                    val connection = openConnection(
                        terminalEndpoint(requestConfiguration, "/queue-terminal/on-site-code"),
                        "GET",
                        requestConfiguration.token,
                        schemaVersion,
                        expectedVenueId
                    )
                    try {
                        requireSuccessfulResponse(connection)
                        val payload = JSONObject(
                            connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                        )
                        val receivedAt = System.currentTimeMillis()
                        val siteUrl = payload.optString("site_url").takeIf {
                            !payload.isNull("site_url") && it.startsWith("http")
                        }
                        siteUrl?.let {
                            OnSiteCodes(
                                siteUrl = it,
                                key = OnSiteCodes.key(requestConfiguration.token),
                                deviceId = terminalIdentity.terminalId,
                                stepMillis = payload.optLong("step_seconds", 60L).coerceIn(10L, 600L) * 1000L,
                                // The server's time when it answered, against the middle of the request.
                                serverOffsetMillis = payload.optLong("server_time", receivedAt) -
                                    (sentAt + receivedAt) / 2
                            )
                        }
                    } finally {
                        connection.disconnect()
                    }
                }
            }.getOrElse { error ->
                if (error is CancellationException) throw error
                Log.w(LOG_TAG, "On-site code settings could not be read", error)
                null
            }
        }

    override suspend fun createMobileRegistrationSession(
        expectedVenueId: String?,
        requestId: String,
        queueId: String,
        machineId: String,
        machineStableId: String
    ): MobileRegistrationSession? = withContext(Dispatchers.IO) {
        runCatching {
            val requestConfiguration = configuration
            withSchemaFallback(requestConfiguration, expectedVenueId) { schemaVersion ->
                try {
                    requestMobileRegistrationSession(
                        requestConfiguration = requestConfiguration,
                        schemaVersion = schemaVersion,
                        expectedVenueId = expectedVenueId,
                        requestId = requestId,
                        queueId = queueId,
                        machineId = machineId,
                        machineStableId = machineStableId
                    )
                } catch (error: QueueEndpointException) {
                    if (!shouldRetryMobileSessionWithoutStableMachineId(
                            error.statusCode,
                            error.serverMessage
                        )
                    ) throw error
                    requestMobileRegistrationSession(
                        requestConfiguration = requestConfiguration,
                        schemaVersion = schemaVersion,
                        expectedVenueId = expectedVenueId,
                        requestId = requestId,
                        queueId = queueId,
                        machineId = machineId,
                        machineStableId = null
                    )
                }
            }
        }.fold(
            onSuccess = { session ->
                commandSyncFailureDetail = null
                session
            },
            onFailure = { error ->
                if (error is CancellationException) throw error
                Log.w(LOG_TAG, "Mobile registration session creation failed", error)
                commandSyncFailureDetail = queuePublishFailureDetail(error)
                commandSyncLastErrorAtMillis = System.currentTimeMillis()
                null
            }
        )
    }

    override suspend fun createPlayerProfileCreationSession(
        expectedVenueId: String?,
        requestId: String
    ): PlayerProfileCreationSession? = withContext(Dispatchers.IO) {
        runCatching {
            val requestConfiguration = configuration
            withSchemaFallback(requestConfiguration, expectedVenueId) { schemaVersion ->
                val body = JSONObject().apply {
                    put("request_id", requestId)
                }.toString().toByteArray(Charsets.UTF_8)
                val connection = openConnection(
                    terminalEndpoint(requestConfiguration, "/queue-terminal/player-profile-sessions"),
                    "POST",
                    requestConfiguration.token,
                    schemaVersion,
                    expectedVenueId
                ).apply {
                    doOutput = true
                    setFixedLengthStreamingMode(body.size)
                    setRequestProperty("Content-Type", "application/json; charset=utf-8")
                }
                try {
                    connection.outputStream.use { it.write(body) }
                    requireSuccessfulResponse(connection)
                    val payload = JSONObject(
                        connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                    )
                    PlayerProfileCreationSession(
                        sessionId = payload.getString("session_id"),
                        profileCreationUrl = payload.getString("profile_creation_url"),
                        expiresAtMillis = payload.getLong("expires_at")
                    )
                } finally {
                    connection.disconnect()
                }
            }
        }.fold(
            onSuccess = { session ->
                commandSyncFailureDetail = null
                session
            },
            onFailure = { error ->
                if (error is CancellationException) throw error
                Log.w(LOG_TAG, "Player profile creation session failed", error)
                commandSyncFailureDetail = queuePublishFailureDetail(error)
                commandSyncLastErrorAtMillis = System.currentTimeMillis()
                null
            }
        )
    }

    private fun requestMobileRegistrationSession(
        requestConfiguration: QueueConnectionConfiguration,
        schemaVersion: Int,
        expectedVenueId: String?,
        requestId: String,
        queueId: String,
        machineId: String,
        machineStableId: String?
    ): MobileRegistrationSession {
        val body = JSONObject().apply {
            put("request_id", requestId)
            put("queue_id", queueId)
            put("machine_id", machineId)
            if (machineStableId != null) put("machine_stable_id", machineStableId)
        }.toString().toByteArray(Charsets.UTF_8)
        val connection = openConnection(
            terminalEndpoint(requestConfiguration, "/queue-terminal/mobile-registration-sessions"),
            "POST",
            requestConfiguration.token,
            schemaVersion,
            expectedVenueId
        ).apply {
            doOutput = true
            setFixedLengthStreamingMode(body.size)
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
        }
        return try {
            connection.outputStream.use { it.write(body) }
            requireSuccessfulResponse(connection)
            val response = connection.inputStream.bufferedReader(Charsets.UTF_8)
                .use { it.readText() }
            val payload = JSONObject(response)
            MobileRegistrationSession(
                sessionId = payload.getString("session_id"),
                registrationUrl = payload.getString("registration_url"),
                expiresAtMillis = payload.getLong("expires_at")
            )
        } finally {
            connection.disconnect()
        }
    }

    override suspend fun complete(
        expectedVenueId: String?,
        commandId: String,
        applied: Boolean,
        detail: String,
        resultRegistrationId: String?
    ): Boolean = withContext(Dispatchers.IO) {
        runCatching {
            val requestConfiguration = configuration
            withSchemaFallback(requestConfiguration, expectedVenueId) { schemaVersion ->
                completeOnce(
                    requestConfiguration = requestConfiguration,
                    schemaVersion = schemaVersion,
                    expectedVenueId = expectedVenueId,
                    commandId = commandId,
                    applied = applied,
                    detail = detail,
                    resultRegistrationId = resultRegistrationId
                )
            }
        }.fold(
            onSuccess = {
                commandSyncFailureDetail = null
                true
            },
            onFailure = { error ->
                if (error is CancellationException) throw error
                Log.w(LOG_TAG, "Queue command completion failed", error)
                commandSyncFailureDetail = queuePublishFailureDetail(error)
                commandSyncLastErrorAtMillis = System.currentTimeMillis()
                false
            }
        )
    }

    private fun openConnection(
        endpoint: String,
        method: String,
        requestToken: String,
        schemaVersion: Int,
        expectedVenueId: String?
    ): HttpURLConnection =
        (URL(endpoint).openConnection() as HttpURLConnection).apply {
            requestMethod = method
            connectTimeout = NETWORK_TIMEOUT_MILLIS
            readTimeout = NETWORK_TIMEOUT_MILLIS
            useCaches = false
            setRequestProperty("Accept", "application/json")
            setRequestProperty("Authorization", "Bearer $requestToken")
            setTerminalIdentityHeaders(terminalIdentity)
            setQueueSchemaHeaders(schemaVersion, expectedVenueId)
        }

    private fun <T> withSchemaFallback(
        requestConfiguration: QueueConnectionConfiguration,
        expectedVenueId: String?,
        request: (schemaVersion: Int) -> T
    ): T {
        val currentSchemaAllowed = !expectedVenueId.isNullOrBlank()
        val schemaVersion = schemaNegotiator.versionFor(
            requestConfiguration,
            currentSchemaAllowed
        )
        return try {
            request(schemaVersion)
        } catch (error: QueueEndpointException) {
            if (!isUnsupportedQueueSchemaVersion(error) ||
                !schemaNegotiator.downgrade(
                    requestConfiguration,
                    currentSchemaAllowed
                )
            ) throw error
            request(LEGACY_SCHEMA_VERSION)
        }
    }

    override suspend fun createPlayerAccountBindingSession(
        expectedVenueId: String?,
        profileId: String,
        checkIn: Boolean
    ): PlayerAccountBindingSession? = withContext(Dispatchers.IO) {
        runCatching {
            val requestConfiguration = configuration
            withSchemaFallback(requestConfiguration, expectedVenueId) { schemaVersion ->
                val body = JSONObject().apply {
                    put("profile_id", profileId)
                    if (checkIn) put("check_in", true)
                }.toString().toByteArray(Charsets.UTF_8)
                val connection = openConnection(
                    terminalEndpoint(requestConfiguration, "/queue-terminal/player-bindings"),
                    "POST",
                    requestConfiguration.token,
                    schemaVersion,
                    expectedVenueId
                ).apply {
                    doOutput = true
                    setFixedLengthStreamingMode(body.size)
                    setRequestProperty("Content-Type", "application/json; charset=utf-8")
                }
                try {
                    connection.outputStream.use { it.write(body) }
                    requireSuccessfulResponse(connection)
                    val payload = JSONObject(
                        connection.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
                    )
                    val profile = payload.getJSONObject("profile")
                    PlayerAccountBindingSession(
                        bindingId = payload.getString("binding_id"),
                        bindingUrl = payload.getString("binding_url"),
                        expiresAtMillis = payload.getLong("expires_at"),
                        profileNickname = profile.getString("nickname"),
                        publicPlayerId = profile.optionalNonBlankString("public_player_id"),
                        qqNumber = profile.getString("qq_number")
                    )
                } finally {
                    connection.disconnect()
                }
            }
        }.fold(
            onSuccess = { session ->
                commandSyncFailureDetail = null
                session
            },
            onFailure = { error ->
                if (error is CancellationException) throw error
                Log.w(LOG_TAG, "Player account binding creation failed", error)
                commandSyncFailureDetail = queuePublishFailureDetail(error)
                commandSyncLastErrorAtMillis = System.currentTimeMillis()
                null
            }
        )
    }

    private fun completeOnce(
        requestConfiguration: QueueConnectionConfiguration,
        schemaVersion: Int,
        expectedVenueId: String?,
        commandId: String,
        applied: Boolean,
        detail: String,
        resultRegistrationId: String?
    ) {
        val body = JSONObject().apply {
            put("status", if (applied) "APPLIED" else "REJECTED")
            put("detail", detail.take(MAX_COMMAND_DETAIL_LENGTH))
            if (applied && resultRegistrationId != null) {
                put("result_registration_id", resultRegistrationId)
            }
        }.toString().toByteArray(Charsets.UTF_8)
        val endpoint = "${terminalEndpoint(requestConfiguration, "/queue-terminal/commands")}/$commandId/result"
        val connection = openConnection(
            endpoint,
            "POST",
            requestConfiguration.token,
            schemaVersion,
            expectedVenueId
        ).apply {
            doOutput = true
            setFixedLengthStreamingMode(body.size)
            setRequestProperty("Content-Type", "application/json; charset=utf-8")
        }
        try {
            connection.outputStream.use { it.write(body) }
            requireSuccessfulResponse(connection)
        } finally {
            connection.disconnect()
        }
    }

    private fun requireSuccessfulResponse(connection: HttpURLConnection) {
        val responseCode = connection.responseCode
        if (responseCode !in 200..299) {
            val serverMessage = connection.errorStream?.bufferedReader(Charsets.UTF_8)
                ?.use { reader -> reader.readText().take(MAX_ERROR_BODY_LENGTH) }
                ?.let(::queueServerErrorMessage)
            throw QueueEndpointException(responseCode, serverMessage)
        }
    }

    private companion object {
        const val LOG_TAG = "QueueCommandSync"
        const val MAX_COMMAND_DETAIL_LENGTH = 500
        const val MAX_ERROR_BODY_LENGTH = 4_096
    }
}

internal fun parsePlayerProfileSyncPayload(response: String): PlayerProfileSyncPayload {
    val payload = JSONObject(response)
    val sourceProfiles = payload.getJSONArray("profiles")
    val profiles = buildList {
        repeat(sourceProfiles.length()) { index ->
            parseSyncedPlayerProfile(sourceProfiles.optJSONObject(index))?.let(::add)
        }
    }
    return PlayerProfileSyncPayload(
        profiles = profiles,
        profileAliases = parsePlayerProfileAliases(
            payload.optJSONObject("profile_aliases"),
            profiles.mapTo(mutableSetOf(), PlayerProfile::id)
        ),
        botQqNumber = payload.optionalNonBlankString("bot_qq")
            ?.takeIf(::isValidQqNumber)
    )
}

private fun parseSyncedPlayerProfile(source: JSONObject?): PlayerProfile? {
    if (source == null) return null
    return runCatching {
        val qqNumber = if (source.isNull("qq_number")) {
            null
        } else {
            source.getString("qq_number")
        }
        PlayerProfile(
            id = source.getString("profile_id"),
            publicPlayerId = source.optionalNonBlankString("public_player_id")
                ?.takeIf(::isValidPublicPlayerId),
            publicPlayerIdAliases = source.optJSONArray("public_player_id_aliases")
                ?.let { aliases ->
                    buildSet {
                        repeat(aliases.length()) { aliasIndex ->
                            aliases.optString(aliasIndex)
                                .takeIf(::isValidPublicPlayerId)
                                ?.let(::add)
                        }
                    }
                }
                .orEmpty(),
            nickname = source.getString("nickname").trim(),
            gender = PlayerGender.valueOf(source.getString("gender")),
            defaultPreference = ProfilePlayPreference.valueOf(
                source.getString("default_preference")
            ),
            qqNumber = qqNumber,
            avatarReference = normalizePlayerAvatarReference(
                source.optionalNonBlankString("avatar_url")
            ),
            usageCount = source.getInt("usage_count"),
            lastUsedAtMillis = if (source.isNull("last_used_at")) {
                null
            } else {
                source.getLong("last_used_at")
            },
            recentUsageAtMillis = normalizeRecentUsageTimestamps(
                source.optJSONArray("recent_usage_at")?.let { timestamps ->
                    buildList {
                        repeat(timestamps.length()) { timestampIndex ->
                            timestamps.optLong(timestampIndex, 0L)
                                .takeIf { it > 0L }
                                ?.let(::add)
                        }
                    }
                }.orEmpty(),
                if (source.isNull("last_used_at")) null else source.getLong("last_used_at")
            ),
            qqVisibility = QqVisibility.valueOf(
                source.optString("qq_visibility", QqVisibility.TERMINAL_ONLY.name)
            ),
            notificationPreferences = readNotificationPreferences(source),
            webAccountBound = source.optBoolean("web_account_bound", false),
            terminalEditingAllowed = source.optBoolean("terminal_editing_allowed", true),
            visitedVenuesPublic = source.optBoolean("visited_venues_public", true),
            webProfileRevision = source.optLong("web_profile_revision", 0L)
                .coerceAtLeast(0L),
            setupVersion = source.optInt("setup_version", 0).coerceAtLeast(0),
            revision = source.optLong("profile_revision", 1L).coerceAtLeast(1L),
            createdAtMillis = source.getLong("created_at"),
            updatedAtMillis = source.getLong("updated_at"),
            pairedMachineQueueingIntroduced =
                source.optBoolean("paired_machine_queueing_introduced", false),
            lastAllowsPassing = source.optBoolean("last_allows_passing", false),
            passingIntroduced = source.optBoolean("passing_introduced", false),
            lastJoinedMachineStableId = source.optString("last_joined_machine", "")
                .takeIf { it.isNotBlank() && it != "null" },
            lastJoinedAtMillis = source.optLong("last_joined_at", 0L).takeIf { it > 0L }
        ).withCanonicalContact()
    }.getOrNull()?.takeIf { profile ->
        runCatching { UUID.fromString(profile.id) }.isSuccess &&
            profile.nickname.isNotBlank() &&
            profile.nickname.codePointCount(0, profile.nickname.length) <= 18 &&
            profile.usageCount >= 0 &&
            profile.createdAtMillis > 0L &&
            profile.updatedAtMillis > 0L &&
            (profile.qqNumber == null || isValidQqNumber(profile.qqNumber))
    }
}

private fun parsePlayerProfileAliases(
    source: JSONObject?,
    canonicalProfileIds: Set<String>
): Map<String, String> {
    source ?: return emptyMap()
    val rawAliases = buildMap {
        val keys = source.keys()
        while (keys.hasNext() && size < MAX_PROFILE_ALIASES) {
            val sourceId = keys.next()
            val targetId = source.optString(sourceId)
            if (
                sourceId != targetId &&
                sourceId !in canonicalProfileIds &&
                isUuid(sourceId) &&
                isUuid(targetId)
            ) {
                put(sourceId, targetId)
            }
        }
    }
    return buildMap {
        rawAliases.keys.forEach { sourceId ->
            val visited = mutableSetOf<String>()
            var targetId = sourceId
            while (targetId in rawAliases && visited.add(targetId)) {
                targetId = rawAliases.getValue(targetId)
            }
            if (targetId in canonicalProfileIds && targetId !in visited) {
                put(sourceId, targetId)
            }
        }
    }
}

private fun isUuid(value: String): Boolean = runCatching { UUID.fromString(value) }.isSuccess

private const val MAX_PROFILE_ALIASES = 500

private const val PROFILE_UPDATE_COMMAND = "UPDATE_PLAYER_PROFILE"
private const val PROFILE_DELETE_COMMAND = "DELETE_PLAYER_PROFILE"
private const val QUEUE_OPERATION_COMMAND = "QUEUE_OPERATION"
private const val MANAGEMENT_QUEUE_ACTION_COMMAND = "MANAGEMENT_QUEUE_ACTION"
private const val MOBILE_REGISTRATION_COMMAND = "MOBILE_DEVICE_REGISTRATION"
private const val TERMINAL_POLICY_COMMAND = "UPDATE_TERMINAL_POLICY"
private const val REGISTRATION_AVAILABILITY_COMMAND = "SET_REGISTRATION_AVAILABILITY"
private const val TERMINAL_SETTINGS_COMMAND = "UPDATE_TERMINAL_SETTINGS"
private const val MACHINE_STATUS_COMMAND = "UPDATE_MACHINE_STATUS"

internal fun parseRemoteTerminalCommands(response: String): List<RemoteTerminalCommand> {
    val commands = JSONObject(response).getJSONArray("commands")
    return buildList {
        repeat(commands.length()) { index ->
            val source = commands.optJSONObject(index)
            when (source?.optString("type")) {
                PROFILE_UPDATE_COMMAND -> parsePlayerProfileUpdate(source)
                PROFILE_DELETE_COMMAND -> parsePlayerProfileDelete(source)
                QUEUE_OPERATION_COMMAND -> parseQueueOperation(source)
                MANAGEMENT_QUEUE_ACTION_COMMAND -> parseManagementQueueAction(source)
                MOBILE_REGISTRATION_COMMAND -> parseMobileDeviceRegistration(source)
                TERMINAL_POLICY_COMMAND -> parseTerminalPolicyUpdate(source)
                REGISTRATION_AVAILABILITY_COMMAND -> parseRegistrationAvailability(source)
                TERMINAL_SETTINGS_COMMAND -> parseTerminalSettingsUpdate(source)
                MACHINE_STATUS_COMMAND -> parseMachineStatusUpdate(source)
                else -> null
            }?.let(::add)
        }
    }
}

private fun parsePlayerProfileUpdate(command: JSONObject?): PlayerProfileUpdateCommand? {
    if (command == null || command.optString("type") != PROFILE_UPDATE_COMMAND) return null
    val payload = command.optJSONObject("payload") ?: return null
    return runCatching {
        PlayerProfileUpdateCommand(
            commandId = command.getString("command_id"),
            profileId = payload.getString("profile_id"),
            qqNumber = payload.getString("qq_number"),
            source = RemoteQueueOperationSource.valueOf(
                payload.optString(
                    "operation_source",
                    RemoteQueueOperationSource.QQ_BOT.name
                )
            ),
            expectedUpdatedAtMillis = payload.getLong("expected_updated_at"),
            nickname = payload.getString("nickname").trim(),
            gender = PlayerGender.valueOf(payload.getString("gender")),
            defaultPreference = ProfilePlayPreference.valueOf(
                payload.getString("default_preference")
            ),
            qqVisibility = QqVisibility.valueOf(
                payload.optString("qq_visibility", QqVisibility.TERMINAL_ONLY.name)
            ),
            notificationPreferences = readNotificationPreferences(payload),
            terminalEditingAllowed = if (payload.has("terminal_editing_allowed")) {
                payload.getBoolean("terminal_editing_allowed")
            } else {
                null
            },
            visitedVenuesPublic = if (payload.has("visited_venues_public")) {
                payload.getBoolean("visited_venues_public")
            } else {
                null
            },
            setupVersion = payload.optInt("setup_version", 0).coerceAtLeast(0),
            expectedRevision = payload.optLong("expected_profile_revision", 1L)
        )
    }.getOrNull()?.takeIf { parsed ->
        runCatching { UUID.fromString(parsed.commandId) }.isSuccess &&
            runCatching { UUID.fromString(parsed.profileId) }.isSuccess &&
            (
                if (parsed.source == RemoteQueueOperationSource.MANAGEMENT_APP) {
                    parsed.qqNumber.isBlank() || isValidQqNumber(parsed.qqNumber)
                } else {
                    isValidQqNumber(parsed.qqNumber)
                }
            ) &&
            parsed.expectedUpdatedAtMillis > 0L &&
            parsed.expectedRevision > 0L &&
            parsed.nickname.isNotBlank() &&
            parsed.nickname.codePointCount(0, parsed.nickname.length) <= 18
    }
}

private fun parseTerminalPolicyUpdate(command: JSONObject?): TerminalPolicyUpdateCommand? {
    if (command == null || command.optString("type") != TERMINAL_POLICY_COMMAND) return null
    val payload = command.optJSONObject("payload") ?: return null
    return runCatching {
        check(
            RemoteQueueOperationSource.valueOf(
                payload.getString("operation_source")
            ) == RemoteQueueOperationSource.MANAGEMENT_APP
        )
        TerminalPolicyUpdateCommand(
            commandId = command.getString("command_id"),
            createdAtMillis = command.getLong("created_at"),
            queueId = payload.getString("queue_id"),
            expectedPolicyRevision = payload.getLong("expected_policy_revision"),
            nextPolicyRevision = payload.getLong("next_policy_revision"),
            managementAppBound = payload.getBoolean("management_app_bound"),
            allowOnlineRegistration = payload.getBoolean("allow_online_registration"),
            allowDeferOneRound = payload.getBoolean("allow_defer_one_round"),
            allowTemporaryLeave = payload.getBoolean("allow_temporary_leave"),
            oneBotSyncEnabled = payload.getBoolean("onebot_sync_enabled"),
            reason = payload.optionalNonBlankString("reason")
        )
    }.getOrNull()?.takeIf { parsed ->
        isUuid(parsed.commandId) &&
            isUuid(parsed.queueId) &&
            parsed.createdAtMillis > 0L &&
            parsed.expectedPolicyRevision >= 0L &&
            parsed.nextPolicyRevision == parsed.expectedPolicyRevision + 1L &&
            (parsed.reason == null || parsed.reason.codePointCount(0, parsed.reason.length) <= 200)
    }
}

private fun parseRegistrationAvailability(
    command: JSONObject?
): RegistrationAvailabilityCommand? {
    if (command == null ||
        command.optString("type") != REGISTRATION_AVAILABILITY_COMMAND
    ) return null
    val payload = command.optJSONObject("payload") ?: return null
    return runCatching {
        check(
            RemoteQueueOperationSource.valueOf(payload.getString("operation_source")) ==
                RemoteQueueOperationSource.MANAGEMENT_APP
        )
        val expectedRegistrationIds = payload.getJSONArray("expected_registration_ids")
            .let { registrations ->
                buildList {
                    repeat(registrations.length()) { index ->
                        add(registrations.getString(index))
                    }
                }
            }
        check(expectedRegistrationIds.size == expectedRegistrationIds.distinct().size)
        val registrationOpen = payload.getBoolean("registration_open")
        check(payload.getBoolean("confirm_clear_queue") == !registrationOpen)
        check(!registrationOpen || expectedRegistrationIds.isEmpty())
        RegistrationAvailabilityCommand(
            commandId = command.getString("command_id"),
            createdAtMillis = command.getLong("created_at"),
            queueId = payload.getString("queue_id"),
            expectedQueueRevision = payload.getLong("expected_queue_revision"),
            expectedPolicyRevision = payload.optionalNonNegativeLong(
                "expected_management_policy_revision"
            ),
            expectedMachineConfigurationRevision = payload.getLong(
                "expected_machine_configuration_revision"
            ),
            expectedRegistrationOpen = payload.getBoolean("expected_registration_open"),
            registrationOpen = registrationOpen,
            expectedRegistrationIds = expectedRegistrationIds.toSet(),
            reason = payload.optionalNonBlankString("reason")
        )
    }.getOrNull()?.takeIf { parsed ->
        isUuid(parsed.commandId) &&
            isUuid(parsed.queueId) &&
            parsed.createdAtMillis > 0L &&
            parsed.expectedQueueRevision > 0L &&
            parsed.expectedMachineConfigurationRevision > 0L &&
            parsed.expectedRegistrationOpen != parsed.registrationOpen &&
            parsed.expectedRegistrationIds.size <= 200 &&
            parsed.expectedRegistrationIds.all { it.matches(Regex("[0-9a-f]{24}")) } &&
            (parsed.reason == null ||
                parsed.reason.codePointCount(0, parsed.reason.length) <= 200)
    }
}

private fun parseTerminalSettingsUpdate(command: JSONObject?): TerminalSettingsUpdateCommand? {
    if (command == null || command.optString("type") != TERMINAL_SETTINGS_COMMAND) return null
    val payload = command.optJSONObject("payload") ?: return null
    return runCatching {
        check(
            RemoteQueueOperationSource.valueOf(payload.getString("operation_source")) ==
                RemoteQueueOperationSource.MANAGEMENT_APP
        )
        val machines = payload.getJSONObject("machines")
        val machineNames = buildSet {
            val keys = machines.keys()
            while (keys.hasNext()) add(keys.next())
        }
        val configuredMachineIds = MachineId.entries.take(machineNames.size)
        check(machineNames == configuredMachineIds.mapTo(mutableSetOf(), MachineId::name))
        val groups = payload.getJSONArray("machine_groups").let { source ->
            buildList {
                repeat(source.length()) { index ->
                    val group = source.getJSONObject(index)
                    add(
                        MachineGroupConfiguration(
                            id = group.getString("id"),
                            name = group.getString("name")
                        )
                    )
                }
            }
        }
        TerminalSettingsUpdateCommand(
            commandId = command.getString("command_id"),
            createdAtMillis = command.getLong("created_at"),
            queueId = payload.getString("queue_id"),
            expectedSettingsRevision = payload.getLong("expected_settings_revision"),
            nextSettingsRevision = payload.getLong("next_settings_revision"),
            expectedPolicyRevision = payload.getLong("expected_policy_revision"),
            expectedMachineConfigurationRevision = payload.getLong(
                "expected_machine_configuration_revision"
            ),
            expectedRegistrationOpen = payload.getBoolean("expected_registration_open"),
            showCommonPlayPreview = payload.getBoolean("show_common_play_preview"),
            businessHours = payload.getJSONObject("business_hours")
                .toBusinessHoursSettingsOrNull() ?: error("Invalid business hours"),
            configuredMachineCount = configuredMachineIds.size,
            machineConfigurations = configuredMachineIds.associateWith { machineId ->
                machines.getJSONObject(machineId.name).toManagedMachineConfiguration(machineId)
            },
            machineStableIds = configuredMachineIds.associateWith { machineId ->
                machines.getJSONObject(machineId.name).getString("stable_id")
            },
            machineGroupAssignments = configuredMachineIds.associateWith { machineId ->
                machines.getJSONObject(machineId.name).getString("group_id")
            },
            machineGroups = groups,
            defaultMachineGroupId = payload.getString("default_machine_group_id"),
            reason = payload.optionalNonBlankString("reason"),
            pairedMachineQueue = payload.optJSONObject("paired_machine_queue_settings")
                ?.let { source ->
                    val pairs = source.getJSONArray("pairs")
                    PairedMachineQueueConfiguration(
                        enabled = source.getBoolean("enabled"),
                        pairs = List(pairs.length()) { index ->
                            val pair = pairs.getJSONArray(index)
                            check(pair.length() == 2)
                            pair.getString(0) to pair.getString(1)
                        }
                    )
                }
        )
    }.getOrNull()?.takeIf { parsed ->
        if (!isUuid(parsed.commandId) ||
            !isUuid(parsed.queueId) ||
            parsed.createdAtMillis <= 0L ||
            parsed.expectedSettingsRevision < 0L ||
            parsed.nextSettingsRevision != parsed.expectedSettingsRevision + 1L ||
            parsed.expectedPolicyRevision < 0L ||
            parsed.expectedMachineConfigurationRevision <= 0L ||
            parsed.configuredMachineCount !in 1..MachineId.entries.size ||
            parsed.machineGroups.isEmpty() ||
            parsed.machineGroups.size > parsed.configuredMachineCount ||
            parsed.reason?.let { it.codePointCount(0, it.length) > 200 } == true
        ) {
            false
        } else {
            val draft = normalizeMachineLayoutSettings(
                QueueRuleSettings(
                    configuredMachineCount = parsed.configuredMachineCount,
                    machineConfigurations = parsed.machineConfigurations,
                    machineStableIds = parsed.machineStableIds,
                    machineGroupAssignments = parsed.machineGroupAssignments,
                    machineGroups = parsed.machineGroups,
                    defaultMachineGroupId = parsed.defaultMachineGroupId,
                    businessHours = parsed.businessHours,
                    showCommonPlayPreview = parsed.showCommonPlayPreview,
                    pairedMachineQueueEnabled = parsed.pairedMachineQueue?.enabled == true,
                    pairedMachineStableIds = parsed.pairedMachineQueue?.pairs.orEmpty()
                )
            )
            // Every pair the command names must survive normalization: two different machines
            // of this layout with the same capacity, each machine in one pair at most.
            (parsed.pairedMachineQueue == null ||
                (parsed.pairedMachineQueue.unorderedPairs.size ==
                    parsed.pairedMachineQueue.pairs.size &&
                    draft.pairedMachineStableIds.mapTo(mutableSetOf()) {
                        setOf(it.first, it.second)
                    } == parsed.pairedMachineQueue.unorderedPairs)) &&
            draft.configuredMachineCount == parsed.configuredMachineCount &&
                draft.configuredMachineIds.all { machineId ->
                    draft.machineConfiguration(machineId) ==
                        parsed.machineConfigurations[machineId] &&
                        draft.machineStableId(machineId) == parsed.machineStableIds[machineId] &&
                        draft.machineGroupId(machineId) ==
                        parsed.machineGroupAssignments[machineId]
                } &&
                draft.machineGroups == parsed.machineGroups &&
                draft.defaultMachineGroupId == parsed.defaultMachineGroupId
        }
    }
}

internal fun JSONObject.toManagedMachineConfiguration(machineId: MachineId): MachineConfiguration {
    val configuration = getJSONObject("configuration")
    return normalizeMachineConfiguration(
        machineId,
        MachineConfiguration(
            remark = getString("remark"),
            gameType = MachineGameType.valueOf(configuration.getString("game_type")),
            customGameType = configuration.optionalNonBlankString("custom_game_type").orEmpty(),
            server = MachineServer.valueOf(configuration.getString("server")),
            customServer = configuration.optionalNonBlankString("custom_server").orEmpty(),
            gameVersion = configuration.optionalNonBlankString("game_version").orEmpty(),
            showGameVersion = configuration.getBoolean("game_version_visible"),
            capacity = configuration.getInt("capacity"),
            soloRoundMinutes = configuration.getInt("solo_round_minutes"),
            sharedRoundMinutes = configuration.getInt("shared_round_minutes")
        )
    )
}

private fun parseMachineStatusUpdate(command: JSONObject?): MachineStatusUpdateCommand? {
    if (command == null || command.optString("type") != MACHINE_STATUS_COMMAND) return null
    val payload = command.optJSONObject("payload") ?: return null
    return runCatching {
        check(
            RemoteQueueOperationSource.valueOf(payload.getString("operation_source")) ==
                RemoteQueueOperationSource.MANAGEMENT_APP
        )
        val operational = payload.getBoolean("operational")
        MachineStatusUpdateCommand(
            commandId = command.getString("command_id"),
            createdAtMillis = command.getLong("created_at"),
            queueId = payload.getString("queue_id"),
            expectedPolicyRevision = payload.optionalNonNegativeLong(
                "expected_management_policy_revision"
            ),
            expectedMachineConfigurationRevision = payload.getLong(
                "expected_machine_configuration_revision"
            ),
            machineId = MachineId.valueOf(payload.getString("machine_id")),
            machineStableId = payload.getString("machine_stable_id"),
            expectedOperational = payload.getBoolean("expected_operational"),
            operational = operational,
            stopReason = payload.optionalNonBlankString("stop_reason")
                ?.let(MachineStopReason::valueOf),
            stopReasonDetail = payload.optionalNonBlankString("stop_reason_detail"),
            reason = payload.optionalNonBlankString("reason")
        )
    }.getOrNull()?.takeIf { parsed ->
        isUuid(parsed.commandId) &&
            isUuid(parsed.queueId) &&
            parsed.createdAtMillis > 0L &&
            parsed.expectedMachineConfigurationRevision > 0L &&
            parsed.machineStableId.matches(Regex("[0-9a-f]{32}")) &&
            parsed.expectedOperational != parsed.operational &&
            (parsed.operational == (parsed.stopReason == null)) &&
            (parsed.stopReason == MachineStopReason.OTHER || parsed.stopReasonDetail == null) &&
            (parsed.stopReason != MachineStopReason.OTHER || parsed.stopReasonDetail != null) &&
            (parsed.stopReasonDetail == null ||
                parsed.stopReasonDetail.codePointCount(0, parsed.stopReasonDetail.length) <=
                MAX_MACHINE_STOP_REASON_DETAIL_CHARACTERS) &&
            (parsed.reason == null ||
                parsed.reason.codePointCount(0, parsed.reason.length) <= 200)
    }
}

private fun parseQueueOperation(command: JSONObject?): RemoteQueueOperationCommand? {
    if (command == null || command.optString("type") != QUEUE_OPERATION_COMMAND) return null
    val payload = command.optJSONObject("payload") ?: return null
    return runCatching {
        RemoteQueueOperationCommand(
            commandId = command.getString("command_id"),
            createdAtMillis = command.getLong("created_at"),
            queueId = payload.getString("queue_id"),
            profileId = payload.optionalNonBlankString("profile_id"),
            actorQq = payload.getString("actor_qq"),
            profileIdentityVerified = payload.optBoolean("profile_identity_verified", false),
            operation = RemoteQueueOperation.valueOf(payload.getString("operation")),
            source = RemoteQueueOperationSource.valueOf(
                payload.getString("operation_source")
            ),
            operationClient = payload.optionalNonBlankString("operation_client"),
            onSite = payload.optBoolean("on_site", false),
            machineId = payload.optionalNonBlankString("machine_id"),
            machineStableId = payload.optionalNonBlankString("machine_stable_id"),
            targetMachineId = payload.optionalNonBlankString("target_machine_id"),
            targetMachineStableId = payload.optionalNonBlankString(
                "target_machine_stable_id"
            ),
            registrationId = payload.optionalNonBlankString("registration_id"),
            preference = payload.optionalNonBlankString("preference")?.let {
                PlayPreference.valueOf(it)
            },
            expectedPosition = payload.optionalNonBlankString("expected_position")?.let {
                RemoteRegistrationPosition.valueOf(it)
            },
            expectedFixedPairId = payload.optionalNonBlankString("expected_fixed_pair_id"),
            expectedAbsenceStatus = payload.optionalNonBlankString(
                "expected_absence_status"
            )?.let(QueueAbsenceStatus::valueOf),
            expectedTemporaryAwaySkippedTurns = if (
                payload.has("expected_temporary_away_skipped_turns")
            ) {
                payload.getInt("expected_temporary_away_skipped_turns")
            } else {
                null
            },
            expectedPendingCheckIn = if (payload.has("expected_pending_check_in")) {
                payload.getBoolean("expected_pending_check_in")
            } else {
                null
            },
            machineConfigurationRevision = payload.optionalPositiveLong(
                "machine_configuration_revision"
            ),
            expectedRegistrationOrder = payload.optionalRegistrationOrder(
                "expected_registration_order"
            ),
            registrationOrder = payload.optionalRegistrationOrder("registration_order"),
            alsoQueuesAtPairedMachine = if (payload.has("also_queues_at_paired_machine")) {
                payload.getBoolean("also_queues_at_paired_machine")
            } else {
                null
            },
            allowsPassing = if (payload.has("allows_passing")) payload.getBoolean("allows_passing") else null,
            partnerRegistrationId = payload.optionalNonBlankString("partner_registration_id"),
            displayId = payload.optionalNonBlankString("display_id"),
            rememberPreference = payload.optBoolean("remember_preference", false)
        )
    }.getOrNull()?.takeIf(::isValidQueueOperationCommand)
}

private fun parsePlayerProfileDelete(command: JSONObject?): PlayerProfileDeleteCommand? {
    if (command == null || command.optString("type") != PROFILE_DELETE_COMMAND) return null
    val payload = command.optJSONObject("payload") ?: return null
    return runCatching {
        check(payload.optString("operation_source") == RemoteQueueOperationSource.MANAGEMENT_APP.name)
        PlayerProfileDeleteCommand(
            commandId = command.getString("command_id"),
            profileId = payload.getString("profile_id"),
            expectedUpdatedAtMillis = payload.getLong("expected_updated_at"),
            expectedRevision = payload.getLong("expected_profile_revision"),
            reason = payload.optionalNonBlankString("reason")
        )
    }.getOrNull()?.takeIf {
        isUuid(it.commandId) && isUuid(it.profileId) &&
            it.expectedUpdatedAtMillis > 0L && it.expectedRevision > 0L &&
            (it.reason == null || it.reason.codePointCount(0, it.reason.length) <= 200)
    }
}

private fun parseManagementQueueAction(
    command: JSONObject?
): ManagementQueueActionCommand? {
    if (
        command == null ||
        command.optString("type") != MANAGEMENT_QUEUE_ACTION_COMMAND
    ) return null
    val payload = command.optJSONObject("payload") ?: return null
    return runCatching {
        check(
            RemoteQueueOperationSource.valueOf(payload.getString("operation_source")) ==
                RemoteQueueOperationSource.MANAGEMENT_APP
        )
        ManagementQueueActionCommand(
            commandId = command.getString("command_id"),
            createdAtMillis = command.getLong("created_at"),
            queueId = payload.getString("queue_id"),
            queueRevision = payload.getLong("queue_revision"),
            machineConfigurationRevision = payload.getLong(
                "machine_configuration_revision"
            ),
            expectedPolicyRevision = payload.optionalNonNegativeLong(
                "expected_management_policy_revision"
            ),
            action = ManagementQueueAction.valueOf(payload.getString("action")),
            machineId = payload.getString("machine_id"),
            machineStableId = payload.getString("machine_stable_id"),
            expectedPlayingRegistrationIds = payload.getJSONArray(
                "expected_playing_registration_ids"
            ).registrationIds(),
            expectedWaitingPositionRegistrationIds = payload.getJSONArray(
                "expected_waiting_positions"
            ).registrationIdGroups(),
            registrationIds = payload.optJSONArray("registration_ids")
                ?.registrationIds().orEmpty(),
            profileId = payload.optionalNonBlankString("profile_id"),
            friendProfileId = payload.optionalNonBlankString("friend_profile_id"),
            displayId = payload.optionalNonBlankString("display_id"),
            preference = payload.optionalNonBlankString("preference")
                ?.let(PlayPreference::valueOf),
            targetMachineId = payload.optionalNonBlankString("target_machine_id"),
            targetMachineStableId = payload.optionalNonBlankString(
                "target_machine_stable_id"
            ),
            sourcePositionIndex = payload.optionalNonNegativeInt("source_position_index"),
            destinationPositionIndex = payload.optionalNonNegativeInt(
                "destination_position_index"
            ),
            desiredWaitingPositionRegistrationIds = payload.optJSONArray(
                "desired_waiting_positions"
            )?.registrationIdGroups(),
            desiredRegistrationOrder = payload.optJSONArray("desired_registration_order")
                ?.registrationIds(),
            noShowResolution = payload.optionalNonBlankString("no_show_resolution")
                ?.let(NoShowResolution::valueOf),
            startNextWhenPlayingBecomesEmpty = payload.optBoolean(
                "start_next_when_playing_becomes_empty",
                true
            ),
            advanceWhenPlayingEmpty = payload.optBoolean("advance_when_playing_empty", false),
            reason = payload.optionalNonBlankString("reason"),
            alsoQueuesAtPairedMachine = if (payload.has("also_queues_at_paired_machine")) {
                payload.getBoolean("also_queues_at_paired_machine")
            } else {
                null
            }
        )
    }.getOrNull()?.takeIf(::isValidManagementQueueActionCommand)
}

private fun JSONArray.registrationIds(): List<String> = buildList {
    repeat(length()) { index -> add(getString(index).trim()) }
}

private fun JSONArray.registrationIdGroups(): List<List<String>> = buildList {
    repeat(length()) { index -> add(getJSONArray(index).registrationIds()) }
}

private fun JSONObject.optionalNonNegativeInt(name: String): Int? =
    if (!has(name) || isNull(name)) null else getInt(name).also { require(it >= 0) }

private fun isValidManagementQueueActionCommand(
    command: ManagementQueueActionCommand
): Boolean {
    val publicIdPattern = Regex("[0-9a-f]{24}")
    val validMachineId = { value: String? ->
        value != null && value.matches(Regex("[A-Z][A-Z0-9_-]{0,7}"))
    }
    val validStableId = { value: String? ->
        value != null && value.matches(Regex("[0-9a-f]{32}"))
    }
    val validIds = { values: List<String> ->
        values.size <= 20 && values.distinct().size == values.size &&
            values.all(publicIdPattern::matches)
    }
    val validGroups = { groups: List<List<String>> ->
        groups.size <= 20 && groups.all { it.isNotEmpty() && it.size <= 2 && validIds(it) } &&
            validIds(groups.flatten())
    }
    if (
        !isUuid(command.commandId) ||
        !isUuid(command.queueId) ||
        command.createdAtMillis <= 0L ||
        command.queueRevision <= 0L ||
        command.machineConfigurationRevision <= 0L ||
        !validMachineId(command.machineId) ||
        !validStableId(command.machineStableId) ||
        !validIds(command.expectedPlayingRegistrationIds) ||
        command.expectedPlayingRegistrationIds.size > 2 ||
        !validGroups(command.expectedWaitingPositionRegistrationIds) ||
        !validIds(command.registrationIds) ||
        (command.profileId != null && !isUuid(command.profileId)) ||
        (command.friendProfileId != null && !isUuid(command.friendProfileId)) ||
        (command.displayId != null &&
            command.displayId.codePointCount(0, command.displayId.length) > 18) ||
        (command.reason != null && command.reason.codePointCount(0, command.reason.length) > 200) ||
        (command.targetMachineId == null) != (command.targetMachineStableId == null) ||
        (command.targetMachineId != null && !validMachineId(command.targetMachineId)) ||
        (command.targetMachineStableId != null && !validStableId(command.targetMachineStableId)) ||
        (command.sourcePositionIndex == null) != (command.destinationPositionIndex == null) ||
        command.desiredWaitingPositionRegistrationIds?.let { !validGroups(it) } == true ||
        command.desiredRegistrationOrder?.let { !validIds(it) } == true
    ) return false

    return when (command.action) {
        ManagementQueueAction.ADD_TEMPORARY_REGISTRATION ->
            command.registrationIds.isEmpty() && command.displayId != null &&
                command.profileId == null && command.friendProfileId == null
        ManagementQueueAction.ADD_PROFILE_REGISTRATION ->
            command.registrationIds.isEmpty() && command.profileId != null &&
                command.displayId == null && command.friendProfileId == null
        ManagementQueueAction.FINISH_ROUND,
        ManagementQueueAction.END_ROUND_ONLY,
        ManagementQueueAction.REMOVE_CURRENT_ROUND_AND_START_NEXT,
        ManagementQueueAction.ENTER_PLAYING_POSITION,
        ManagementQueueAction.RESTART_PLAYING_TIMER,
        ManagementQueueAction.RESTART_PENDING_CHECK_IN_TIMERS,
        ManagementQueueAction.RESTART_MACHINE_TIMERS -> command.registrationIds.isEmpty()
        ManagementQueueAction.CREATE_FIXED_PAIR -> command.registrationIds.size == 2
        ManagementQueueAction.CREATE_FIXED_PAIR_WITH_REGISTRATION ->
            command.registrationIds.size == 1 &&
                (command.friendProfileId != null || command.displayId != null)
        ManagementQueueAction.RELEASE_FIXED_PAIR -> command.registrationIds.size == 2
        ManagementQueueAction.RENAME_REGISTRATION ->
            command.registrationIds.size == 1 && command.displayId != null
        ManagementQueueAction.CLAIM_WITH_PLAYER_PROFILE ->
            command.registrationIds.size == 1 && command.profileId != null
        ManagementQueueAction.MARK_NO_SHOW ->
            command.registrationIds.isNotEmpty() && command.noShowResolution != null
        ManagementQueueAction.MOVE_WAITING_POSITION ->
            command.registrationIds.isEmpty() && command.sourcePositionIndex != null &&
                command.sourcePositionIndex != command.destinationPositionIndex
        ManagementQueueAction.REPLACE_WAITING_POSITIONS ->
            command.registrationIds.isEmpty() && command.desiredWaitingPositionRegistrationIds != null
        ManagementQueueAction.REPLACE_REGISTRATION_ORDER ->
            command.registrationIds.isEmpty() && command.desiredRegistrationOrder != null
        ManagementQueueAction.TRANSFER_REGISTRATIONS ->
            command.registrationIds.isNotEmpty() && command.targetMachineId != null &&
                command.targetMachineId != command.machineId
        ManagementQueueAction.CHANGE_PREFERENCE ->
            command.registrationIds.size == 1 && command.preference != null
        ManagementQueueAction.SET_PAIRED_MACHINE_QUEUEING ->
            command.registrationIds.size == 1 && command.alsoQueuesAtPairedMachine != null
        ManagementQueueAction.RETURN_PLAYING_TO_WAITING_FRONT,
        ManagementQueueAction.ADVANCE_TO_WAITING_POSITION,
        ManagementQueueAction.REMOVE_REGISTRATIONS -> command.registrationIds.isNotEmpty()
        ManagementQueueAction.MOVE_WAITING_REGISTRATION_INTO_CURRENT_ROUND,
        ManagementQueueAction.DEFER_ONE_ROUND,
        ManagementQueueAction.CANCEL_DEFER_ONE_ROUND,
        ManagementQueueAction.SKIP_ONE_TURN,
        ManagementQueueAction.CANCEL_SKIP_ONE_TURN,
        ManagementQueueAction.TEMPORARILY_LEAVE,
        ManagementQueueAction.CANCEL_TEMPORARY_LEAVE,
        ManagementQueueAction.CHECK_IN -> command.registrationIds.size == 1
    }
}

private fun parseMobileDeviceRegistration(
    command: JSONObject?
): MobileDeviceRegistrationCommand? {
    if (command == null || command.optString("type") != MOBILE_REGISTRATION_COMMAND) return null
    val payload = command.optJSONObject("payload") ?: return null
    val profileSource = payload.optJSONObject("profile") ?: return null
    return runCatching {
        val mode = profileSource.getString("mode")
        val completion = profileSource.optJSONObject("completion")?.let { source ->
            MobileProfileCompletion(
                qqNumber = source.getString("qq_number"),
                qqVisibility = QqVisibility.valueOf(source.getString("qq_visibility")),
                notificationPreferences = parseNotificationPreferences(source),
                setupVersion = source.getInt("setup_version")
            )
        }
        val newProfile = profileSource.optJSONObject("profile")?.let { source ->
            MobileNewPlayerProfile(
                nickname = source.getString("nickname").trim(),
                gender = PlayerGender.valueOf(source.getString("gender")),
                defaultPreference = ProfilePlayPreference.valueOf(
                    source.getString("default_preference")
                ),
                qqNumber = source.getString("qq_number"),
                qqVisibility = QqVisibility.valueOf(source.getString("qq_visibility")),
                notificationPreferences = parseNotificationPreferences(source),
                setupVersion = source.getInt("setup_version")
            )
        }
        MobileDeviceRegistrationCommand(
            commandId = command.getString("command_id"),
            createdAtMillis = command.getLong("created_at"),
            sessionId = payload.optionalNonBlankString("session_id"),
            queueId = payload.getString("queue_id"),
            machineId = payload.getString("machine_id"),
            machineStableId = payload.optionalNonBlankString("machine_stable_id"),
            actorQq = payload.getString("actor_qq"),
            preference = PlayPreference.valueOf(payload.getString("preference")),
            profileId = profileSource.getString("profile_id"),
            expectedProfileRevision = if (profileSource.isNull("expected_profile_revision")) {
                null
            } else {
                profileSource.optLong("expected_profile_revision").takeIf { it > 0L }
            },
            completion = completion,
            newProfile = newProfile,
            machineConfigurationRevision = payload.optionalPositiveLong(
                "machine_configuration_revision"
            ),
            alsoQueuesAtPairedMachine = if (payload.has("also_queues_at_paired_machine")) {
                payload.getBoolean("also_queues_at_paired_machine")
            } else {
                null
            },
            allowsPassing = if (payload.has("allows_passing")) payload.getBoolean("allows_passing") else null,
            rememberPreference = payload.optBoolean("remember_preference", false)
        ).also { parsed ->
            check((mode == "NEW") == (parsed.newProfile != null))
            check((mode == "EXISTING") == (parsed.newProfile == null))
            check(mode == "NEW" || parsed.expectedProfileRevision != null)
            check(mode == "EXISTING" || parsed.completion == null)
        }
    }.getOrNull()?.takeIf { parsed ->
        runCatching { UUID.fromString(parsed.commandId) }.isSuccess &&
            (parsed.sessionId == null ||
                runCatching { UUID.fromString(parsed.sessionId) }.isSuccess) &&
            runCatching { UUID.fromString(parsed.queueId) }.isSuccess &&
            runCatching { UUID.fromString(parsed.profileId) }.isSuccess &&
            parsed.createdAtMillis > 0L &&
            parsed.machineId.matches(Regex("[A-Z][A-Z0-9_-]{0,7}")) &&
            (parsed.machineStableId == null ||
                parsed.machineStableId.matches(Regex("[0-9a-f]{32}"))) &&
            isValidQqNumber(parsed.actorQq) &&
            parsed.actorQq.isNotBlank() &&
            parsed.completion?.let { completion ->
                isValidQqNumber(completion.qqNumber) &&
                    completion.qqNumber.isNotBlank() &&
                    completion.setupVersion >= CURRENT_PLAYER_PROFILE_SETUP_VERSION
            } != false &&
            parsed.newProfile?.let { profile ->
                profile.nickname.isNotBlank() &&
                    profile.nickname.codePointCount(0, profile.nickname.length) <= 18 &&
                    isValidQqNumber(profile.qqNumber) &&
                    profile.qqNumber.isNotBlank() &&
                    profile.setupVersion >= CURRENT_PLAYER_PROFILE_SETUP_VERSION
            } != false
    }
}

private fun parseNotificationPreferences(source: JSONObject): QueueNotificationPreferences =
    if (source.has("notify_turn")) {
        QueueNotificationPreferences(
            enabled = source.getBoolean("notification_enabled"),
            turn = source.getBoolean("notify_turn"),
            checkIn = source.getBoolean("notify_check_in"),
            registration = source.getBoolean("notify_registration"),
            venue = source.getBoolean("notify_venue")
        )
    } else {
        // Servers up to 1.1.0.
        QueueNotificationPreferences.fromOlder(
            enabled = source.getBoolean("notification_enabled"),
            queueChanges = source.getBoolean("notify_queue_changes"),
            playingPosition = source.getBoolean("notify_playing_position"),
            onlineCheckIn = source.getBoolean("notify_online_check_in"),
            absence = source.getBoolean("notify_absence"),
            machineStatus = source.getBoolean("notify_machine_status")
        )
    }

/** The same where a field may be missing: what was never said is as it was by default. */
private fun readNotificationPreferences(source: JSONObject): QueueNotificationPreferences =
    if (source.has("notify_turn")) {
        QueueNotificationPreferences(
            enabled = source.optBoolean("notification_enabled", true),
            turn = source.optBoolean("notify_turn", true),
            checkIn = source.optBoolean("notify_check_in", true),
            registration = source.optBoolean("notify_registration", true),
            venue = source.optBoolean("notify_venue", true)
        )
    } else {
        QueueNotificationPreferences.fromOlder(
            enabled = source.optBoolean("notification_enabled", true),
            queueChanges = source.optBoolean("notify_queue_changes", true),
            playingPosition = source.optBoolean("notify_playing_position", false),
            onlineCheckIn = source.optBoolean("notify_online_check_in", true),
            absence = source.optBoolean("notify_absence", true),
            machineStatus = source.optBoolean("notify_machine_status", false)
        )
    }

private fun JSONObject.optionalNonBlankString(name: String): String? =
    if (!has(name) || isNull(name)) null else optString(name).trim().takeIf { it.isNotEmpty() }

private fun JSONObject.optionalPositiveLong(name: String): Long? =
    if (!has(name) || isNull(name)) null else getLong(name).also { require(it > 0L) }

private fun JSONObject.optionalNonNegativeLong(name: String): Long? =
    if (!has(name) || isNull(name)) null else getLong(name).also { require(it >= 0L) }

private fun JSONObject.optionalRegistrationOrder(name: String): List<String>? {
    if (!has(name) || isNull(name)) return null
    val source = getJSONArray(name)
    return buildList {
        repeat(source.length()) {
            add(source.getString(it).trim())
        }
    }
}

private fun isValidQueueOperationCommand(command: RemoteQueueOperationCommand): Boolean {
    val validUuid = { value: String -> runCatching { UUID.fromString(value) }.isSuccess }
    val validProfileId = command.profileId == null || validUuid(command.profileId)
    val validMachineId = { value: String? ->
        value != null && value.matches(Regex("[A-Z][A-Z0-9_-]{0,7}"))
    }
    val validMachineStableId = { value: String? ->
        value == null || value.matches(Regex("[0-9a-f]{32}"))
    }
    val validRegistrationId = command.registrationId?.matches(Regex("[0-9a-f]{24}")) == true
    val validRegistrationOrder = { value: List<String>? ->
        value != null && value.size <= 20 &&
            value.distinct().size == value.size &&
            value.all { it.matches(Regex("[0-9a-f]{24}")) }
    }
    val hasExpectedContext = command.expectedPosition != null
    val validExpectedContext = !hasExpectedContext || (
        command.expectedAbsenceStatus != null &&
            command.expectedTemporaryAwaySkippedTurns?.let { it in 0..3 } == true &&
            command.expectedPendingCheckIn != null &&
            (command.expectedFixedPairId == null ||
                command.expectedFixedPairId.matches(Regex("[0-9a-f]{24}")))
        )
    if (
        !validUuid(command.commandId) ||
        !validUuid(command.queueId) ||
        !validProfileId ||
        (
            command.profileId == null &&
                command.source != RemoteQueueOperationSource.MANAGEMENT_APP
        ) ||
        command.createdAtMillis <= 0L ||
        (
            command.actorQq.isBlank() &&
                command.source != RemoteQueueOperationSource.MANAGEMENT_APP
        ) ||
        !isValidQqNumber(command.actorQq) ||
        !validMachineStableId(command.machineStableId) ||
        !validMachineStableId(command.targetMachineStableId) ||
        !validExpectedContext ||
        (
            command.source == RemoteQueueOperationSource.WEBSITE_REMOTE &&
                command.operation != RemoteQueueOperation.JOIN_QUEUE &&
                !command.profileIdentityVerified
            ) ||
        (
            command.profileIdentityVerified &&
                (
                    command.source != RemoteQueueOperationSource.WEBSITE_REMOTE ||
                        command.operation == RemoteQueueOperation.JOIN_QUEUE
                    )
            )
    ) return false

    if (
        command.source == RemoteQueueOperationSource.MANAGEMENT_APP &&
        command.profileIdentityVerified
    ) return false

    return when (command.operation) {
        RemoteQueueOperation.JOIN_QUEUE ->
            validMachineId(command.machineId) &&
                command.profileId != null &&
                command.targetMachineId == null && command.registrationId == null
        RemoteQueueOperation.TRANSFER_MACHINE ->
            validMachineId(command.machineId) && validMachineId(command.targetMachineId) &&
                validRegistrationId && command.preference == null
        RemoteQueueOperation.CHANGE_PLAY_PREFERENCE ->
            validMachineId(command.machineId) && validRegistrationId &&
                command.targetMachineId == null && command.preference != null
        RemoteQueueOperation.CHECK_IN ->
            validMachineId(command.machineId) && validRegistrationId &&
                command.targetMachineId == null && command.preference == null &&
                command.expectedPosition == RemoteRegistrationPosition.WAITING
        RemoteQueueOperation.CREATE_FIXED_PAIR ->
            validMachineId(command.machineId) && validRegistrationId &&
                command.targetMachineId == null && command.preference == null &&
                command.partnerRegistrationId?.matches(Regex("[0-9a-f]{24}")) == true &&
                command.partnerRegistrationId != command.registrationId
        RemoteQueueOperation.RENAME_REGISTRATION ->
            validMachineId(command.machineId) && validRegistrationId &&
                command.targetMachineId == null && command.preference == null &&
                !command.displayId.isNullOrBlank()
        RemoteQueueOperation.CREATE_REGISTRATION ->
            validMachineId(command.machineId) &&
                command.profileId != null &&
                command.targetMachineId == null && command.registrationId == null
        RemoteQueueOperation.REORDER_QUEUE ->
            command.source == RemoteQueueOperationSource.MANAGEMENT_APP &&
                command.profileId == null &&
                validMachineId(command.machineId) &&
                command.targetMachineId == null &&
                command.registrationId == null &&
                command.preference == null &&
                command.expectedPosition == null &&
                validRegistrationOrder(command.expectedRegistrationOrder) &&
                validRegistrationOrder(command.registrationOrder) &&
                command.expectedRegistrationOrder!!.toSet() == command.registrationOrder!!.toSet()
        else ->
            validMachineId(command.machineId) && validRegistrationId &&
                command.targetMachineId == null && command.preference == null
    }
}

internal class QueueEndpointException(
    val statusCode: Int,
    val serverMessage: String?
) : Exception("Queue endpoint returned HTTP $statusCode")

internal fun shouldRetryMobileSessionWithoutStableMachineId(
    statusCode: Int,
    serverMessage: String?
): Boolean = statusCode == 400 && serverMessage?.trim() == "移动设备登记会话参数不完整"

internal fun queuePublishFailureDetail(error: Throwable): String = when (error) {
    is QueueEndpointException -> error.serverMessage
        ?: "服务器返回 HTTP ${error.statusCode}。"
    is SocketTimeoutException -> "连接服务器超时。"
    is UnknownHostException -> "无法解析服务器地址。"
    is SSLException -> "无法建立安全连接，请检查设备时间或服务器证书。"
    is ConnectException -> "无法连接服务器。"
    is SocketException -> if (error.message?.contains("EPERM") == true) {
        "设备系统拒绝了应用联网，请检查应用联网权限。"
    } else {
        "网络连接被设备中断。"
    }
    else -> "同步请求未能完成。"
}

internal fun queueServerErrorMessage(responseBody: String): String? = runCatching {
    JSONObject(responseBody).optString("error").trim().takeIf(String::isNotEmpty)
}.getOrNull()

private fun requireSuccessfulResponse(
    connection: HttpURLConnection,
    maximumErrorBodyLength: Int = 4_096
) {
    val responseCode = connection.responseCode
    if (responseCode !in 200..299) {
        val serverMessage = connection.errorStream?.bufferedReader(Charsets.UTF_8)
            ?.use { reader -> reader.readText().take(maximumErrorBodyLength) }
            ?.let(::queueServerErrorMessage)
        throw QueueEndpointException(responseCode, serverMessage)
    }
}

internal class QueueCloudSyncController(
    private val scope: CoroutineScope,
    private val publisher: QueueStatePublisher,
    initiallyEnabled: Boolean = true,
    private val onStatusChange: (QueueCloudSyncStatus) -> Unit
) {
    private val updates = Channel<QueuePublishPayload>(Channel.CONFLATED)
    private val publishMutex = Mutex()
    @Volatile
    private var enabled = initiallyEnabled
    private var publishJob: Job? = null
    private var latestSubmittedPayload: QueuePublishPayload? = null
    private var lastSuccessfulAtMillis: Long? = null
    private var retryStartedAtMillis: Long? = null
    private var lastErrorAtMillis: Long? = null
    private var lastSyncMode = QueueSyncMode.UNSPECIFIED

    init {
        if (enabled && publisher.isConfigured) startPublishLoop()
    }

    fun setEnabled(enabled: Boolean) {
        if (this.enabled == enabled) return
        this.enabled = enabled
        if (!enabled) {
            publishJob?.cancel()
            publishJob = null
            latestSubmittedPayload = null
            retryStartedAtMillis = null
            while (updates.tryReceive().isSuccess) {
                // Discard states queued before synchronization became unavailable.
                // In particular, a payload prepared for one verified venue must
                // never be revived by refresh() after another endpoint is selected.
            }
            onStatusChange(
                QueueCloudSyncStatus(
                    phase = QueueCloudSyncPhase.DISABLED,
                    lastSuccessfulAtMillis = lastSuccessfulAtMillis,
                    lastErrorAtMillis = lastErrorAtMillis,
                    syncMode = lastSyncMode
                )
            )
            return
        }

        if (!publisher.isConfigured) {
            onStatusChange(QueueCloudSyncStatus(QueueCloudSyncPhase.NOT_CONFIGURED))
            return
        }
        onStatusChange(
            QueueCloudSyncStatus(
                phase = QueueCloudSyncPhase.CONFIGURED,
                lastSuccessfulAtMillis = lastSuccessfulAtMillis,
                retryStartedAtMillis = retryStartedAtMillis,
                lastErrorAtMillis = lastErrorAtMillis,
                syncMode = lastSyncMode
            )
        )
        startPublishLoop()
    }

    fun submit(
        state: PersistedQueueState,
        auditLogs: List<AuditLogEntry> = emptyList(),
        displaySettings: QueuePublicDisplaySettings = QueuePublicDisplaySettings(),
        playerProfiles: List<PlayerProfile> = emptyList(),
        installationIdentity: TerminalInstallationIdentity? = null
    ) {
        if (!enabled) return
        if (!publisher.isConfigured) {
            onStatusChange(QueueCloudSyncStatus(QueueCloudSyncPhase.NOT_CONFIGURED))
            return
        }
        val payload = QueuePublishPayload(
            state,
            auditLogs,
            displaySettings,
            playerProfiles,
            installationIdentity
        )
        latestSubmittedPayload = payload
        startPublishLoop()
        updates.trySend(payload)
    }

    fun refresh() {
        if (!enabled || !publisher.isConfigured) return
        val payload = latestSubmittedPayload ?: return
        startPublishLoop()
        updates.trySend(payload)
    }

    /**
     * Wait until a publish that was already handed to the publisher has finished.
     * This is used before sending the final disabled snapshot so a cancelled,
     * in-flight request cannot arrive after the disabled snapshot and re-enable
     * remote operations on the old server.
     */
    suspend fun awaitIdle() {
        publishMutex.withLock { }
    }

    /**
     * Run a one-off publish in the same critical section as the regular
     * publish loop. Callers use this for state transitions that must not race
     * with a newly enabled publish loop.
     */
    suspend fun <T> withPublishLock(block: suspend () -> T): T =
        publishMutex.withLock { block() }

    private fun startPublishLoop() {
        if (publishJob?.isActive == true || !enabled || !publisher.isConfigured) return
        publishJob = scope.launch { publishLoop() }
    }

    private suspend fun publishLoop() {
        var latestPayload: QueuePublishPayload? = null
        var waitBeforeNextPublishMillis = 0L
        var retryDelayMillis = INITIAL_RETRY_MILLIS

        while (currentCoroutineContext().isActive && enabled) {
            if (latestPayload == null) {
                latestPayload = updates.receive()
            } else if (waitBeforeNextPublishMillis > 0L) {
                val updatedState = withTimeoutOrNull(waitBeforeNextPublishMillis) {
                    updates.receive()
                }
                if (updatedState != null) latestPayload = updatedState
            }

            waitBeforeNextPublishMillis = 0L
            while (true) {
                val newerState = updates.tryReceive().getOrNull() ?: break
                latestPayload = newerState
            }

            val payloadToPublish = latestPayload ?: continue
            if (!enabled) return
            val result = coroutineScope {
                val slowSyncIndicator = launch {
                    delay(SYNCING_INDICATOR_DELAY_MILLIS)
                    if (enabled) {
                        onStatusChange(
                            QueueCloudSyncStatus(
                                phase = QueueCloudSyncPhase.SYNCING,
                                lastSuccessfulAtMillis = lastSuccessfulAtMillis,
                                retryStartedAtMillis = retryStartedAtMillis,
                                lastErrorAtMillis = lastErrorAtMillis,
                                syncMode = payloadToPublish.displaySettings.syncMode
                            )
                        )
                    }
                }
                try {
                    publishMutex.withLock {
                        publisher.publish(
                            payloadToPublish.state,
                            payloadToPublish.auditLogs,
                            payloadToPublish.displaySettings,
                            payloadToPublish.playerProfiles,
                            payloadToPublish.installationIdentity
                        )
                    }
                } finally {
                    slowSyncIndicator.cancel()
                }
            }
            when (result) {
                QueuePublishResult.Success -> {
                    if (!enabled) return
                    lastSuccessfulAtMillis = System.currentTimeMillis()
                    retryStartedAtMillis = null
                    lastSyncMode = payloadToPublish.displaySettings.syncMode
                    retryDelayMillis = INITIAL_RETRY_MILLIS
                    waitBeforeNextPublishMillis = HEARTBEAT_INTERVAL_MILLIS
                    onStatusChange(
                        QueueCloudSyncStatus(
                            phase = QueueCloudSyncPhase.SYNCED,
                            lastSuccessfulAtMillis = lastSuccessfulAtMillis,
                            lastErrorAtMillis = lastErrorAtMillis,
                            syncMode = lastSyncMode
                        )
                    )
                }

                is QueuePublishResult.Failure -> {
                    if (!enabled) return
                    val failedAtMillis = System.currentTimeMillis()
                    if (retryStartedAtMillis == null) retryStartedAtMillis = failedAtMillis
                    lastErrorAtMillis = failedAtMillis
                    waitBeforeNextPublishMillis = retryDelayMillis
                    retryDelayMillis = (retryDelayMillis * 2).coerceAtMost(MAX_RETRY_MILLIS)
                    onStatusChange(
                        QueueCloudSyncStatus(
                            phase = QueueCloudSyncPhase.WAITING_TO_RETRY,
                            lastSuccessfulAtMillis = lastSuccessfulAtMillis,
                            retryStartedAtMillis = retryStartedAtMillis,
                            lastErrorAtMillis = lastErrorAtMillis,
                            retryDetail = result.detail,
                            syncMode = payloadToPublish.displaySettings.syncMode
                        )
                    )
                }
            }
        }
    }

    private companion object {
        const val HEARTBEAT_INTERVAL_MILLIS = 30_000L
        const val SYNCING_INDICATOR_DELAY_MILLIS = 500L
        const val INITIAL_RETRY_MILLIS = 2_000L
        const val MAX_RETRY_MILLIS = 60_000L
    }
}

internal fun buildQueueSyncSnapshot(
    state: PersistedQueueState,
    terminalId: String,
    capturedAtMillis: Long,
    auditLogs: List<AuditLogEntry> = emptyList(),
    displaySettings: QueuePublicDisplaySettings = QueuePublicDisplaySettings(),
    playerProfiles: List<PlayerProfile> = emptyList(),
    schemaVersion: Int = CURRENT_SCHEMA_VERSION,
    venueId: String? = null,
    terminalName: String? = null
): JSONObject = buildPublicQueueSnapshot(
    state = state,
    terminalId = terminalId,
    capturedAtMillis = capturedAtMillis,
    auditLogs = auditLogs,
    displaySettings = displaySettings,
    schemaVersion = schemaVersion,
    venueId = venueId,
    terminalName = terminalName
).apply {
    put("schema_version", schemaVersion)
    val syncableProfiles = playerProfilesForCloudSync(playerProfiles)
    val profilesById = syncableProfiles.associateBy(PlayerProfile::id)
    put(
        "private_player_profiles",
        JSONArray().apply {
            syncableProfiles.forEach { profile ->
                put(
                    JSONObject().apply {
                        put("profile_id", profile.id)
                        if (schemaVersion >= 8) {
                            put("public_player_id", profile.publicPlayerId ?: JSONObject.NULL)
                            put(
                                "avatar_url",
                                normalizePlayerAvatarReference(profile.avatarReference)
                                    ?: JSONObject.NULL
                            )
                        }
                        put("nickname", profile.nickname)
                        put("gender", profile.gender.name)
                        put("default_preference", profile.defaultPreference.name)
                        put(
                            "qq_number",
                            profile.normalizedQqNumber()
                                ?.takeIf(::isValidQqNumber)
                                ?: JSONObject.NULL
                        )
                        put("usage_count", profile.usageCount)
                        put("last_used_at", profile.lastUsedAtMillis ?: JSONObject.NULL)
                        if (schemaVersion >= 8) {
                            put(
                                "recent_usage_at",
                                JSONArray(
                                    normalizeRecentUsageTimestamps(
                                        profile.recentUsageAtMillis,
                                        profile.lastUsedAtMillis
                                    )
                                )
                            )
                        }
                        put("qq_visibility", profile.qqVisibility.name)
                        put("notification_enabled", profile.notificationPreferences.enabled)
                        put("notify_turn", profile.notificationPreferences.turn)
                        put("notify_check_in", profile.notificationPreferences.checkIn)
                        put("notify_registration", profile.notificationPreferences.registration)
                        put("notify_venue", profile.notificationPreferences.venue)
                        // The same in the five switches servers up to 1.1.0 and the Bot know.
                        put("notify_queue_changes", profile.notificationPreferences.registration)
                        put("notify_playing_position", profile.notificationPreferences.turn)
                        put("notify_online_check_in", profile.notificationPreferences.checkIn)
                        put("notify_absence", profile.notificationPreferences.registration)
                        put("notify_machine_status", profile.notificationPreferences.venue)
                        if (schemaVersion >= 8) {
                            put("web_account_bound", profile.webAccountBound)
                            put("terminal_editing_allowed", profile.terminalEditingAllowed)
                            put("visited_venues_public", profile.visitedVenuesPublic)
                            put("web_profile_revision", profile.webProfileRevision)
                        }
                        put("setup_version", profile.setupVersion)
                        put("profile_revision", profile.revision)
                        put("created_at", profile.createdAtMillis)
                        put("updated_at", profile.updatedAtMillis)
                        // Only ever sent as true: the server keeps it once it has been set.
                        if (profile.pairedMachineQueueingIntroduced) {
                            put("paired_machine_queueing_introduced", true)
                        }
                        // The last answer to the passing tick box; the website starts from it.
                        put("last_allows_passing", profile.lastAllowsPassing)
                        // Like the flag above: only ever sent as true.
                        if (profile.passingIntroduced) {
                            put("passing_introduced", true)
                        }
                        // Sent once known; the server keeps its own when a terminal leaves it out.
                        if (profile.lastJoinedMachineStableId != null && profile.lastJoinedAtMillis != null) {
                            put("last_joined_machine", profile.lastJoinedMachineStableId)
                            put("last_joined_at", profile.lastJoinedAtMillis)
                        }
                    }
                )
            }
        }
    )
    put(
        "private_player_contacts",
        JSONArray().apply {
            val contactsByRegistrationKey = linkedMapOf<Int, AuditPlayerContact>()
            state.machines.values.asSequence()
                .flatMap { machine -> machine.queue.allRegistrations.asSequence() }
                .forEach { registration ->
                    val profileId = registration.playerProfileId ?: return@forEach
                    val qqNumber = profilesById[profileId]
                        ?.normalizedQqNumber()
                        ?.takeIf(::isValidQqNumber)
                        ?: return@forEach
                    contactsByRegistrationKey[registration.key] = AuditPlayerContact(
                        registrationKey = registration.key,
                        profileId = profileId,
                        qqNumber = qqNumber
                    )
                }
            auditLogs.asSequence()
                .filter { event ->
                    event.queueId == state.queueId && event.publicEventType != null
                }
                .sortedByDescending(AuditLogEntry::timestampMillis)
                .take(MAX_PUBLIC_EVENTS_PER_SNAPSHOT)
                .flatMap { it.affectedPlayerContacts.asSequence() }
                .mapNotNull { contact ->
                    if (contact.registrationKey <= 0 || contact.profileId.isBlank()) {
                        return@mapNotNull null
                    }
                    val currentQqNumber = profilesById[contact.profileId]
                        ?.normalizedQqNumber()
                        ?.takeIf(::isValidQqNumber)
                        ?: return@mapNotNull null
                    contact.copy(qqNumber = currentQqNumber)
                }
                .forEach { contact ->
                    contactsByRegistrationKey.putIfAbsent(contact.registrationKey, contact)
                }
            contactsByRegistrationKey.values
                .take(MAX_PRIVATE_CONTACTS_PER_SNAPSHOT)
                .forEach { contact ->
                    put(JSONObject().apply {
                        put(
                            "registration_id",
                            publicRegistrationId(state.queueId, contact.registrationKey)
                        )
                        put("profile_id", contact.profileId)
                        put("qq_number", contact.qqNumber)
                    })
                }
        }
    )
}

internal fun playerProfilesForCloudSync(profiles: List<PlayerProfile>): List<PlayerProfile> {
    val normalized = profiles.mapNotNull { profile ->
        val nickname = profile.nickname.trim().takeCodePointsForSync(18)
        if (!isValidUuidForSync(profile.id) || nickname.isBlank()) return@mapNotNull null
        profile.copy(
            nickname = nickname,
            avatarReference = normalizePlayerAvatarReference(profile.avatarReference),
            qqNumber = profile.normalizedQqNumber()?.takeIf(::isValidQqNumber),
            usageCount = profile.usageCount.coerceAtLeast(0),
            lastUsedAtMillis = profile.lastUsedAtMillis?.takeIf { it > 0L },
            recentUsageAtMillis = normalizeRecentUsageTimestamps(
                profile.recentUsageAtMillis,
                profile.lastUsedAtMillis
            ),
            setupVersion = profile.setupVersion.coerceAtLeast(0),
            revision = profile.revision.coerceAtLeast(1L),
            createdAtMillis = profile.createdAtMillis.coerceAtLeast(1L),
            updatedAtMillis = profile.updatedAtMillis.coerceAtLeast(1L)
        )
    }
    val newestById = normalized.groupBy(PlayerProfile::id).mapValues { (_, matches) ->
        matches.maxBy(PlayerProfile::updatedAtMillis)
    }
    val newestByNickname = newestById.values
        .groupBy { it.nickname.lowercase(Locale.ROOT) }
        .mapValues { (_, matches) -> matches.maxBy(PlayerProfile::updatedAtMillis) }
    val deduplicated = normalized.filter { profile ->
        newestById[profile.id] === profile &&
            newestByNickname[profile.nickname.lowercase(Locale.ROOT)] === profile
    }
    val duplicateQqNumbers = deduplicated.asSequence()
        .mapNotNull(PlayerProfile::normalizedQqNumber)
        .groupingBy { it }
        .eachCount()
        .filterValues { count -> count > 1 }
        .keys
    return deduplicated.map { profile ->
        if (profile.normalizedQqNumber() in duplicateQqNumbers) {
            profile.copy(qqNumber = null)
        } else {
            profile
        }
    }
}

private fun isValidUuidForSync(value: String): Boolean = runCatching {
    UUID.fromString(value)
}.isSuccess

private fun String.takeCodePointsForSync(maximum: Int): String =
    if (codePointCount(0, length) <= maximum) {
        this
    } else {
        substring(0, offsetByCodePoints(0, maximum))
    }

internal fun buildPublicQueueSnapshot(
    state: PersistedQueueState,
    terminalId: String,
    capturedAtMillis: Long,
    auditLogs: List<AuditLogEntry> = emptyList(),
    displaySettings: QueuePublicDisplaySettings = QueuePublicDisplaySettings(),
    schemaVersion: Int = CURRENT_SCHEMA_VERSION,
    venueId: String? = null,
    terminalName: String? = null
): JSONObject = JSONObject().apply {
    require(schemaVersion in LEGACY_SCHEMA_VERSION..CURRENT_SCHEMA_VERSION)
    put("schema_version", schemaVersion)
    put("queue_id", state.queueId)
    put("revision", state.revision)
    put(
        "machine_configuration_revision",
        displaySettings.machineConfigurationRevision.coerceAtLeast(1L)
    )
    put("captured_at", capturedAtMillis)
    put(
        "registration_open",
        state.registrationOpen && !displaySettings.businessHours.closingGracePeriod
    )
    put("website_remote_enabled", displaySettings.websiteRemoteEnabled)
    // The remote operations this terminal can carry out, so that the server and the website
    // offer none that it would have to drop.
    put("supported_queue_operations", JSONArray(RemoteQueueOperation.entries.map { it.name }))
    // SET_ALLOWS_PASSING is also accepted for a member of a fixed pair (one choice for both).
    put("fixed_pair_passing_supported", true)
    // 1.1.0: this terminal shows the on-site codes and checks in an online registration whose
    // player read one (S7, design T1, T2).
    put("on_site_code_supported", true)
    // The events say what the players concerned are told (player_notices), in four kinds.
    put("player_notices_supported", true)
    // How long an online registration may wait for its check-in, and how many turns it may miss
    // before it is removed. Terminals without this remove it after 30 minutes or at its first turn.
    put(
        "online_check_in",
        JSONObject()
            .put("minutes", ONLINE_REGISTRATION_CHECK_IN_MINUTES)
            .put("skipped_turns", ONLINE_REGISTRATION_UNSIGNED_SKIPPED_TURNS)
            // Checked in by scanning; 已到场 is left only while the server cannot be reached.
            .put("scan", true)
    )
    put("onebot_sync_enabled", displaySettings.oneBotSyncEnabled)
    put("management_policy_supported", displaySettings.managementPolicySupported)
    put("management_app_bound", displaySettings.managementAppBound)
    put(
        "management_policy_revision",
        displaySettings.managementPolicyRevision.coerceAtLeast(0L)
    )
    put("management_settings_supported", displaySettings.managementSettingsSupported)
    put(
        "management_settings_revision",
        displaySettings.managementSettingsRevision.coerceAtLeast(0L)
    )
    put("show_common_play_preview", displaySettings.showCommonPlayPreview)
    put("registration_control_open", state.registrationOpen)
    put("business_hours_settings", displaySettings.businessHoursSettings.toVenueSettingsJson())
    put(
        "management_policy",
        JSONObject().apply {
            put("allow_online_registration", displaySettings.allowOnlineRegistration)
            put("allow_defer_one_round", displaySettings.allowDeferOneRound)
            put("allow_temporary_leave", displaySettings.allowTemporaryLeave)
            put("onebot_sync_enabled", displaySettings.oneBotSyncEnabled)
        }
    )
    put(
        "queue_rules",
        JSONObject().apply {
            put("allow_defer_one_round", displaySettings.allowDeferOneRound)
            put("allow_temporary_leave", displaySettings.allowTemporaryLeave)
            put("allow_online_registration", displaySettings.allowOnlineRegistration)
        }
    )
    put(
        "business_hours",
        JSONObject().apply {
            put("enabled", displaySettings.businessHours.enabled)
            put("outside", displaySettings.businessHours.outsideBusinessHours)
            put("closing_soon", displaySettings.businessHours.closingSoon)
            put("closing_grace", displaySettings.businessHours.closingGracePeriod)
            put("closes_at", displaySettings.businessHours.closesAtMillis ?: JSONObject.NULL)
            put(
                "registration_closes_at",
                displaySettings.businessHours.registrationClosesAtMillis ?: JSONObject.NULL
            )
        }
    )
    put(
        "terminal",
        JSONObject().apply {
            put("id", terminalId)
            if (schemaVersion >= 8 && !terminalName.isNullOrBlank()) {
                put("name", terminalName.trim())
            }
            put("online", true)
            put("app_version", BuildConfig.VERSION_NAME)
            // The build number, which the update check compares; /api/versions shows it.
            put("app_build", BuildConfig.VERSION_CODE)
            put("last_seen_at", capturedAtMillis)
        }
    )
    if (schemaVersion >= 8 && !venueId.isNullOrBlank()) {
        put("venue", JSONObject().apply { put("id", venueId) })
    }
    val configuredMachineIds = state.configuredMachineIds
    val usedGroupIds = configuredMachineIds.mapTo(linkedSetOf(), displaySettings::machineGroupId)
    val configuredGroups = displaySettings.machineGroups.filter { it.id in usedGroupIds }
        .ifEmpty { DEFAULT_MACHINE_GROUPS }
    val configuredGroupIds = configuredGroups.mapTo(mutableSetOf()) { it.id }
    val effectiveDefaultGroupId = displaySettings.defaultMachineGroupId
        .takeIf(configuredGroupIds::contains)
        ?: configuredGroups.first().id
    put(
        "machine_groups",
        JSONArray().apply {
            configuredGroups.forEach { group ->
                put(
                    JSONObject().apply {
                        put("id", group.id)
                        put("name", normalizeMachineGroupName(group.name, length()))
                    }
                )
            }
        }
    )
    put("default_machine_group_id", effectiveDefaultGroupId)
    displaySettings.pairedMachineQueueSettings?.let { settings ->
        put(
            "paired_machine_queue_settings",
            JSONObject().apply {
                put("enabled", settings.enabled)
                put(
                    "pairs",
                    JSONArray().apply {
                        settings.pairs.forEach { (first, second) ->
                            put(JSONArray().apply { put(first); put(second) })
                        }
                    }
                )
            }
        )
    }
    val pairedMachines = PairedMachinePublication.create(
        state = state,
        displaySettings = displaySettings,
        capturedAtMillis = capturedAtMillis
    )
    // At background priority, and never at the same time as the terminal's own estimate.
    val waitEstimates = onWaitEstimateThread { publicWaitEstimates(state, displaySettings, capturedAtMillis) }
    // The registrations that enter a playing position next, which the player app reminds
    // (即将轮到, docs/plans/player-app-design.md 3.6). Asked as ending a round asks it, so
    // the reminder names the same group the terminal then lets in; a stopped machine has none.
    // With them the online registrations still to check in whose turn comes with that group:
    // the app tells those to check in before it does (即将轮到，请尽快签到).
    val nextGroupKeys = configuredMachineIds.flatMapTo(mutableSetOf()) { machineId ->
        val machine = state.machine(machineId)
        when {
            !machine.status.isOperational -> emptySet()
            pairedMachines != null -> pairedMachines.nextWaitingGroupKeys(machineId.name)
            else -> (machine.queue.nextWaitingGroup() + machine.queue.unsignedRegistrationsReachedNext())
                .mapTo(mutableSetOf()) { it.key }
        }
    }
    put(
        "machines",
        JSONObject().apply {
            configuredMachineIds.forEach { machineId ->
                val machine = state.machine(machineId)
                val configuration = displaySettings.machineConfiguration(machineId)
                put(
                    machineId.name,
                    buildPublicMachine(
                    pairedMachines = pairedMachines,
                    waitEstimates = waitEstimates,
                    nextGroupKeys = nextGroupKeys,
                    queueId = state.queueId,
                    machineId = machineId.name,
                    machineName = publicMachineName(
                        configuration.remark,
                        DEFAULT_MACHINE_REMARKS.getValue(machineId),
                        machineId.name,
                        schemaVersion
                    ),
                    queue = machine.queue,
                    status = machine.status,
                    configuration = configuration,
                    showCommonPlayPreview = displaySettings.showCommonPlayPreview,
                    capturedAtMillis = capturedAtMillis
                ).apply {
                    put("stable_id", displaySettings.machineStableId(machineId))
                    put("group_id", displaySettings.machineGroupId(machineId))
                }
                )
            }
        }
    )
    put(
        "recent_events",
        JSONArray().apply {
            // The newest events first: what the older ones told was uploaded with them long since,
            // and the whole upload must stay well under the server's 1 MiB.
            var playerNoticesLeft = MAX_PLAYER_NOTICES_PER_SNAPSHOT
            auditLogs.asSequence()
                .filter { event ->
                    event.queueId == state.queueId && event.publicEventType != null
                }
                .sortedByDescending(AuditLogEntry::timestampMillis)
                .take(MAX_PUBLIC_EVENTS_PER_SNAPSHOT)
                .forEach { event ->
                    val playerNotices = event.playerNotices
                        .take(minOf(playerNoticesLeft, MAX_PLAYER_NOTICES_PER_EVENT))
                    playerNoticesLeft -= playerNotices.size
                    put(
                        buildPublicQueueEvent(
                            state.queueId,
                            event.copy(playerNotices = playerNotices),
                            displaySettings,
                            schemaVersion
                        )
                    )
                }
        }
    )
}

private fun publicMachineName(
    remark: String,
    fallback: String,
    machineId: String,
    schemaVersion: Int
): String {
    val separator = if (schemaVersion >= 8) "·" else " · "
    return "${normalizeMachineRemark(remark, fallback)}${separator}机台 $machineId"
}

private fun machineNameForSchema(value: String, machineId: String, schemaVersion: Int): String {
    val compacted = compactAppMiddleDotSpacing(value)
    if (schemaVersion >= 8) return compacted
    val compactSuffix = "·机台 $machineId"
    return if (compacted.endsWith(compactSuffix)) {
        "${compacted.removeSuffix(compactSuffix)} · 机台 $machineId"
    } else {
        compacted
    }
}

private fun buildPublicQueueEvent(
    queueId: String,
    event: AuditLogEntry,
    displaySettings: QueuePublicDisplaySettings,
    schemaVersion: Int
): JSONObject {
    val machineId = event.category.name.removePrefix("MACHINE_")
        .takeIf { it != event.category.name }
    val machine = machineId?.let { value ->
        MachineId.entries.firstOrNull { it.name == value }
    }
    val machineStableId = machine?.let { machineIdValue ->
        event.machineStableId ?: displaySettings.machineStableId(machineIdValue)
    }
    val machineName = machine?.let { machineIdValue ->
        event.machineName ?: publicMachineName(
            remark = displaySettings.machineRemark(machineIdValue),
            fallback = DEFAULT_MACHINE_REMARKS.getValue(machineIdValue),
            machineId = machineIdValue.name,
            schemaVersion = schemaVersion
        )
    }
    return JSONObject().apply {
        put("event_id", event.id)
        put("occurred_at", event.timestampMillis)
        put("type", event.publicEventType?.name ?: PublicQueueEventType.OTHER.name)
        put(
            "notification_categories",
            JSONArray().apply {
                event.notificationCategories
                    .sortedBy(PublicQueueNotificationCategory::name)
                    .forEach { put(it.name) }
            }
        )
        put(
            "machine_id",
            machineId ?: JSONObject.NULL
        )
        put("machine_stable_id", machineStableId ?: JSONObject.NULL)
        put(
            "machine_name",
            machineName
                ?.let { machineNameForSchema(it, machineId.orEmpty(), schemaVersion) }
                ?.takeCodePointsForSync(MAX_PUBLIC_EVENT_TITLE_LENGTH)
                ?: JSONObject.NULL
        )
        put(
            "title",
            compactAppMiddleDotSpacing(event.title)
                .takeCodePointsForSync(MAX_PUBLIC_EVENT_TITLE_LENGTH)
        )
        put(
            "detail",
            compactAppMiddleDotSpacing(event.detail)
                .takeCodePointsForSync(MAX_PUBLIC_EVENT_DETAIL_LENGTH)
        )
        put("operation_source", event.source.name)
        put(
            "registration_ids",
            JSONArray().apply {
                event.affectedRegistrationKeys.distinct().forEach { registrationKey ->
                    put(publicRegistrationId(queueId, registrationKey))
                }
            }
        )
        if (event.playerNotices.isNotEmpty()) {
            put(
                "player_notices",
                JSONArray().apply {
                    event.playerNotices.forEach { notice ->
                        put(
                            JSONObject().apply {
                                put(
                                    "registration_id",
                                    notice.registrationKey?.let { publicRegistrationId(queueId, it) }
                                        ?: JSONObject.NULL
                                )
                                put("kind", notice.kind.name)
                                put("category", notice.kind.category.name)
                                put("topic", notice.kind.topic)
                                put(
                                    "title",
                                    compactAppMiddleDotSpacing(notice.title)
                                        .takeCodePointsForSync(MAX_PUBLIC_EVENT_TITLE_LENGTH)
                                )
                                put(
                                    "text",
                                    compactAppMiddleDotSpacing(notice.text)
                                        .takeCodePointsForSync(MAX_PUBLIC_EVENT_DETAIL_LENGTH)
                                )
                                notice.laterText?.let { laterText ->
                                    put(
                                        "later_text",
                                        compactAppMiddleDotSpacing(laterText)
                                            .takeCodePointsForSync(MAX_PUBLIC_EVENT_DETAIL_LENGTH)
                                    )
                                }
                                put("quiet", notice.quiet)
                            }
                        )
                    }
                }
            )
        }
    }
}

/** The wait estimates of every configured machine, as the terminal shows them. */
internal fun publicWaitEstimates(
    state: PersistedQueueState,
    displaySettings: QueuePublicDisplaySettings,
    capturedAtMillis: Long
): WaitEstimator.Result {
    val machineIds = state.configuredMachineIds
    val partners = displaySettings.machinePartners.filter { (machineId, partnerId) ->
        machineId in machineIds && partnerId in machineIds
    }
    return WaitEstimator.estimate(
        state = QueueEngineState(
            queues = machineIds.associateTo(linkedMapOf()) { machineId ->
                machineId.name to state.machine(machineId).queue
            },
            pairedMachineOrders = buildMap {
                machineIds.forEach { machineId ->
                    val order = state.machine(machineId).pairedOrder
                    if (order.isNotEmpty()) put(machineId.name, order)
                }
            },
            pairedArrangements = state.pairedArrangements
        ),
        policy = QueueEnginePolicy(
            machineStatuses = machineIds.associate { machineId ->
                machineId.name to state.machine(machineId).status
            },
            machineCapacities = machineIds.associate { machineId ->
                machineId.name to displaySettings.machineConfiguration(machineId).capacity
            },
            maxRegistrationsPerMachine = 20,
            machinePartners = partners.entries.associate { (machineId, partnerId) ->
                machineId.name to partnerId.name
            },
            pairedArrangementRules = PairedArrangementRules()
        ),
        durations = machineIds.associate { machineId ->
            val configuration = displaySettings.machineConfiguration(machineId)
            machineId.name to PairedMachineForecast.RoundDurations(
                soloMillis = configuration.soloRoundMinutes * 60_000L,
                sharedMillis = configuration.sharedRoundMinutes * 60_000L
            )
        },
        nowMillis = capturedAtMillis
    )
}

/**
 * What a snapshot needs to know about machines whose registrations queue at both machines of a
 * pair: which machines are paired, and where and when each registration is expected to play.
 */
private class PairedMachinePublication(
    private val state: QueueEngineState,
    private val policy: QueueEnginePolicy,
    private val durations: Map<String, PairedMachineForecast.RoundDurations>,
    private val nowMillis: Long
) {
    // As the terminal's screen: a preview whose count is paused stays shown.
    val forecast: PairedMachineForecast.Result =
        PairedMachineForecast.displayForecast(state, policy, durations, nowMillis)

    fun pairedMachineId(machineId: String): String? =
        PairedMachineForecast.pairedMachineId(state, policy, machineId)

    /**
     * The waiting order of [machineId] including registrations of the other machine that are
     * expected to play here first, with the keys of those registrations; null when there are none.
     */
    fun waitingWithPreviews(machineId: String): Pair<MachineQueue, Set<Int>>? =
        PairedMachineForecast.displayQueue(state, policy, machineId, forecast)
            .takeIf { (_, previewKeys) -> previewKeys.isNotEmpty() }

    /**
     * Registrations of [machineId] that may be moved to the other machine at any moment: the
     * waiting positions show each on its own, as the terminal does (1.0.0 list item 11).
     */
    fun standAloneKeys(machineId: String): Set<Int> =
        PairedMachineForecast.displayQueue(state, policy, machineId, forecast).first.displayStandAloneKeys

    /** What the player of a waiting registration is told about a coming arrangement. */
    fun arrangementOutlook(registrationKey: Int): PairedArrangementOutlook? =
        QueueEngine.pairedArrangementOutlook(state, policy, registrationKey)

    /**
     * Who enters the playing position of [machineId] next, counting registrations of the other
     * machine of a pair that may be arranged there: the question ending the round asks.
     */
    fun nextWaitingGroupKeys(machineId: String): Set<Int> =
        (
            QueueEngine.nextWaitingGroup(state, policy, machineId, nowMillis) +
                QueueEngine.unsignedRegistrationsReachedNext(state, policy, machineId, nowMillis)
            ).mapTo(mutableSetOf()) { it.key }

    companion object {
        fun create(
            state: PersistedQueueState,
            displaySettings: QueuePublicDisplaySettings,
            capturedAtMillis: Long
        ): PairedMachinePublication? {
            val machineIds = state.configuredMachineIds
            val partners = displaySettings.machinePartners.filter { (machineId, partnerId) ->
                machineId in machineIds && partnerId in machineIds
            }
            if (partners.isEmpty()) return null
            return PairedMachinePublication(
                state = QueueEngineState(
                    queues = machineIds.associateTo(linkedMapOf()) { machineId ->
                        machineId.name to state.machine(machineId).queue
                    },
                    pairedMachineOrders = buildMap {
                        machineIds.forEach { machineId ->
                            val order = state.machine(machineId).pairedOrder
                            if (order.isNotEmpty()) put(machineId.name, order)
                        }
                    },
                    pairedArrangements = state.pairedArrangements
                ),
                policy = QueueEnginePolicy(
                    machineStatuses = machineIds.associate { machineId ->
                        machineId.name to state.machine(machineId).status
                    },
                    machineCapacities = machineIds.associate { machineId ->
                        machineId.name to displaySettings.machineConfiguration(machineId).capacity
                    },
                    maxRegistrationsPerMachine = 20,
                    machinePartners = partners.entries.associate { (machineId, partnerId) ->
                        machineId.name to partnerId.name
                    },
                    // The same rules as on the terminal: the forecast only expects a
                    // registration at the other machine once a preview announces it.
                    pairedArrangementRules = PairedArrangementRules()
                ),
                durations = machineIds.associate { machineId ->
                    val configuration = displaySettings.machineConfiguration(machineId)
                    machineId.name to PairedMachineForecast.RoundDurations(
                        soloMillis = configuration.soloRoundMinutes * 60_000L,
                        sharedMillis = configuration.sharedRoundMinutes * 60_000L
                    )
                },
                nowMillis = capturedAtMillis
            )
        }
    }
}

private fun buildPublicMachine(
    pairedMachines: PairedMachinePublication?,
    waitEstimates: WaitEstimator.Result,
    nextGroupKeys: Set<Int> = emptySet(),
    queueId: String,
    machineId: String,
    machineName: String,
    queue: MachineQueue,
    status: MachineStatus,
    configuration: MachineConfiguration,
    showCommonPlayPreview: Boolean,
    capturedAtMillis: Long
): JSONObject {
    val includeCommonPlayPreview = showCommonPlayPreview &&
        status.isOperational &&
        configuration.capacity == 2
    // As the terminal shows it: a registration that may be moved to the other machine at any
    // moment takes a waiting position of its own (1.0.0 list item 11, 2026-11-28).
    val standAloneKeys = pairedMachines
        ?.takeIf { status.isOperational }
        ?.standAloneKeys(machineId)
        .orEmpty()
    val waitingProjection = queue.copy(displayStandAloneKeys = standAloneKeys).waitingProjection(
        includeCommonPlayPreview = includeCommonPlayPreview
    ).positions
    // Waits come from the estimate over all machines (docs/plans/wait-estimate-2026-11.md):
    // registered players are shown an early value, marked when a move between the machines of a
    // pair may make it wrong.
    val pairedMachineId = pairedMachines?.pairedMachineId(machineId)
    fun positionWaits(positions: List<Set<Int>>, arrivingHere: Set<Int> = emptySet()): List<WaitEstimator.Estimate?> =
        if (!status.isOperational) {
            positions.map { null }
        } else {
            positions.map { keys -> waitEstimates.positionEstimate(keys, arrivingHere) }
        }
    val waitingKeys = waitingProjection.map { position -> position.registrations.map { it.key }.toSet() }
    val waitingEstimates = positionWaits(waitingKeys)
    // No position later than the times at this machine of those behind it (hereEstimate).
    val waitingMinutes = WaitEstimator.displayMinutesInOrder(
        waitingEstimates,
        waitingKeys.map { keys -> if (status.isOperational) waitEstimates.hereEstimate(keys) else null }
    )
    fun commonPlayPreviewJson(preview: Registration?): Any = preview?.let {
        JSONObject().apply {
            put("registration_id", publicRegistrationId(queueId, preview.key))
            put("display_id", preview.displayId)
        }
    } ?: JSONObject.NULL
    val waitingWithPreviews = pairedMachines
        ?.takeIf { pairedMachineId != null && status.isOperational }
        ?.waitingWithPreviews(machineId)
    return JSONObject().apply {
        put("id", machineId)
        put("name", machineName)
        put("remark", configuration.remark)
        put(
            "configuration",
            JSONObject().apply {
                put("game_type", configuration.gameType.name)
                put(
                    "custom_game_type",
                    configuration.customGameType.takeIf {
                        configuration.gameType == MachineGameType.OTHER
                    } ?: JSONObject.NULL
                )
                put("server", configuration.server.name)
                put(
                    "custom_server",
                    configuration.customServer.takeIf {
                        configuration.server == MachineServer.OTHER
                    } ?: JSONObject.NULL
                )
                put(
                    "game_version",
                    configuration.gameVersion.takeIf { configuration.showGameVersion }
                        ?: JSONObject.NULL
                )
                put("game_version_visible", configuration.showGameVersion)
                put("capacity", configuration.capacity)
                put("solo_round_minutes", configuration.soloRoundMinutes)
                put("shared_round_minutes", configuration.sharedRoundMinutes)
            }
        )
        put("operational", status.isOperational)
        put("stop_reason", status.stopReason?.name ?: JSONObject.NULL)
        put("stop_reason_detail", status.stopReasonDetail ?: JSONObject.NULL)
        put("stopped_at", status.stoppedAtMillis ?: JSONObject.NULL)
        put(
            "playing_started_at",
            queue.playingStartedAtMillis.takeIf { status.isOperational } ?: JSONObject.NULL
        )
        put("registration_count", queue.registrationCount)
        put("waiting_position_count", waitingProjection.size)
        // On the queue as the page shows it: with previews of the other machine the website draws
        // paired_waiting_positions, where a preview that takes the place leaves nobody passing
        // (maintainer, 2026-11-27); the terminal's own labels do the same.
        val projectedPasses = (waitingWithPreviews?.first ?: queue).projectedPasses()
        put(
            "new_registration_estimated_wait_minutes",
            if (status.isOperational && queue.registrationCount < 20) {
                waitEstimates.newRegistrationWaitMillis[machineId]
                    ?.let { WaitEstimator.displayMinutes(it, roundDown = false) }
                    ?: JSONObject.NULL
            } else {
                JSONObject.NULL
            }
        )
        put(
            "playing",
            JSONArray().apply {
                queue.playing.forEach { registration ->
                    put(
                        buildPublicRegistration(
                            queueId,
                            registration,
                            passingOverKeys = registration.passedOverKeys
                        )
                    )
                }
            }
        )
        put(
            "waiting_positions",
            JSONArray().apply {
                waitingProjection.forEachIndexed { index, position ->
                    val registrations = position.registrations
                    val registrationKeys = registrations.map { it.key }.toSet()
                    put(
                        JSONObject().apply {
                            put("index", index + 1)
                            put("position_id", publicPositionId(queueId, registrationKeys))
                            put("fixed_pair", registrations.size == 2 && registrations.all {
                                it.fixedPartnerKey != null && it.fixedPartnerKey in registrationKeys
                            })
                            put(
                                "estimated_wait_minutes",
                                waitingMinutes[index] ?: JSONObject.NULL
                            )
                            put(
                                "estimated_wait_uncertain",
                                waitingMinutes[index] != null && waitingEstimates[index]?.uncertain == true
                            )
                            // An uncertain wait far from the wait if nobody is moved: the
                            // minutes if nobody is moved, which clients show on their own line
                            // with the condition 系统未在两台机台之间安排登记时. Absent otherwise.
                            val upperMinutes = WaitEstimator.rangeUpperMinutes(
                                waitingMinutes[index],
                                waitingEstimates[index]?.uncertain == true,
                                waitEstimates.waitIfNobodyMoves(registrationKeys)
                            )
                            upperMinutes?.let { put("estimated_wait_upper_minutes", it) }
                            put(
                                "registrations",
                                JSONArray().apply {
                                    registrations.forEach { registration ->
                                        put(
                                            buildPublicRegistration(
                                                queueId,
                                                registration,
                                                pairedMachines?.arrangementOutlook(registration.key),
                                                passingOverKeys = projectedPasses[registration.key].orEmpty(),
                                                nextGroup = registration.key in nextGroupKeys
                                            ).apply {
                                                // A member of a shared position can have a different wait.
                                                val own = if (status.isOperational && registrations.size == 2) {
                                                    shownPositionWait(waitEstimates, waitingKeys, setOf(registration.key))
                                                } else {
                                                    null
                                                }
                                                if (own != null && (
                                                        own.minutes != waitingMinutes[index] ||
                                                            own.uncertain != waitingEstimates[index]?.uncertain ||
                                                            own.upperMinutes != upperMinutes
                                                    )
                                                ) {
                                                    put("own_estimated_wait_minutes", own.minutes)
                                                    put("own_estimated_wait_uncertain", own.uncertain)
                                                    own.upperMinutes?.let {
                                                        put("own_estimated_wait_upper_minutes", it)
                                                    }
                                                }
                                                // The wait if it stays at this machine, which the
                                                // dialog of its preview at the other machine sets
                                                // beside its own (2026-11-28); sent only where the
                                                // two differ. Older terminals leave both out.
                                                if (status.isOperational && registration.alsoQueuesAtPairedMachine) {
                                                    val ownWait = shownPositionWait(
                                                        waitEstimates,
                                                        waitingKeys,
                                                        setOf(registration.key)
                                                    )
                                                    val here = shownWaitHere(waitEstimates, waitingKeys, registration.key)
                                                    if (here != null && ownWait != null && (
                                                            here.minutes != ownWait.minutes ||
                                                                here.uncertain != ownWait.uncertain
                                                        )
                                                    ) {
                                                        put("estimated_wait_here_minutes", here.minutes)
                                                        put("estimated_wait_here_uncertain", here.uncertain)
                                                    }
                                                }
                                                // The earlier time for when the pending online
                                                // registrations ahead do not check in.
                                                onlineMissingWaitMinutes(
                                                    waitEstimates.earlierIfOnlineMissing[registration.key],
                                                    own?.minutes ?: waitingMinutes[index]
                                                )?.let { put("wait_minutes_if_online_missing", it) }
                                            }
                                        )
                                    }
                                }
                            )
                            put(
                                "common_play_preview",
                                commonPlayPreviewJson(position.commonPlayPreview)
                            )
                        }
                    )
                }
            }
        )
        put("paired_machine_id", pairedMachineId ?: JSONObject.NULL)
        // The waiting order as players should see it when registrations of the other machine
        // are expected to play here first. Those registrations stay listed in full under their
        // own machine and are only referred to here.
        put(
            "paired_waiting_positions",
            waitingWithPreviews?.let { (displayQueue, previewKeys) ->
                JSONArray().apply {
                    val pairedPositions = displayQueue.waitingProjection(
                        includeCommonPlayPreview = includeCommonPlayPreview
                    ).positions
                    val pairedKeys = pairedPositions.map { position -> position.registrations.map { it.key }.toSet() }
                    val pairedEstimates = positionWaits(pairedKeys, previewKeys)
                    // Capped by the times at this machine, as waiting_positions is; a preview's
                    // time here is its own (review 2026-11-27).
                    val pairedMinutes = WaitEstimator.displayMinutesInOrder(
                        pairedEstimates,
                        pairedKeys.map { keys -> if (status.isOperational) waitEstimates.hereEstimate(keys, previewKeys) else null }
                    )
                    pairedPositions.forEachIndexed { index, position ->
                        val registrationKeys = position.registrations.map { it.key }.toSet()
                        put(
                            JSONObject().apply {
                                put("index", index + 1)
                                put("position_id", publicPositionId(queueId, registrationKeys))
                                put(
                                    "estimated_wait_minutes",
                                    pairedMinutes[index] ?: JSONObject.NULL
                                )
                                put(
                                    "estimated_wait_uncertain",
                                    pairedMinutes[index] != null && pairedEstimates[index]?.uncertain == true
                                )
                                put(
                                    "registrations",
                                    JSONArray().apply {
                                        position.registrations.forEach { registration ->
                                            put(
                                                JSONObject().apply {
                                                    put(
                                                        "registration_id",
                                                        publicRegistrationId(
                                                            queueId,
                                                            registration.key
                                                        )
                                                    )
                                                    put(
                                                        "paired_place_preview",
                                                        registration.key in previewKeys
                                                    )
                                                }
                                            )
                                        }
                                    }
                                )
                                put(
                                    "common_play_preview",
                                    commonPlayPreviewJson(position.commonPlayPreview)
                                )
                            }
                        )
                    }
                }
            } ?: JSONObject.NULL
        )
    }
}

private fun buildPublicRegistration(
    queueId: String,
    registration: Registration,
    arrangementOutlook: PairedArrangementOutlook? = null,
    /**
     * The registrations this one passes over: in the playing position the pass of this round,
     * in the waiting order the pass the positions on screen show (docs/plans/solo-pass-plan-2026-11.md).
     */
    passingOverKeys: List<Int> = emptyList(),
    /** A waiting registration of the group that enters a playing position next. */
    nextGroup: Boolean = false
): JSONObject =
    JSONObject().apply {
        put("registration_id", publicRegistrationId(queueId, registration.key))
        if (registration.letsOthersPass) put("allows_passing", true)
        // Only sent when true, as allows_passing; older servers ignore the field.
        if (nextGroup) put("next_group", true)
        if (passingOverKeys.isNotEmpty()) {
            put("passing_over", JSONArray(passingOverKeys.map { publicRegistrationId(queueId, it) }))
        }
        put("display_id", registration.displayId)
        put("preference", registration.preference.name)
        put(
            "deferred_once",
            registration.absenceStatus == QueueAbsenceStatus.DEFER_ONE_ROUND
        )
        put(
            "temporarily_away",
            registration.absenceStatus == QueueAbsenceStatus.TEMPORARILY_AWAY
        )
        put("skips_one_turn", registration.absenceStatus == QueueAbsenceStatus.SKIP_ONE_TURN)
        put("temporary_away_skipped_turns", registration.publishedTemporaryAwaySkippedTurns)
        // 暂缓一次 is grey until the registration has played a round; a checked-in online
        // registration that has not played cannot be postponed at all (2026-11-25).
        put("defer_one_round_used", registration.deferOneRoundUsed)
        put("online_registration_not_played", registration.mustBeRemovedWhenAbsent)
        // 线上登记，已签到: shown among the facts of a registration, as in the terminal's menu.
        if (registration.wasOnlineRegistration && !registration.requiresOnSiteCheckIn) {
            put("online_registration_checked_in", true)
        }
        put("fixed_pair", registration.fixedPartnerKey != null)
        put(
            "fixed_pair_id",
            registration.fixedPartnerKey?.let { partnerKey ->
                publicPositionId(queueId, setOf(registration.key, partnerKey))
            } ?: JSONObject.NULL
        )
        put("no_show_count", registration.noShowCount)
        put("last_no_show_action_was_defer", registration.lastNoShowActionWasDefer)
        put("online_registration_pending_check_in", registration.requiresOnSiteCheckIn)
        put("also_queues_at_paired_machine", registration.alsoQueuesAtPairedMachine)
        if (registration.skipsPairedMachineThisRound) {
            put("skips_paired_machine_this_round", true)
        }
        // A preview at the other machine announces that this registration may be moved there,
        // and from when on; the time is left out while the count is held.
        if (arrangementOutlook != null) {
            put("paired_arrangement_announced", true)
            arrangementOutlook.notBeforeMillis?.let { put("paired_arrangement_not_before", it) }
        }
        put("registration_type", if (registration.isTemporary) "TEMPORARY" else "PLAYER_PROFILE")
        put("created_at", registration.createdAtMillis)
        put(
            "online_check_in_started_at",
            registration.onSiteCheckInStartedAtMillis ?: registration.createdAtMillis
        )
        put("last_played_at", registration.lastPlayedAtMillis ?: JSONObject.NULL)
    }

internal fun publicRegistrationId(queueId: String, registrationKey: Int): String =
    stablePublicId("registration:$queueId:$registrationKey")

internal fun publicPositionId(queueId: String, registrationKeys: Set<Int>): String =
    stablePublicId("position:$queueId:${registrationKeys.sorted().joinToString(",")}")

private fun stablePublicId(value: String): String = MessageDigest.getInstance("SHA-256")
    .digest(value.toByteArray(Charsets.UTF_8))
    .take(12)
    .joinToString("") { byte -> "%02x".format(byte) }

internal data class TerminalRuntimeIdentity(
    val terminalId: String,
    val instanceId: String,
    val instanceGeneration: Long,
    /** The test everything sent with this identity belongs to; null for the venue's own data. */
    val testSessionId: String? = null
)

internal fun HttpURLConnection.setTerminalIdentityHeaders(identity: TerminalRuntimeIdentity) {
    setRequestProperty("X-Device-ID", identity.terminalId)
    setRequestProperty("X-Terminal-Instance-ID", identity.instanceId)
    setRequestProperty(
        "X-Terminal-Instance-Generation",
        identity.instanceGeneration.toString()
    )
    identity.testSessionId?.let { setRequestProperty(TEST_SYNC_HEADER, it) }
}

/**
 * Keep the protocol boundary in one place.  Venue identity is a schema-8
 * field; legacy requests must not send it, because old servers may reject
 * unknown headers and must continue to receive the schema-7 shape.
 */
internal fun HttpURLConnection.setQueueSchemaHeaders(
    schemaVersion: Int,
    venueId: String?
) {
    setRequestProperty("X-Queue-Schema-Version", schemaVersion.toString())
    queueVenueHeaderValue(schemaVersion, venueId)?.let { value ->
        setRequestProperty("X-Queue-Venue-ID", value)
    }
}

internal fun queueVenueHeaderValue(schemaVersion: Int, venueId: String?): String? =
    venueId?.trim()?.takeIf {
        schemaVersion >= CURRENT_SCHEMA_VERSION && it.isNotEmpty()
    }

internal class LocalTerminalIdentity(context: Context) {
    private val testSessionId = context.testSyncSessionId()
    private val preferences = context.applicationContext.getSharedPreferences(
        "terminal_identity",
        Context.MODE_PRIVATE
    )

    fun getOrCreateRuntimeIdentity(): TerminalRuntimeIdentity =
        terminalRuntimeIdentity().copy(testSessionId = testSessionId)

    private fun terminalRuntimeIdentity(): TerminalRuntimeIdentity = synchronized(identityLock) {
        activeRuntimeIdentity?.let { return@synchronized it }
        val terminalId = preferences.getString(KEY_TERMINAL_ID, null)
            ?.takeIf(::isValidUuid)
            ?: UUID.randomUUID().toString()
        val previousGeneration = preferences.getLong(KEY_INSTANCE_GENERATION, 0L)
            .coerceIn(0L, Long.MAX_VALUE - 1L)
        val instanceGeneration = previousGeneration + 1L
        preferences.edit()
            .putString(KEY_TERMINAL_ID, terminalId)
            .putLong(KEY_INSTANCE_GENERATION, instanceGeneration)
            .commit()
        TerminalRuntimeIdentity(
            terminalId = terminalId,
            instanceId = UUID.randomUUID().toString(),
            instanceGeneration = instanceGeneration
        ).also { activeRuntimeIdentity = it }
    }

    private fun isValidUuid(value: String): Boolean = runCatching {
        UUID.fromString(value)
    }.isSuccess

    private companion object {
        const val KEY_TERMINAL_ID = "id"
        const val KEY_INSTANCE_GENERATION = "instance_generation"
        val identityLock = Any()

        @Volatile
        var activeRuntimeIdentity: TerminalRuntimeIdentity? = null
    }
}

internal const val CURRENT_SCHEMA_VERSION = 8
internal const val LEGACY_SCHEMA_VERSION = 7
private val UNSUPPORTED_SCHEMA_MESSAGES = setOf(
    "不支持的队列数据版本",
    "不支持的队列协议版本"
)
private const val MAX_PUBLIC_EVENTS_PER_SNAPSHOT = 200
private const val MAX_PLAYER_NOTICES_PER_EVENT = 200
private const val MAX_PLAYER_NOTICES_PER_SNAPSHOT = 400
private const val MAX_PRIVATE_CONTACTS_PER_SNAPSHOT = 600
private const val MAX_PUBLIC_EVENT_TITLE_LENGTH = 120
private const val MAX_PUBLIC_EVENT_DETAIL_LENGTH = 2_000
private const val NETWORK_TIMEOUT_MILLIS = 8_000

/**
 * The count of missed turns as other parties are told it: the real count, at all times. It used
 * to be told only while the registration was temporarily away or would skip one turn, so the
 * website could not say “已轮空 2 次，这次将是第 3 次” before the player confirmed, as the
 * terminal does (2026-11-28). A server from before that day refuses a snapshot that carries
 * the count otherwise: the server is updated before the terminal.
 */
internal val Registration.publishedTemporaryAwaySkippedTurns: Int
    get() = temporaryAwaySkippedTurns
