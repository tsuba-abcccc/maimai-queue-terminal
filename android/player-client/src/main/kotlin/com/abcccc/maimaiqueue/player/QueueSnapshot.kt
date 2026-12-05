package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import java.time.Instant
import java.time.ZoneId

/**
 * The public queue as the website's queue page shows it: how a snapshot of the server
 * (GET /api/queue-status) becomes machines, positions and registrations, and the words written
 * beside them. Word for word public-site/src/queue/queueSnapshot.js; QueuePageParityTest holds
 * the two together, so change both in the same piece of work. The names are the module's, without
 * the `queue` prefix it uses to tell its functions from the page's.
 */
object QueueSnapshot {
    /** A snapshot older than this is shown as out of date. */
    const val SNAPSHOT_STALE_AFTER = 90_000L
    val SUPPORTED_MACHINE_IDS: List<String> = "ABCDEFGHIJ".map(Char::toString)
    const val DEFAULT_MACHINE_GROUP_ID = "00000000000000000000000000000001"

    val defaultMachineDefinitions: List<MachineDefinition> = SUPPORTED_MACHINE_IDS.mapIndexed { index, id ->
        MachineDefinition(
            id = id,
            name = when (index) {
                0 -> "左侧·机台 A"
                1 -> "右侧·机台 B"
                2 -> "中间左侧·机台 C"
                3 -> "中间右侧·机台 D"
                else -> "第 ${index + 1} 台·机台 $id"
            }
        )
    }

    private val INTERNAL_ID = Regex("^[0-9a-f]{32}$")
    private val QQ_NUMBER = Regex("^\\d{5,12}$")

    // ----------------------------------------------------------------------------------------
    // Reading a snapshot

    fun createEmptyMachine(definition: MachineDefinition): QueueMachine {
        val configuration = MachineConfigurations.normalize(null, definition)
        return QueueMachine(
            id = definition.id,
            name = definition.name,
            stableId = definition.stableId ?: defaultMachineStableId(definition.id),
            groupId = definition.groupId ?: DEFAULT_MACHINE_GROUP_ID,
            remark = configuration.remark,
            configuration = configuration,
            capacity = configuration.capacity,
            synced = false,
            operational = true,
            stopReason = null,
            stopReasonDetail = null,
            playingStartedAt = null,
            playing = emptyList(),
            waitingPositions = emptyList(),
            registrationCount = 0,
            pairedMachineId = null
        )
    }

    fun defaultMachineStableId(machineId: String): String {
        val index = SUPPORTED_MACHINE_IDS.indexOf(machineId)
        return maxOf(1, index + 1).toString(16).padStart(32, '0')
    }

    fun normalizeInternalId(value: Any?): String? {
        val id = jsTrim(jsString(jsOr(value, ""))).lowercase()
        return id.takeIf(INTERNAL_ID::matches)
    }

    /** `parseDate`: milliseconds, or seconds below 10^12 as older terminals sent them. */
    fun parseDate(value: Long?): Long? {
        if (value == null) return null
        val millis = if (value < 1_000_000_000_000L) value * 1000 else value
        return millis.takeIf { kotlin.math.abs(it) <= 8_640_000_000_000_000L }
    }

    fun toNonNegativeInteger(value: Any?): Long? {
        if (value == null || value == JSONObject.NULL || value == "") return null
        if (value is Int || value is Long) return maxOf(0L, (value as Number).toLong())
        val number = jsNumber(value)
        if (number.isNaN() || number.isInfinite()) return null
        return maxOf(0.0, kotlin.math.truncate(number)).toLong()
    }

    private fun toMinutes(value: Any?): Int? = toNonNegativeInteger(value)?.let { minOf(it, Int.MAX_VALUE.toLong()).toInt() }

    fun normalizeQqNumber(value: Any?): String? {
        val qqNumber = (value as? String)?.let(::jsTrim).orEmpty()
        return qqNumber.takeIf(QQ_NUMBER::matches)
    }

    fun normalizeRegistration(source: Any?, index: Int): QueueRegistration {
        if (source is String || source is Number) {
            return QueueRegistration(displayId = jsString(source), registrationId = null, preference = "SOLO")
        }
        val s = source as? JSONObject ?: JSONObject()
        val displayId = s.either("display_id", "displayId")
        val ownUncertain = s.either("own_estimated_wait_uncertain", "ownEstimatedWaitUncertain") == true
        return QueueRegistration(
            displayId = jsString(jsOr(displayId, "登记 ${index + 1}")),
            registrationId = s.either("registration_id", "registrationId") as? String,
            preference = jsString(jsOr(s.value("preference"), "SOLO")).uppercase(),
            deferredOnce = s.flag("deferred_once") || s.flag("deferredOnce"),
            skipsOneTurn = s.flag("skips_one_turn") || s.flag("skipsOneTurn"),
            temporarilyAway = s.flag("temporarily_away") || s.flag("temporarilyAway"),
            temporaryAwaySkippedTurns = toMinutes(
                s.either("temporary_away_skipped_turns", "temporaryAwaySkippedTurns")
            ) ?: 0,
            fixedPair = s.flag("fixed_pair") || s.flag("fixedPair"),
            fixedPairId = s.either("fixed_pair_id", "fixedPairId") as? String,
            noShowCount = toMinutes(s.either("no_show_count", "noShowCount")) ?: 0,
            lastNoShowActionWasDefer = s.flag("last_no_show_action_was_defer") || s.flag("lastNoShowActionWasDefer"),
            onlineRegistrationPendingCheckIn =
                s.flag("online_registration_pending_check_in") || s.flag("onlineRegistrationPendingCheckIn"),
            onlineRegistrationCheckedIn =
                s.flag("online_registration_checked_in") || s.flag("onlineRegistrationCheckedIn"),
            alsoQueuesAtPairedMachine =
                s.flag("also_queues_at_paired_machine") || s.flag("alsoQueuesAtPairedMachine"),
            skipsPairedMachineThisRound =
                s.flag("skips_paired_machine_this_round") || s.flag("skipsPairedMachineThisRound"),
            pairedArrangementAnnounced =
                s.flag("paired_arrangement_announced") || s.flag("pairedArrangementAnnounced"),
            pairedArrangementNotBefore =
                toNonNegativeInteger(s.either("paired_arrangement_not_before", "pairedArrangementNotBefore")),
            registrationType = jsString(
                jsOr(s.value("registration_type"), s.value("registrationType"), "TEMPORARY")
            ).uppercase(),
            qqNumber = normalizeQqNumber(s.either("qq_number", "qqNumber")),
            createdAt = jsTime(s.either("created_at", "createdAt")),
            onlineCheckInStartedAt = jsTime(s.either("online_check_in_started_at", "onlineCheckInStartedAt")),
            lastPlayedAt = jsTime(s.either("last_played_at", "lastPlayedAt")),
            waitMinutesIfOnlineMissing =
                toMinutes(s.either("wait_minutes_if_online_missing", "waitMinutesIfOnlineMissing")),
            ownEstimatedWaitMinutes = toMinutes(s.either("own_estimated_wait_minutes", "ownEstimatedWaitMinutes")),
            ownEstimatedWaitUncertain = ownUncertain,
            ownEstimatedWaitUpperMinutes = if (ownUncertain) {
                toMinutes(s.either("own_estimated_wait_upper_minutes", "ownEstimatedWaitUpperMinutes"))
            } else {
                null
            },
            estimatedWaitHereMinutes = toMinutes(s.either("estimated_wait_here_minutes", "estimatedWaitHereMinutes")),
            estimatedWaitHereUncertain =
                s.either("estimated_wait_here_uncertain", "estimatedWaitHereUncertain") == true,
            allowsPassing = s.flag("allows_passing") || s.flag("allowsPassing"),
            passingOver = normalizeRegistrationIds(s.either("passing_over", "passingOver"))
        )
    }

    fun normalizeRegistrationIds(value: Any?): List<String> =
        value.asArray()?.items()?.mapNotNull { (it as? String)?.takeIf(String::isNotEmpty) }.orEmpty()

    fun normalizePosition(source: Any?, index: Int): QueuePosition {
        val objectSource = source as? JSONObject
        val registrationsSource = source as? JSONArray ?: objectSource?.value("registrations")
        val registrations = registrationsSource.asArray()?.items()
            ?.mapIndexed { registrationIndex, item -> normalizeRegistration(item, registrationIndex) }
            .orEmpty()
        val fixedPair = objectSource?.flag("fixed_pair") == true || objectSource?.flag("fixedPair") == true ||
            (registrations.size == 2 && registrations.all { it.fixedPair })
        val estimatedWaitMinutes = toMinutes(objectSource?.either("estimated_wait_minutes", "estimatedWaitMinutes"))
        val capacitySource = objectSource?.obj("configuration")?.value("capacity") ?: objectSource?.value("capacity")
        return QueuePosition(
            registrations = if (fixedPair) registrations.map { it.copy(fixedPair = true) } else registrations,
            fixedPair = fixedPair,
            estimatedWaitMinutes = estimatedWaitMinutes,
            estimatedWaitUncertain = normalizeEstimatedWaitUncertain(objectSource, estimatedWaitMinutes),
            estimatedWaitUpperMinutes = normalizeEstimatedWaitUpperMinutes(objectSource, estimatedWaitMinutes),
            capacity = if (jsNumber(capacitySource) == 1.0) 1 else 2,
            positionId = objectSource?.either("position_id", "positionId") as? String,
            commonPlayPreview = normalizeCommonPlayPreview(objectSource?.either("common_play_preview", "commonPlayPreview")),
            index = index
        )
    }

    /**
     * The terminal marks an estimate as possibly inaccurate when the system may move
     * registrations between the two machines of a pair; the minutes are then the earliest time.
     */
    fun normalizeEstimatedWaitUncertain(source: JSONObject?, estimatedWaitMinutes: Int?): Boolean =
        estimatedWaitMinutes != null && source?.either("estimated_wait_uncertain", "estimatedWaitUncertain") == true

    /** Beside an uncertain wait only: the wait if the system arranges nobody between the machines. */
    fun normalizeEstimatedWaitUpperMinutes(source: JSONObject?, estimatedWaitMinutes: Int?): Int? {
        if (!normalizeEstimatedWaitUncertain(source, estimatedWaitMinutes)) return null
        return toMinutes(source?.either("estimated_wait_upper_minutes", "estimatedWaitUpperMinutes"))
    }

    fun normalizeCommonPlayPreview(source: Any?): CommonPlayPreview? {
        val preview = source as? JSONObject ?: return null
        val displayId = jsTrim(jsString(preview.either("display_id", "displayId") ?: ""))
        if (displayId.isEmpty()) return null
        return CommonPlayPreview(registrationId = preview.either("registration_id", "registrationId") as? String, displayId = displayId)
    }

    fun normalizeMachine(definition: MachineDefinition, source: Any?): QueueMachine {
        val machine = source as? JSONObject ?: return createEmptyMachine(definition)
        val configuration = MachineConfigurations.normalize(machine, definition)
        val playingValue = machine.value("playing")
        val playingSource = playingValue as? JSONArray ?: (playingValue as? JSONObject)?.value("registrations")
        val playing = playingSource.asArray()?.items()
            ?.mapIndexed { index, item -> normalizeRegistration(item, index) }
            .orEmpty()
        val waitingPositions = machine.either("waiting_positions", "waitingPositions").asArray()?.items()
            ?.mapIndexed { index, item -> normalizePosition(item, index) }
            .orEmpty()
        return QueueMachine(
            id = definition.id,
            name = MachineConfigurations.formatMiddleDots(jsString(jsOr(machine.value("name"), definition.name))),
            stableId = definition.stableId,
            groupId = definition.groupId,
            remark = configuration.remark,
            configuration = configuration,
            capacity = configuration.capacity,
            synced = true,
            operational = machine.notFalse("operational"),
            stopReason = machine.either("stop_reason", "stopReason") as? String,
            stopReasonDetail = machine.either("stop_reason_detail", "stopReasonDetail") as? String,
            playingStartedAt = jsTime(machine.either("playing_started_at", "playingStartedAt")),
            playing = playing,
            waitingPositions = waitingPositions,
            registrationCount = playing.size + waitingPositions.sumOf { it.registrations.size },
            pairedMachineId = normalizePairedMachineId(machine.either("paired_machine_id", "pairedMachineId")),
            newRegistrationWaitMinutes = toNonNegativeInteger(
                machine.either("new_registration_estimated_wait_minutes", "newRegistrationEstimatedWaitMinutes")
            ),
            pairedWaitingSource = machine.either("paired_waiting_positions", "pairedWaitingPositions")
        )
    }

    fun normalizePairedMachineId(value: Any?): String? {
        val machineId = (value as? String)?.let(::jsTrim)?.uppercase().orEmpty()
        return machineId.takeIf { it in SUPPORTED_MACHINE_IDS }
    }

    /**
     * A registration that queues at two machines stays listed under the machine it is registered
     * at. When the terminal expects the other machine to reach it first, that machine publishes its
     * waiting order again in `paired_waiting_positions`, referring to registrations by id. Those of
     * the other machine become grey entries (`pairedPreviews`) beside the machine's own ones.
     */
    fun applyPairedWaitingPositions(normalizedMachines: List<QueueMachine>): List<QueueMachine> {
        val machinesById = LinkedHashMap<String, QueueMachine>().apply {
            normalizedMachines.forEach { put(it.id, it) }
        }
        fun waitingRegistrationsById(machine: QueueMachine): Map<String, QueueRegistration> {
            val registrationsById = LinkedHashMap<String, QueueRegistration>()
            machine.waitingPositions.forEach { position ->
                position.registrations.forEach { registration ->
                    registration.registrationId?.takeIf(String::isNotEmpty)?.let { registrationsById[it] = registration }
                }
            }
            return registrationsById
        }
        return normalizedMachines.map { machine -> withPairedPreviews(machine, machinesById, ::waitingRegistrationsById) }
    }

    private fun withPairedPreviews(
        machine: QueueMachine,
        machinesById: Map<String, QueueMachine>,
        waitingRegistrationsById: (QueueMachine) -> Map<String, QueueRegistration>
    ): QueueMachine {
        val partner = machine.pairedMachineId?.let(machinesById::get)
        val source = machine.pairedWaitingSource as? JSONArray
        if (partner == null || source == null || source.length() == 0) return machine

        val ownById = waitingRegistrationsById(machine)
        val partnerById = waitingRegistrationsById(partner)
        val positions = mutableListOf<QueuePosition>()
        var ownCount = 0
        var previewCount = 0
        for ((index, positionItem) in source.items().withIndex()) {
            val positionSource = positionItem as? JSONObject
            val entries = positionSource?.value("registrations").asArray()?.items().orEmpty()
            val registrations = mutableListOf<QueueRegistration>()
            val pairedPreviews = mutableListOf<QueueRegistration>()
            for (entryItem in entries) {
                val entry = entryItem as? JSONObject
                val registrationId = entry?.either("registration_id", "registrationId")
                val isPreview = entry?.flag("paired_place_preview") == true || entry?.flag("pairedPlacePreview") == true
                // Data that does not add up is not shown half-way: the machine keeps its own order.
                val registration = (registrationId as? String)?.let { (if (isPreview) partnerById else ownById)[it] }
                    ?: return machine
                // A registration that gave up its place for this round holds none at this machine.
                if (isPreview && registration.skipsPairedMachineThisRound) return machine
                if (isPreview) {
                    pairedPreviews += registration.copy(homeMachineId = partner.id)
                } else {
                    registrations += registration
                }
            }
            if (registrations.isEmpty() && pairedPreviews.isEmpty()) return machine
            ownCount += registrations.size
            previewCount += pairedPreviews.size
            val estimatedWaitMinutes = toMinutes(positionSource?.either("estimated_wait_minutes", "estimatedWaitMinutes"))
            positions += QueuePosition(
                registrations = registrations,
                pairedPreviews = pairedPreviews,
                fixedPair = registrations.size == 2 && registrations.all { it.fixedPair },
                estimatedWaitMinutes = estimatedWaitMinutes,
                estimatedWaitUncertain = normalizeEstimatedWaitUncertain(positionSource, estimatedWaitMinutes),
                estimatedWaitUpperMinutes = normalizeEstimatedWaitUpperMinutes(positionSource, estimatedWaitMinutes),
                capacity = machine.capacity,
                positionId = positionSource?.either("position_id", "positionId") as? String,
                commonPlayPreview = normalizeCommonPlayPreview(
                    positionSource?.either("common_play_preview", "commonPlayPreview")
                ),
                index = index
            )
        }
        if (ownCount != ownById.size || previewCount == 0) return machine
        // The machine's own grouping is kept: what passes over what is told from it.
        return machine.copy(waitingPositions = positions, ownWaitingPositions = machine.waitingPositions)
    }

    private class Entry(val id: String, val source: Any?)

    /** The machines of [sources] (an object by letter, or an array) with their definitions. */
    fun machineDefinitionsFromSources(sources: Any?): List<Pair<MachineDefinition, Any?>> {
        val entries: List<Pair<Any?, Any?>> = when (sources) {
            is JSONArray -> sources.items().map { source ->
                val objectSource = source as? JSONObject
                (objectSource?.value("id") ?: objectSource?.value("machine_id")) to source
            }
            is JSONObject -> sources.keys().asSequence().toList().map { key -> key to sources.value(key) }
            else -> throw IllegalArgumentException("Invalid queue snapshot")
        }
        val normalizedEntries = entries.map { (key, source) ->
            val objectSource = source as? JSONObject
            Entry(
                id = jsTrim(jsString(objectSource?.value("id") ?: objectSource?.value("machine_id") ?: key ?: "")).uppercase(),
                source = source
            )
        }
        val configuredIds = SUPPORTED_MACHINE_IDS.take(normalizedEntries.size)
        val sourceIds = normalizedEntries.map { it.id }
        if (
            normalizedEntries.isEmpty() ||
            normalizedEntries.size > SUPPORTED_MACHINE_IDS.size ||
            sourceIds.toSet().size != sourceIds.size ||
            configuredIds.any { it !in sourceIds }
        ) {
            throw IllegalArgumentException("Invalid machine configuration")
        }
        return configuredIds.map { id ->
            (defaultMachineDefinitions.firstOrNull { it.id == id } ?: MachineDefinition(id, "机台 $id")) to
                normalizedEntries.first { it.id == id }.source
        }
    }

    fun normalizeMachineLayout(data: JSONObject?, definitionsWithSources: List<Pair<MachineDefinition, Any?>>): MachineLayout {
        val rawGroups = data?.either("machine_groups", "machineGroups")
        val groups = mutableListOf<MachineGroup>()
        val seenGroupIds = mutableSetOf<String>()
        rawGroups.asArray()?.items()?.forEach { item ->
            val source = item as? JSONObject
            val id = normalizeInternalId(source?.value("id"))
            val name = jsTrim(jsString(jsOr(source?.value("name"), "")))
            if (id != null && name.isNotEmpty() && id !in seenGroupIds) {
                groups += MachineGroup(id, name.take(12))
                seenGroupIds += id
            }
        }
        if (groups.isEmpty()) groups += MachineGroup(DEFAULT_MACHINE_GROUP_ID, "分组 1")

        val requestedDefaultId = normalizeInternalId(data?.either("default_machine_group_id", "defaultMachineGroupId"))
        val fallbackGroupId = if (groups.any { it.id == requestedDefaultId }) requestedDefaultId!! else groups[0].id
        val usedStableIds = mutableSetOf<String>()
        val definitions = definitionsWithSources.mapIndexed { index, (definition, source) ->
            val objectSource = source as? JSONObject
            val sourceStableId = normalizeInternalId(objectSource?.either("stable_id", "stableId"))
            var stableId = if (sourceStableId != null && sourceStableId !in usedStableIds) {
                sourceStableId
            } else {
                defaultMachineStableId(definition.id)
            }
            if (stableId in usedStableIds) stableId = "${index + 1}".padStart(32, 'f').takeLast(32)
            usedStableIds += stableId
            val sourceGroupId = normalizeInternalId(objectSource?.either("group_id", "groupId"))
            val groupId = if (groups.any { it.id == sourceGroupId }) sourceGroupId!! else fallbackGroupId
            definition.copy(stableId = stableId, groupId = groupId)
        }

        val usedGroupIds = definitions.mapNotNull { it.groupId }.toSet()
        val configuredGroups = groups.filter { it.id in usedGroupIds }
        val normalizedDefaultId = if (configuredGroups.any { it.id == requestedDefaultId }) {
            requestedDefaultId!!
        } else {
            configuredGroups.firstOrNull()?.id ?: DEFAULT_MACHINE_GROUP_ID
        }
        return MachineLayout(definitions, configuredGroups, normalizedDefaultId)
    }

    fun normalizeBusinessHours(source: Any?): BusinessHours {
        // An array is an object without these fields in JavaScript: the same as none.
        val hours = source as? JSONObject ?: return BusinessHours()
        val enabled = hours.flag("enabled")
        return BusinessHours(
            enabled = enabled,
            outside = enabled && (hours.flag("outside") || hours.flag("outsideBusinessHours")),
            closingSoon = enabled && (hours.flag("closing_soon") || hours.flag("closingSoon")),
            closingGrace = enabled && (hours.flag("closing_grace") || hours.flag("closingGrace")),
            closesAt = jsTime(hours.either("closes_at", "closesAt")),
            registrationClosesAt = jsTime(hours.either("registration_closes_at", "registrationClosesAt"))
        )
    }

    fun normalizeLogEvent(source: JSONObject?): LogEvent {
        val s = source ?: JSONObject()
        return LogEvent(
            cursor = toNonNegativeInteger(s.value("cursor")),
            eventId = s.either("event_id", "eventId") as? String,
            occurredAt = jsTime(s.either("occurred_at", "occurredAt")),
            machineId = s.either("machine_id", "machineId")?.let(::jsString),
            machineStableId = normalizeInternalId(s.either("machine_stable_id", "machineStableId")),
            machineName = MachineConfigurations.formatMiddleDots(
                jsTrim(jsString(s.either("machine_name", "machineName") ?: ""))
            ).ifEmpty { null },
            type = jsString(jsOr(s.value("type"), "OTHER")).uppercase(),
            title = MachineConfigurations.formatMiddleDots(jsString(jsOr(s.value("title"), "队列已更新"))),
            detail = MachineConfigurations.formatMiddleDots(jsString(jsOr(s.value("detail"), ""))),
            operationSource = jsString(s.either("operation_source", "operationSource") ?: "ON_SITE_TERMINAL").uppercase(),
            registrationIds = s.value("registration_ids").asArray()?.items()?.map(::jsString).orEmpty()
        )
    }

    /** The machines of a snapshot as the page shows them, with their groups. */
    fun normalizeSnapshotMachines(data: JSONObject): Pair<MachineLayout, List<QueueMachine>> {
        val definitionsWithSources = machineDefinitionsFromSources(data.value("machines"))
        val layout = normalizeMachineLayout(data, definitionsWithSources)
        val machines = applyPairedWaitingPositions(
            layout.definitions.mapIndexed { index, definition ->
                normalizeMachine(definition, definitionsWithSources[index].second)
            }
        )
        return layout to machines
    }

    /** The fields of a snapshot beside its machines. A snapshot without a time counts from [nowMillis]. */
    fun normalizeSnapshotFields(data: JSONObject, nowMillis: Long): SnapshotFields {
        val terminal = data.value("terminal")
        val venue = data.value("venue")
        val capabilities = data.value("capabilities") as? JSONObject
        val capturedAt = data.value("received_at") ?: data.value("receivedAt")
            ?: data.value("captured_at") ?: data.value("capturedAt")
        return SnapshotFields(
            queueId = data.either("queue_id", "queueId") as? String,
            machineConfigurationRevision = maxOf(
                1L,
                toNonNegativeInteger(data.either("machine_configuration_revision", "machineConfigurationRevision"))
                    ?.takeIf { it != 0L } ?: 1L
            ).toInt(),
            registrationOpen = (data.either("registration_open", "registrationOpen") ?: true) != false,
            businessHours = normalizeBusinessHours(data.either("business_hours", "businessHours")),
            terminalReportsOffline = (terminal as? JSONObject)?.value("online") == false,
            venue = when (venue) {
                is JSONObject -> QueueVenue(
                    name = jsTrim(jsString(jsOr(venue.value("name"), ""))),
                    code = jsTrim(jsString(jsOr(venue.value("code"), "")))
                )
                is JSONArray -> QueueVenue("", "")
                else -> null
            },
            capabilities = SnapshotCapabilities(
                onlineRegistration = capabilities?.flag("online_registration") == true,
                queueOperations = capabilities?.array("queue_operations")?.strings()
            ),
            testData = data.flag("test_data") || data.flag("testData"),
            capturedAt = if (capturedAt == null) nowMillis else jsTime(capturedAt),
            onlineCheckIn = OnlineCheckInRule.fromJson(data.either("online_check_in", "onlineCheckIn") as? JSONObject)
        )
    }

    /** A whole snapshot; throws IllegalArgumentException where the website rejects it. */
    fun read(data: JSONObject, nowMillis: Long): QueueSnapshotData {
        val (layout, machines) = normalizeSnapshotMachines(data)
        return QueueSnapshotData(normalizeSnapshotFields(data, nowMillis), layout, machines)
    }

    // ----------------------------------------------------------------------------------------
    // How fresh the snapshot is, and what can be done with it

    fun snapshotAgeMillis(capturedAt: Long?, nowMillis: Long): Long? =
        parseDate(capturedAt)?.let { maxOf(0L, nowMillis - it) }

    fun snapshotStale(hasSnapshot: Boolean, ageMillis: Long?): Boolean =
        hasSnapshot && (ageMillis == null || ageMillis > SNAPSHOT_STALE_AFTER)

    fun terminalOnline(hasSnapshot: Boolean, snapshotStale: Boolean, terminalReportsOffline: Boolean): Boolean =
        hasSnapshot && !snapshotStale && !terminalReportsOffline

    fun terminalStatusLabel(hasSnapshot: Boolean, snapshotStale: Boolean, terminalReportsOffline: Boolean): String = when {
        !hasSnapshot -> "尚未接入"
        snapshotStale -> "状态待更新"
        terminalReportsOffline -> "离线"
        else -> "在线"
    }

    fun outsideBusinessHours(businessHours: BusinessHours): Boolean = businessHours.enabled && businessHours.outside

    fun closingGrace(businessHours: BusinessHours, terminalOnline: Boolean): Boolean =
        terminalOnline && businessHours.enabled && businessHours.outside && businessHours.closingGrace

    fun closingSoon(businessHours: BusinessHours, terminalOnline: Boolean): Boolean =
        terminalOnline && businessHours.enabled && !businessHours.outside && businessHours.closingSoon

    /** The page's state for a snapshot read at [nowMillis]: what the notices are worked out from. */
    fun pageState(
        snapshot: QueueSnapshotData,
        nowMillis: Long,
        loading: Boolean = false,
        loadError: Boolean = false
    ): QueuePageState {
        val fields = snapshot.fields
        val stale = snapshotStale(true, snapshotAgeMillis(fields.capturedAt, nowMillis))
        val online = terminalOnline(true, stale, fields.terminalReportsOffline)
        return QueuePageState(
            hasSnapshot = true,
            loading = loading,
            loadError = loadError,
            snapshotStale = stale,
            terminalOnline = online,
            capabilities = fields.capabilities,
            businessHours = fields.businessHours,
            closingGrace = closingGrace(fields.businessHours, online),
            outsideBusinessHours = outsideBusinessHours(fields.businessHours),
            registrationOpen = fields.registrationOpen,
            machines = snapshot.machines,
            onlineCheckIn = fields.onlineCheckIn
        )
    }

    private fun canTakeNewRegistration(machine: QueueMachine): Boolean =
        machine.synced && machine.operational && machine.registrationCount < 20

    fun onlineRegistrationAvailable(state: QueuePageState): Boolean =
        state.hasSnapshot &&
            state.terminalOnline &&
            state.capabilities.onlineRegistration &&
            !state.closingGrace &&
            state.registrationOpen &&
            state.machines.any(::canTakeNewRegistration)

    fun onlineRegistrationSummary(state: QueuePageState): String = when {
        state.snapshotStale -> "队列数据已过期，暂不能线上加入排队"
        !state.hasSnapshot || !state.terminalOnline -> "现场终端离线，暂不能线上加入排队"
        state.closingGrace -> "闭店收尾期间不再接收新的排队登记"
        !state.capabilities.onlineRegistration -> "现场暂未开放线上登记"
        !state.registrationOpen -> if (state.outsideBusinessHours) "当前不接收新的排队登记" else "当前采用现场自然排队"
        state.machines.none(::canTakeNewRegistration) -> "当前没有可以接收新登记的机台"
        else -> "使用现场玩家资料加入；创建登记后须在 ${state.onlineCheckIn.minutes} 分钟内、轮到游玩之前到现场签到"
    }

    fun availability(state: QueuePageState): Availability? = when {
        !state.hasSnapshot -> Availability(if (state.loading) "正在连接排队终端" else "现场终端暂未接入", "offline")
        state.snapshotStale -> Availability("队列数据已过期", "offline")
        state.loadError -> Availability("连接暂时中断", "closed")
        !state.terminalOnline -> Availability("现场终端离线", "offline")
        state.businessHours.enabled && state.businessHours.outside -> Availability("不在营业时间", "outside")
        !state.registrationOpen -> Availability("当前采用现场自然排队", "closed")
        else -> null
    }

    fun totalRegistrationCount(machines: List<QueueMachine>): Int = machines.sumOf { it.registrationCount }

    fun machineCountSummary(machines: List<QueueMachine>): String =
        if (machines.size == 1) "当前使用 1 台机台" else "${machines.size} 台机台的等待顺序彼此独立"

    fun venueHeading(venue: QueueVenue?): VenueHeading? {
        val name = venue?.name?.let(::jsTrim).orEmpty()
        val code = venue?.code?.let(::jsTrim).orEmpty()
        if (name.isEmpty() && code.isEmpty()) return null
        return VenueHeading(name = name.ifEmpty { "当前机厅" }, code = code.ifEmpty { null })
    }

    fun waitingPositionCounts(machines: List<QueueMachine>): Map<String, Int> =
        machines.filter { it.synced }.associate { machine ->
            machine.id to (machine.ownWaitingPositions ?: machine.waitingPositions).size
        }

    fun machineGroupName(machineGroups: List<MachineGroup>, machine: QueueMachine): String =
        machineGroups.firstOrNull { it.id == machine.groupId }?.name?.takeIf(String::isNotEmpty) ?: "分组 1"

    // ----------------------------------------------------------------------------------------
    // Where each registration is

    /**
     * Every registration of the page with where it is: in a playing position or a waiting one,
     * under the name the page gives that place, with its wait.
     */
    fun registrationLocations(machines: List<QueueMachine>): List<RegistrationLocation> {
        val locations = mutableListOf<RegistrationLocation>()
        machines.forEach { machine ->
            machine.playing.forEach { registration ->
                locations += RegistrationLocation(
                    registration = registration,
                    machine = machine,
                    kind = RegistrationPlace.PLAYING,
                    label = "游玩位置 ${machine.id}",
                    estimate = 0,
                    estimateUncertain = false,
                    estimateUpper = null,
                    registrations = machine.playing,
                    commonPlayPreview = null
                )
            }
            machine.waitingPositions.forEachIndexed { index, position ->
                position.registrations.forEach { registration ->
                    val estimate = registrationWaitEstimate(
                        registration,
                        position.estimatedWaitMinutes,
                        position.estimatedWaitUncertain,
                        position.estimatedWaitUpperMinutes
                    )
                    locations += RegistrationLocation(
                        registration = registration,
                        machine = machine,
                        kind = RegistrationPlace.WAITING,
                        label = "位置 ${machine.id}${index + 1}",
                        estimate = estimate.minutes,
                        estimateUncertain = estimate.uncertain,
                        estimateUpper = estimate.upper,
                        registrations = position.registrations,
                        commonPlayPreview = position.commonPlayPreview
                    )
                }
            }
        }
        return locations
    }

    /** Every registration the page shows, for 与朋友共同游玩 and 修改登记昵称. */
    fun pageRegistrationsOf(locations: List<RegistrationLocation>): List<PageRegistration> = locations.map { location ->
        PageRegistration(
            registrationId = location.registration.registrationId,
            displayId = location.registration.displayId,
            machineId = location.machine.id,
            waiting = location.kind == RegistrationPlace.WAITING,
            positionLabel = location.label,
            preference = PlayPreference.fromWire(location.registration.preference),
            fixedPair = location.registration.fixedPair,
            pendingCheckIn = location.registration.onlineRegistrationPendingCheckIn,
            deferredOnce = location.registration.deferredOnce,
            skipsOneTurn = location.registration.skipsOneTurn,
            temporarilyAway = location.registration.temporarilyAway
        )
    }

    fun registrationNamesById(machines: List<QueueMachine>): Map<String, String> {
        val names = LinkedHashMap<String, String>()
        for (machine in machines) {
            for (registration in machine.playing + machine.waitingPositions.flatMap { it.registrations }) {
                registration.registrationId?.takeIf(String::isNotEmpty)?.let { names[it] = registration.displayId }
            }
        }
        return names
    }

    /**
     * Which registration of the page is the signed-in account's own: an account is resolved only
     * by the registration ids the server names for it. With more than one, none is chosen.
     */
    fun accountSelfResolution(locations: List<RegistrationLocation>, accountRegistrationIds: List<String?>): SelfResolution {
        val accountIds = accountRegistrationIds.toSet()
        val accountMatches = locations.filter { it.registration.registrationId in accountIds }
        return SelfResolution(
            location = accountMatches.singleOrNull(),
            ambiguous = accountMatches.size > 1 || accountRegistrationIds.size > 1
        )
    }

    /** Where the page shows each of the account's registrations, by registration id. */
    fun pagePlacesOf(
        machines: List<QueueMachine>,
        locations: List<RegistrationLocation>,
        accountRegistrationIds: List<String?>
    ): Map<String, PagePlace> {
        val ids = accountRegistrationIds.toSet()
        val places = LinkedHashMap<String, PagePlace>()
        for (location in locations) {
            val registrationId = location.registration.registrationId
            if (registrationId.isNullOrEmpty() || registrationId !in ids) continue
            val playing = location.kind == RegistrationPlace.PLAYING
            places[registrationId] = PagePlace(
                machineId = location.machine.id,
                playing = playing,
                label = location.label,
                estimate = if (playing) null else location.estimate,
                estimateUncertain = !playing && location.estimateUncertain,
                estimateUpper = if (playing) null else location.estimateUpper,
                previewPosition = pairedPreviewPosition(machines, registrationId),
                fixedPartnerName = fixedPartnerName(locations, location.registration),
                checkInRestarted = hasRestartedOnlineCheckInWindow(location.registration)
            )
        }
        return places
    }

    /** The name of the other registration of the fixed pair of [registration], or null. */
    fun fixedPartnerName(locations: List<RegistrationLocation>, registration: QueueRegistration?): String? {
        if (registration == null || !registration.fixedPair || registration.fixedPairId.isNullOrEmpty()) return null
        val partner = locations.firstOrNull { location ->
            location.registration.fixedPairId == registration.fixedPairId &&
                location.registration.registrationId != registration.registrationId
        }
        return partner?.registration?.displayId?.takeIf(String::isNotEmpty)
    }

    /** Where the other machine of a pair shows the preview of [registrationId], such as B1. */
    fun pairedPreviewPosition(machines: List<QueueMachine>, registrationId: String?): String? {
        if (registrationId.isNullOrEmpty()) return null
        for (machine in machines) {
            val index = machine.waitingPositions.indexOfFirst { position ->
                position.pairedPreviews.orEmpty().any { it.registrationId == registrationId }
            }
            if (index >= 0) return "${machine.id}${index + 1}"
        }
        return null
    }

    /** The small line of a waiting registration that will pass over others, in place of its preference. */
    fun registrationPassingText(
        registration: QueueRegistration,
        machine: QueueMachine?,
        namesById: Map<String, String>
    ): String? {
        if (machine == null || registration.passingOver.isEmpty()) return null
        if (machine.playing.any { !it.registrationId.isNullOrEmpty() && it.registrationId == registration.registrationId }) {
            return null
        }
        return SoloPassCopy.tileText(namesById[registration.passingOver[0]], registration.passingOver.size)
    }

    /** The small line of a registration's tile. */
    fun registrationLabel(
        registration: QueueRegistration,
        machine: QueueMachine?,
        machines: List<QueueMachine>,
        namesById: Map<String, String>
    ): String =
        (if (registration.onlineRegistrationPendingCheckIn) "线上登记·待签到" else null)
            ?: absenceLabel(registration, false)
            // The coming move stands in place of the play preference, and ahead of an earlier no-show.
            ?: (
                if (registrationIsAnnounced(registration, machine)) {
                    PairedQueueCopy.entryNotice(
                        pairedPreviewPosition(machines, registration.registrationId) ?: "机台 ${machine!!.pairedMachineId}"
                    )
                } else {
                    null
                }
                )
            // Why the registration stands ahead of one that plays alone, in place of the preference.
            ?: registrationPassingText(registration, machine, namesById)
            ?: (if (registration.noShowCount > 0) "未到场 ${registration.noShowCount} 次" else null)
            ?: (if (registration.fixedPair) "固定组合" else null)
            ?: if (registration.preference == "SOLO") "单人游玩" else "允许他人加入"

    fun playingLabel(machine: QueueMachine, terminalOnline: Boolean, nowMillis: Long): String {
        val base = "游玩位置 ${machine.id}"
        if (machine.playing.isEmpty()) return base
        if (!terminalOnline) return "$base·状态待更新"
        if (!machine.operational) return "$base·已暂停"
        val startedAt = parseDate(machine.playingStartedAt) ?: return base
        val minutes = maxOf(0L, Math.floorDiv(nowMillis - startedAt, 60_000L))
        return if (minutes == 0L) "$base·刚刚" else "$base·已游玩 $minutes 分钟"
    }

    fun playingOvertime(machine: QueueMachine, terminalOnline: Boolean, nowMillis: Long): Boolean {
        if (!terminalOnline) return false
        if (!machine.operational) return false
        val startedAt = parseDate(machine.playingStartedAt) ?: return false
        return nowMillis - startedAt > 20 * 60 * 1000
    }

    // ----------------------------------------------------------------------------------------
    // Estimates and times

    /** Why a waiting position shows no estimate at the moment, or null when it shows one. */
    fun positionEstimateUnavailableText(
        minutes: Int?,
        registrations: List<QueueRegistration>,
        machine: QueueMachine?,
        state: EstimateState
    ): String? = when {
        state.snapshotStale -> "数据已过期，暂时无法估算"
        !state.terminalOnline -> "终端恢复同步后重新估算"
        machine?.operational == false -> "机台恢复使用后重新估算"
        registrations.any { it.temporarilyAway } -> "暂时离开，无法估算"
        minutes == null -> "暂时无法估算"
        else -> null
    }

    /** [uncertain]: the terminal's mark that the estimate may be inaccurate; it then reads as the earliest time. */
    fun positionEstimateText(
        minutes: Int?,
        registrations: List<QueueRegistration>,
        machine: QueueMachine?,
        uncertain: Boolean,
        state: EstimateState
    ): String {
        positionEstimateUnavailableText(minutes, registrations, machine, state)?.let { return it }
        val shown = minutes!!
        if (uncertain) return PairedQueueCopy.uncertainEstimateText(shown)
        if (shown <= 0) return "预计很快可以游玩"
        return "${WaitEstimateCopy.formatWaitAmount(shown)}后游玩"
    }

    fun positionEstimateUncertain(
        minutes: Int?,
        registrations: List<QueueRegistration>,
        machine: QueueMachine?,
        uncertain: Boolean,
        state: EstimateState
    ): Boolean = uncertain && positionEstimateUnavailableText(minutes, registrations, machine, state) == null

    /**
     * When a registration was created or last played, as the terminal's registration menu writes
     * it: 刚刚, “5 分钟前” up to half an hour, then the clock time, with the date from a day on.
     */
    fun registrationTimeText(value: Long?, fallback: String, nowMillis: Long, zone: ZoneId = ZoneId.systemDefault()): String {
        val date = parseDate(value) ?: return fallback
        val difference = maxOf(0L, nowMillis - date)
        if (difference < 60_000) return "刚刚"
        if (difference <= 30 * 60_000) return "${difference / 60_000} 分钟前"
        val clock = PairedQueueCopy.clockTime(date, zone)
        if (difference < 24 * 60 * 60_000L) return clock
        val local = Instant.ofEpochMilli(date).atZone(zone)
        return "${local.monthValue} 月 ${local.dayOfMonth} 日 $clock"
    }

    /**
     * The wait shown for one registration: its own where the terminal sent one, otherwise that of
     * its position.
     */
    fun registrationWaitEstimate(
        registration: QueueRegistration,
        positionMinutes: Int?,
        positionUncertain: Boolean,
        positionUpper: Int? = null
    ): WaitEstimate {
        val ownMinutes = registration.ownEstimatedWaitMinutes
        if (ownMinutes != null) {
            return WaitEstimate(ownMinutes, registration.ownEstimatedWaitUncertain, registration.ownEstimatedWaitUpperMinutes)
        }
        return WaitEstimate(positionMinutes, positionUncertain, if (positionUncertain) positionUpper else null)
    }

    /** The line under an uncertain wait in a detail view. */
    fun uncertainEstimateNote(subject: String, upper: Int?): String =
        WaitEstimateCopy.noArrangementWaitNote(subject, upper) ?: PairedQueueCopy.UNCERTAIN_ESTIMATE_NOTE

    // ----------------------------------------------------------------------------------------
    // 我的排队

    /** With whom the registration at [location] plays or will play. */
    fun selfPartnerText(location: RegistrationLocation?): String? {
        if (location == null) return null
        val partners = location.registrations.filter { it.registrationId != location.registration.registrationId }
        if (partners.isNotEmpty()) {
            val action = if (location.kind == RegistrationPlace.PLAYING) "正在与" else "将与"
            return "$action${partners.joinToString("、") { "“${it.displayId}”" }}共同游玩"
        }
        location.commonPlayPreview?.let { return "预计与“${it.displayId}”共同游玩" }
        return "当前没有共同游玩的登记"
    }

    fun selfStatusTitle(state: SelfState): String {
        val location = state.location
        if (!state.terminalOnline) return "队列状态等待更新"
        if (location == null) {
            if (state.ambiguous) return if (state.accountSessionActive) "当前账户有多份登记" else "发现多份同名登记"
            if (state.accountSessionActive) return "当前队列中没有本人的登记"
            if (state.identity == null || state.identity.queueId != state.queueId) return "当前队列中还没有本人的登记"
            state.lastEvent?.let { return eventOutcomeTitle(it) }
            return "本人的登记当前不在队列中"
        }
        val registration = location.registration
        return when {
            !location.machine.operational -> "${location.machine.name} 已停止使用"
            registration.onlineRegistrationPendingCheckIn -> "线上登记仍待现场签到"
            registration.temporarilyAway -> "当前处于暂时离开状态"
            registration.skipsOneTurn -> "将轮空一次"
            registration.deferredOnce -> "将暂缓一次"
            location.kind == RegistrationPlace.PLAYING -> "现在轮到本人游玩"
            else -> positionEstimateText(
                location.estimate,
                location.registrations,
                location.machine,
                location.estimateUncertain,
                EstimateState(state.snapshotStale, state.terminalOnline)
            )
        }
    }

    /**
     * The part of [selfStatusDetail] that is shown in bold: what happens at the turn of an online
     * registration that has not checked in; empty where the detail does not say it.
     */
    fun selfStatusHighlight(state: SelfState): String {
        val location = state.location
        if (
            !state.terminalOnline || location == null || !location.machine.operational ||
            !location.registration.onlineRegistrationPendingCheckIn
        ) {
            return ""
        }
        return OnlineCheckInCopy.turnNotice(state.onlineCheckIn, location.registration.temporaryAwaySkippedTurns)
    }

    fun selfStatusDetail(state: SelfState): String? {
        val location = state.location
        if (!state.terminalOnline) {
            return if (location != null) {
                "最后一次同步时，本人的登记在${location.label}。终端恢复同步后，请再确认当前安排。"
            } else {
                "${if (state.snapshotStale) "队列长时间没有更新" else "现场终端暂时离线"}，暂时无法确认本人的当前状态。" +
                    if (state.accountSessionActive) "恢复同步后会重新显示本人的登记。" else "标记会继续保留。"
            }
        }
        if (location == null) {
            if (state.ambiguous) {
                return if (state.accountSessionActive) {
                    "当前账户关联到多份登记，网页不会自动选择其中一份。请在现场终端处理。"
                } else {
                    "当前有多份昵称为“${state.markedSelf?.displayId}”的登记。请打开属于本人的登记，并再次选择“标记为自己”。"
                }
            }
            // The title says it already (当前队列中没有本人的登记).
            if (state.accountSessionActive) return ""
            if (state.markedSelf == null || state.markedSelf.queueId != state.queueId) {
                return "标记会继续保留；使用相同昵称加入当前队列后，位置和预计时间会自动恢复更新。"
            }
            state.lastEvent?.let {
                return "${it.detail} 标记会继续保留；使用相同昵称再次加入排队后，位置和预计时间会自动恢复更新。"
            }
            return "标记会继续保留；使用相同昵称再次加入排队后，位置和预计时间会自动恢复更新。"
        }
        val registration = location.registration
        if (!location.machine.operational) {
            val playingTimerNotice = if (location.machine.playing.isNotEmpty()) "本轮游玩计时会在恢复正常使用后从头开始。" else ""
            val checkInTimerNotice = if (registration.onlineRegistrationPendingCheckIn) {
                "机台停止使用期间，签到计时暂停；恢复正常使用后会从头开始。"
            } else {
                ""
            }
            return "停止原因：${stopReasonLabel(location.machine.stopReason, location.machine.stopReasonDetail)}。" +
                "登记顺序仍然保留。$playingTimerNotice$checkInTimerNotice"
        }
        if (registration.onlineRegistrationPendingCheckIn) {
            return OnlineCheckInCopy.limitText(
                restarted = hasRestartedOnlineCheckInWindow(registration),
                tellsHowToCheckIn = true,
                signedIn = state.accountSessionActive,
                rule = state.onlineCheckIn,
                skippedTurns = registration.temporaryAwaySkippedTurns
            )
        }
        if (registration.temporarilyAway) {
            val skipped = registration.temporaryAwaySkippedTurns
            return if (skipped > 0) {
                "这份登记每次轮到时都会移至队尾，当前已轮空 $skipped 次；第 4 次轮到时仍未取消暂时离开，登记会自动移除。"
            } else {
                "这份登记每次轮到时都会移至队尾；取消暂时离开后，才能再次进入游玩位置。"
            }
        }
        if (registration.skipsOneTurn) {
            return listOf(
                QueueActions.SKIP_ONE_TURN_EXPLANATION,
                QueueActions.skipOneTurnLimitNotice(registration.temporaryAwaySkippedTurns)
            ).filter(String::isNotEmpty).joinToString("")
        }
        if (registration.deferredOnce) {
            return "下一次轮到这份登记时不会进入游玩位置。这份登记保持当前顺序，并在跳过这次机会后自动解除暂缓。"
        }
        return state.partnerText
    }

    fun selfTone(state: SelfState): String {
        val location = state.location
        if (!state.terminalOnline) return "warning"
        if (location == null) {
            if (state.ambiguous) return "warning"
            val type = state.lastEvent?.type
            return if (
                type != null && (
                    type.startsWith("NO_SHOW") ||
                        type == "TEMPORARY_AWAY_EXPIRED" ||
                        type == "ONLINE_CHECK_IN_TIMED_OUT" ||
                        type == "ONLINE_CHECK_IN_MISSED"
                    )
            ) {
                "danger"
            } else {
                "muted"
            }
        }
        val registration = location.registration
        return when {
            registration.onlineRegistrationPendingCheckIn -> "online"
            registration.noShowCount > 0 -> "danger"
            !location.machine.operational || registration.temporarilyAway ||
                registration.skipsOneTurn || registration.deferredOnce -> "warning"
            location.kind == RegistrationPlace.PLAYING -> "playing"
            else -> "normal"
        }
    }

    // ----------------------------------------------------------------------------------------
    // Words for machines, positions and registrations

    fun logMachineLabel(machines: List<QueueMachine>, event: LogEvent): String {
        if (event.machineId.isNullOrEmpty()) return "系统"
        if (event.machineStableId != null) {
            machines.firstOrNull { it.stableId == event.machineStableId }?.let { return it.name }
            if (event.machineName != null) return "${event.machineName}（已删除）"
            return "已删除的机台"
        }
        return machines.firstOrNull { it.id == event.machineId }?.name?.takeIf(String::isNotEmpty)
            ?: event.machineName
            ?: "机台 ${event.machineId}"
    }

    private val STOP_REASON_LABELS = mapOf(
        "NOT_POWERED_ON" to "机台未开机",
        "NETWORK_DISCONNECTED" to "机台断网",
        "MAINTENANCE" to "机台维护",
        "OTHER" to "其他原因"
    )

    fun stopReasonLabel(reason: String?, detail: String? = null): String {
        val normalizedReason = reason.orEmpty().uppercase()
        val label = STOP_REASON_LABELS[normalizedReason] ?: "原因未记录"
        val normalizedDetail = jsTrim(detail.orEmpty()).take(40)
        // The reason written in, when there is one, rather than 其他原因.
        return if (normalizedReason == "OTHER" && normalizedDetail.isNotEmpty()) normalizedDetail else label
    }

    fun machineSummary(machine: QueueMachine): String {
        if (!machine.synced) return "尚未同步现场状态"
        // A position that holds only registrations of the other machine is a forecast.
        val waitingPositionCount = machine.waitingPositions.count { it.registrations.isNotEmpty() }
        val queueSummary = "$waitingPositionCount 个等待位置·${machine.registrationCount} 份登记"
        if (!machine.operational) return MachineConfigurations.formatMiddleDots("$queueSummary·已停止使用")
        return if (machine.registrationCount > 0) queueSummary else "当前空闲"
    }

    private val GAME_TYPE_LABELS = mapOf(
        "MAIMAI_DX" to "舞萌 DX",
        "CHUNITHM" to "中二节奏",
        "ONGEKI" to "Ongeki",
        "DANCE_CUBE" to "舞立方",
        "TAIKO_NO_TATSUJIN" to "太鼓达人"
    )

    private val SERVER_LABELS = mapOf(
        "CHINA" to "中国",
        "INTERNATIONAL" to "国际",
        "JAPAN" to "日本",
        "DABING" to "大饼",
        "RINNET" to "RinNET"
    )

    fun machineGameTypeLabel(configuration: MachineConfiguration): String {
        if (configuration.gameType == "OTHER") return configuration.customGameType.ifEmpty { "其他" }
        return GAME_TYPE_LABELS[configuration.gameType] ?: "舞萌 DX"
    }

    fun machineServerLabel(configuration: MachineConfiguration): String? {
        if (configuration.server == "HIDDEN") return null
        if (configuration.server == "OTHER") return configuration.customServer.ifEmpty { "其他" }
        return SERVER_LABELS[configuration.server]
    }

    fun machineRoundTimeLabel(configuration: MachineConfiguration): String =
        if (configuration.capacity == 1) {
            "单人游玩 ${configuration.soloRoundMinutes} 分钟"
        } else {
            "单人游玩 ${configuration.soloRoundMinutes} 分钟；共同游玩 ${configuration.sharedRoundMinutes} 分钟"
        }

    fun positionLabel(machine: QueueMachine, position: QueuePosition, index: Int): String =
        "位置 ${machine.id}${index + 1}${if (position.fixedPair) "·固定组合" else ""}"

    /**
     * [includeSkippedTurns] adds the count of skipped turns, as the registration's detail does; the
     * small line of a tile leaves it out, as on the terminal.
     */
    fun absenceLabel(registration: QueueRegistration, includeSkippedTurns: Boolean = true): String? {
        val skippedTurns = if (includeSkippedTurns && registration.temporaryAwaySkippedTurns > 0) {
            "·已轮空 ${registration.temporaryAwaySkippedTurns} 次"
        } else {
            ""
        }
        if (registration.temporarilyAway) return "暂时离开$skippedTurns"
        // A state set for the next turn reads with 将 until that turn has come.
        if (registration.skipsOneTurn) return "将轮空一次$skippedTurns"
        if (registration.deferredOnce) return "将暂缓一次"
        return null
    }

    /** A preview whose count the terminal holds: announced, but without its earliest moment (暂停安排). */
    fun previewIsPaused(preview: QueueRegistration?): Boolean =
        preview?.pairedArrangementAnnounced == true && preview.pairedArrangementNotBefore == null

    fun pairedPreviewTileState(preview: QueueRegistration): String =
        if (previewIsPaused(preview)) PairedQueueCopy.PREVIEW_PAUSED_TILE_STATE else preferenceLabel(preview)

    /** For a registration that waits at [machine]: whether a preview at the other machine announces a move. */
    fun registrationIsAnnounced(registration: QueueRegistration?, machine: QueueMachine?): Boolean =
        !machine?.pairedMachineId.isNullOrEmpty() &&
            registration != null &&
            registration.pairedArrangementAnnounced &&
            registration.alsoQueuesAtPairedMachine &&
            !registration.skipsPairedMachineThisRound &&
            !registration.onlineRegistrationPendingCheckIn &&
            absenceLabel(registration) == null

    fun registrationTone(registration: QueueRegistration): String = when {
        registration.onlineRegistrationPendingCheckIn -> "online"
        registration.temporarilyAway || registration.skipsOneTurn || registration.deferredOnce -> "absence"
        registration.noShowCount > 0 -> "warning"
        else -> "normal"
    }

    fun registrationTypeLabel(registration: QueueRegistration): String =
        if (registration.registrationType == "PLAYER_PROFILE") "玩家资料登记" else "临时登记"

    fun preferenceLabel(registration: QueueRegistration): String = when {
        registration.fixedPair -> "与朋友共同游玩"
        registration.preference == "SOLO" -> "单人游玩"
        else -> "允许他人加入"
    }

    /** The pill of a registration's detail: a member of a fixed pair is labelled 固定组合. */
    fun preferencePillLabel(registration: QueueRegistration): String =
        if (registration.fixedPair) "固定组合" else preferenceLabel(registration)

    /** With whom a registration plays, for its detail (the website's registrationPartnerText). */
    fun registrationPartnerText(
        registration: QueueRegistration,
        locationRegistrations: List<QueueRegistration>,
        commonPlayPreview: CommonPlayPreview?,
        isPlaying: Boolean
    ): String? {
        val partners = locationRegistrations.filter { it.registrationId != registration.registrationId }
        if (partners.isNotEmpty()) {
            val names = partners.joinToString("、") { "“${it.displayId}”" }
            // A fixed pair plays together by choice.
            if (registration.fixedPair) return "与${names}共同游玩"
            val action = if (isPlaying) "正在与" else "将与"
            return "$action${names}共同游玩"
        }
        if (commonPlayPreview != null) return "预计与“${commonPlayPreview.displayId}”共同游玩"
        return null
    }

    fun noShowResultLabel(registration: QueueRegistration): String? {
        if (registration.noShowCount == 0) return null
        return if (registration.lastNoShowActionWasDefer) {
            "未到场 ${registration.noShowCount} 次，上次为暂缓一次"
        } else {
            "未到场 ${registration.noShowCount} 次，上次为移至队尾"
        }
    }

    private val EVENT_OUTCOME_TITLES = mapOf(
        "NO_SHOW_DEFERRED" to "已被标记为未到场，并已暂缓一次",
        "NO_SHOW_MOVED_TO_TAIL" to "已被标记为未到场，并已移至队尾",
        "NO_SHOW_REMOVED" to "已被标记为未到场，登记已被移除",
        "TEMPORARY_AWAY_EXPIRED" to "暂时离开期间第 4 次轮到，登记已自动移除",
        "ONLINE_REGISTRATION_ADDED" to "线上登记已经创建，请按时到现场签到",
        "ONLINE_CHECK_IN_COMPLETED" to "已完成现场签到",
        "ONLINE_CHECK_IN_TIMED_OUT" to "超过签到时限仍未签到，登记已自动移除",
        "ONLINE_CHECK_IN_MISSED" to "轮到进入游玩位置时未签到，登记已自动移除",
        "REGISTRATION_REMOVED" to "这份登记已不在队列中",
        "REGISTRATION_CLOSED" to "登记排队已经关闭",
        "QUEUE_RESET" to "现场已经开始新的队列"
    )

    fun eventOutcomeTitle(event: LogEvent): String = EVENT_OUTCOME_TITLES[event.type] ?: event.title

    private val EVENT_TYPE_LABELS = mapOf(
        "REGISTRATION_ADDED" to "创建登记",
        "REGISTRATION_REMOVED" to "移除登记",
        "REGISTRATION_UPDATED" to "登记变动",
        "QUEUE_REORDERED" to "顺序调整",
        "PLAYING_CHANGED" to "游玩位置",
        "NO_SHOW_DEFERRED" to "未到场·暂缓一次",
        "NO_SHOW_MOVED_TO_TAIL" to "未到场·移至队尾",
        "NO_SHOW_REMOVED" to "未到场·移除登记",
        "TEMPORARY_AWAY_EXPIRED" to "暂时离开·自动移除",
        "ONLINE_REGISTRATION_ADDED" to "线上登记",
        "ONLINE_CHECK_IN_COMPLETED" to "现场签到",
        "ONLINE_CHECK_IN_TIMED_OUT" to "签到超时",
        "ONLINE_CHECK_IN_MISSED" to "轮到时未签到",
        "ABSENCE_CHANGED" to "暂缓一次、轮空一次或暂时离开",
        "MACHINE_STOPPED" to "机台停止使用",
        "MACHINE_RESTORED" to "机台恢复使用",
        "REGISTRATION_OPENED" to "开放登记",
        "REGISTRATION_CLOSED" to "关闭登记",
        "QUEUE_RESTORED" to "恢复队列",
        "QUEUE_RESET" to "新队列",
        "OTHER" to "队列变动"
    )

    fun eventTypeLabel(type: String): String = EVENT_TYPE_LABELS[type] ?: "队列变动"

    private val OPERATION_SOURCE_LABELS = mapOf(
        "ON_SITE_TERMINAL" to "现场终端",
        "QQ_BOT" to "QQ Bot",
        "SYSTEM_AUTOMATIC" to "系统自动",
        "MOBILE_APP" to "移动端",
        "WEBSITE_REMOTE" to "网页端",
        "MOBILE_DEVICE" to "移动设备",
        "MANAGEMENT_APP" to "管理端"
    )

    fun operationSourceLabel(source: String): String = OPERATION_SOURCE_LABELS[source] ?: "现场终端"

    fun hasRestartedOnlineCheckInWindow(registration: QueueRegistration?): Boolean {
        val createdAt = registration?.createdAt
        val startedAt = registration?.onlineCheckInStartedAt
        return createdAt != null && startedAt != null && startedAt != createdAt
    }

    /** A machine for the passing rules of SoloPassCopy. */
    fun passingMachine(machine: QueueMachine): PassingMachine {
        fun passing(registration: QueueRegistration) = PassingRegistration(
            registrationId = registration.registrationId,
            displayId = registration.displayId,
            allowsPassing = registration.allowsPassing,
            passingOver = registration.passingOver
        )
        return PassingMachine(
            playing = machine.playing.map(::passing),
            waitingPositions = machine.waitingPositions.map { position -> position.registrations.map(::passing) },
            ownWaitingPositions = machine.ownWaitingPositions?.map { position -> position.registrations.map(::passing) }
        )
    }
}
