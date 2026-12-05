package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.fail
import org.junit.Test
import java.math.BigDecimal
import java.time.ZoneId

/**
 * Holds QueueSnapshot to the website's queue page: the same snapshots read into the same
 * machines, positions and registrations, with the same words beside them. The expected answers
 * were written by the website's own code (public-site/src/queue/queueSnapshot.js, through
 * public-site/scripts/export-player-client-fixtures.mjs and the snapshots of
 * scripts/queue-page-scenarios.mjs). WebParityTest checks that they belong to the website's
 * current code.
 *
 * A field the website leaves out and a field that is null or false compare as equal: the
 * website's code treats the three alike (it tests with `=== true`, `?? null` or truthiness).
 */
class QueuePageParityTest {
    private val fixtures = JSONObject(
        checkNotNull(javaClass.getResource("/queue-page-fixtures.json")) { "fixtures missing" }.readText()
    )
    private val zone = ZoneId.of(fixtures.getString("time_zone"))
    private val now = fixtures.getLong("now")
    private val snapshots = fixtures.getJSONObject("snapshots")
    private val events = fixtures.getJSONArray("log_events").objects().map(QueueSnapshot::normalizeLogEvent)
    private val queueId = snapshots.getJSONObject("busy").getString("queue_id")

    private fun read(name: String, age: Long = 10_000): QueueSnapshotData {
        val data = JSONObject(snapshots.getJSONObject(name).toString())
        data.put("received_at", now - age)
        return QueueSnapshot.read(data, now)
    }

    // ----------------------------------------------------------------------------------------

    @Test
    fun everySnapshotIsReadAsTheWebsiteReadsIt() {
        val expectedAll = fixtures.getJSONObject("normalized")
        val mismatches = mutableListOf<String>()
        for (name in expectedAll.keys()) {
            val snapshot = read(name)
            val machines = snapshot.machines
            val locations = QueueSnapshot.registrationLocations(machines)
            val namesById = QueueSnapshot.registrationNamesById(machines)
            val actual = json(
                "fields" to fieldsJson(snapshot.fields),
                "layout" to layoutJson(snapshot.layout),
                "machines" to JSONArray(machines.map(::machineJson)),
                "machineTexts" to JSONArray(machines.map { machine ->
                    val texts = { registration: QueueRegistration ->
                        registrationTexts(registration, machine, machines, namesById, locations)
                    }
                    json(
                        "id" to machine.id,
                        "summary" to QueueSnapshot.machineSummary(machine),
                        "groupName" to QueueSnapshot.machineGroupName(snapshot.layout.groups, machine),
                        "gameType" to QueueSnapshot.machineGameTypeLabel(machine.configuration),
                        "server" to QueueSnapshot.machineServerLabel(machine.configuration),
                        "roundTime" to QueueSnapshot.machineRoundTimeLabel(machine.configuration),
                        "stopReason" to QueueSnapshot.stopReasonLabel(machine.stopReason, machine.stopReasonDetail),
                        "playing" to JSONArray(machine.playing.map(texts)),
                        "positions" to JSONArray(machine.waitingPositions.mapIndexed { index, position ->
                            json(
                                "label" to QueueSnapshot.positionLabel(machine, position, index),
                                "upperNote" to QueueSnapshot.uncertainEstimateNote("这个位置", position.estimatedWaitUpperMinutes),
                                "registrations" to JSONArray(position.registrations.map(texts)),
                                "waits" to JSONArray(position.registrations.map { registration ->
                                    waitJson(
                                        QueueSnapshot.registrationWaitEstimate(
                                            registration,
                                            position.estimatedWaitMinutes,
                                            position.estimatedWaitUncertain,
                                            position.estimatedWaitUpperMinutes
                                        )
                                    )
                                }),
                                "previews" to JSONArray(position.pairedPreviews.orEmpty().map(texts))
                            )
                        })
                    )
                }),
                "locations" to JSONArray(locations.map(::locationJson)),
                "pageRegistrations" to JSONArray(QueueSnapshot.pageRegistrationsOf(locations).map(::pageRegistrationJson)),
                "namesById" to JSONObject(namesById),
                "passStates" to JSONObject().apply {
                    SoloPassCopy.statesByRegistrationId(machines.map(QueueSnapshot::passingMachine)).forEach { (id, state) ->
                        put(id, JSONObject().apply {
                            put("kind", state.kind.name.lowercase())
                            state.passerName?.let { put("passerName", it) }
                            state.frontName?.let { put("frontName", it) }
                        })
                    }
                },
                "totalRegistrationCount" to QueueSnapshot.totalRegistrationCount(machines),
                "machineCountSummary" to QueueSnapshot.machineCountSummary(machines),
                "venueHeading" to QueueSnapshot.venueHeading(snapshot.fields.venue)?.let {
                    json("name" to it.name, "code" to it.code)
                },
                "waitingPositionCounts" to JSONObject(QueueSnapshot.waitingPositionCounts(machines)),
                "logs" to JSONArray(events.map { event ->
                    json(
                        "event" to logEventJson(event),
                        "machineLabel" to QueueSnapshot.logMachineLabel(machines, event),
                        "typeLabel" to QueueSnapshot.eventTypeLabel(event.type),
                        "sourceLabel" to QueueSnapshot.operationSourceLabel(event.operationSource),
                        "outcomeTitle" to QueueSnapshot.eventOutcomeTitle(event)
                    )
                })
            )
            diff(name, expectedAll.getJSONObject(name), actual, mismatches)
        }
        report("快照读取", mismatches)
    }

    @Test
    fun everyViewShowsWhatTheWebsiteShows() {
        val views = fixtures.getJSONArray("views").objects()
        val mismatches = mutableListOf<String>()
        for (view in views) {
            val age = view.long("age") ?: 10_000L
            val snapshot = read(view.getString("snapshot"), age)
            val state = QueueSnapshot.pageState(snapshot, now)
            val machines = snapshot.machines
            val locations = QueueSnapshot.registrationLocations(machines)
            val estimateState = EstimateState(state.snapshotStale, state.terminalOnline)
            val own = view.array("own")?.items()?.map { it as? String }
            val actual = json(
                "name" to view.getString("name"),
                "snapshot" to view.getString("snapshot"),
                "own" to view.opt("own"),
                "age" to view.opt("age"),
                "state" to json(
                    "snapshotStale" to state.snapshotStale,
                    "terminalOnline" to state.terminalOnline,
                    "terminalStatusLabel" to QueueSnapshot.terminalStatusLabel(
                        true, state.snapshotStale, snapshot.fields.terminalReportsOffline
                    ),
                    "closingGrace" to state.closingGrace,
                    "closingSoon" to QueueSnapshot.closingSoon(snapshot.fields.businessHours, state.terminalOnline),
                    "outsideBusinessHours" to state.outsideBusinessHours
                ),
                "availability" to QueueSnapshot.availability(state)?.let { json("label" to it.label, "tone" to it.tone) },
                "onlineRegistrationAvailable" to QueueSnapshot.onlineRegistrationAvailable(state),
                "onlineRegistrationSummary" to QueueSnapshot.onlineRegistrationSummary(state),
                "playing" to JSONArray(machines.map { machine ->
                    json(
                        "label" to QueueSnapshot.playingLabel(machine, state.terminalOnline, now),
                        "overtime" to QueueSnapshot.playingOvertime(machine, state.terminalOnline, now)
                    )
                }),
                "estimates" to JSONArray(machines.map { machine ->
                    JSONArray(machine.waitingPositions.map { position ->
                        json(
                            "text" to QueueSnapshot.positionEstimateText(
                                position.estimatedWaitMinutes, position.registrations, machine,
                                position.estimatedWaitUncertain, estimateState
                            ),
                            "uncertain" to QueueSnapshot.positionEstimateUncertain(
                                position.estimatedWaitMinutes, position.registrations, machine,
                                position.estimatedWaitUncertain, estimateState
                            )
                        )
                    })
                }),
                "self" to own?.let {
                    val resolution = QueueSnapshot.accountSelfResolution(locations, it)
                    val selfState = SelfState(
                        location = resolution.location,
                        identity = null,
                        markedSelf = null,
                        terminalOnline = state.terminalOnline,
                        snapshotStale = state.snapshotStale,
                        ambiguous = resolution.ambiguous,
                        accountSessionActive = true,
                        queueId = snapshot.fields.queueId,
                        lastEvent = view.int("lastEvent")?.let(events::get),
                        partnerText = QueueSnapshot.selfPartnerText(resolution.location),
                        onlineCheckIn = state.onlineCheckIn
                    )
                    json(
                        "location" to resolution.location?.label,
                        "ambiguous" to resolution.ambiguous,
                        "partner" to selfState.partnerText,
                        "title" to QueueSnapshot.selfStatusTitle(selfState),
                        "detail" to QueueSnapshot.selfStatusDetail(selfState),
                        "tone" to QueueSnapshot.selfTone(selfState)
                    )
                },
                "places" to own?.let {
                    JSONObject().apply {
                        QueueSnapshot.pagePlacesOf(machines, locations, it).forEach { (id, place) -> put(id, placeJson(place)) }
                    }
                }
            )
            diff(view.getString("name"), view, actual, mismatches)
        }
        report("页面状态", mismatches)
    }

    @Test
    fun myQueueReadsAsOnTheWebsite() {
        val identities = mapOf(
            "none" to null,
            "same" to SelfIdentity(queueId, "北川"),
            "other" to SelfIdentity("q-old", "北川")
        )
        val mismatches = mutableListOf<String>()
        for (case in fixtures.getJSONArray("self_cases").objects()) {
            val identity = identities.getValue(case.getString("identity"))
            val account = case.getBoolean("accountSessionActive")
            val state = SelfState(
                location = null,
                identity = identity,
                markedSelf = if (account) null else identity,
                terminalOnline = case.getBoolean("terminalOnline"),
                snapshotStale = case.getBoolean("snapshotStale"),
                ambiguous = case.getBoolean("ambiguous"),
                accountSessionActive = account,
                queueId = queueId,
                lastEvent = case.int("event")?.let(events::get),
                partnerText = null
            )
            diff("self $case", case, selfJson(case, state), mismatches)
        }
        val locationsBySnapshot = mutableMapOf<String, List<RegistrationLocation>>()
        for (case in fixtures.getJSONArray("self_location_cases").objects()) {
            val locations = locationsBySnapshot.getOrPut(case.getString("snapshot")) {
                QueueSnapshot.registrationLocations(read(case.getString("snapshot")).machines)
            }
            val location = locations[case.getInt("location")]
            val state = SelfState(
                location = location,
                identity = null,
                markedSelf = null,
                terminalOnline = case.getBoolean("terminalOnline"),
                snapshotStale = case.getBoolean("snapshotStale"),
                ambiguous = false,
                accountSessionActive = true,
                queueId = queueId,
                lastEvent = null,
                partnerText = QueueSnapshot.selfPartnerText(location),
                onlineCheckIn = read(case.getString("snapshot")).fields.onlineCheckIn
            )
            diff("self ${case.getString("snapshot")} ${location.label} $case", case, selfJson(case, state), mismatches)
        }
        report("我的排队", mismatches)
    }

    @Test
    fun everySingleReadingIsTheWebsites() {
        val mismatches = mutableListOf<String>()
        for (case in fixtures.getJSONArray("cases").objects()) {
            val fn = case.getString("fn")
            val args = case.getJSONObject("args")
            val actual = try {
                singleReading(fn, args)
            } catch (error: IllegalArgumentException) {
                json("error" to error.message)
            }
            diff("$fn $args", case.opt("result").takeUnless { it == JSONObject.NULL }, actual, mismatches)
        }
        report("单项取值", mismatches)
    }

    private fun singleReading(fn: String, a: JSONObject): Any? = when (fn) {
        "config.normalize" -> configurationJson(MachineConfigurations.normalize(a.value("source"), MachineDefinition("A", "左侧·机台 A")))
        "config.compactMiddleDots" -> MachineConfigurations.compactMiddleDots(a.getString("text"))
        "snapshot.definitions" -> JSONArray(QueueSnapshot.machineDefinitionsFromSources(a.value("sources")).map { (definition, source) ->
            json("id" to definition.id, "name" to definition.name, "source" to source)
        })
        "snapshot.layout" -> a.getJSONObject("data").let { data ->
            layoutJson(QueueSnapshot.normalizeMachineLayout(data, QueueSnapshot.machineDefinitionsFromSources(data.value("machines"))))
        }
        "snapshot.businessHours" -> businessHoursJson(QueueSnapshot.normalizeBusinessHours(a.value("source")))
        "snapshot.fields" -> fieldsJson(QueueSnapshot.normalizeSnapshotFields(a.getJSONObject("data"), now))
        "snapshot.toNonNegativeInteger" -> QueueSnapshot.toNonNegativeInteger(a.value("value"))
        "snapshot.normalizeInternalId" -> QueueSnapshot.normalizeInternalId(a.value("value"))
        "snapshot.normalizeQqNumber" -> QueueSnapshot.normalizeQqNumber(a.value("value"))
        "snapshot.normalizeRegistration" -> registrationJson(QueueSnapshot.normalizeRegistration(a.value("source"), a.getInt("index")))
        "snapshot.normalizePosition" -> positionJson(QueueSnapshot.normalizePosition(a.value("source"), a.getInt("index")))
        "snapshot.normalizeLogEvent" -> logEventJson(QueueSnapshot.normalizeLogEvent(a.obj("source")))
        "snapshot.stopReasonLabel" -> QueueSnapshot.stopReasonLabel(a.string("reason"), a.string("detail"))
        "snapshot.registrationTimeText" -> QueueSnapshot.registrationTimeText(a.long("value"), "尚无记录", now, zone)
        "snapshot.positionEstimateText" -> {
            val state = a.getJSONObject("state").let { EstimateState(it.getBoolean("snapshotStale"), it.getBoolean("terminalOnline")) }
            val minutes = a.int("minutes")
            val uncertain = a.getBoolean("uncertain")
            JSONArray(
                listOf(
                    QueueSnapshot.positionEstimateText(minutes, emptyList(), null, uncertain, state),
                    QueueSnapshot.positionEstimateUncertain(minutes, emptyList(), null, uncertain, state)
                )
            )
        }
        "snapshot.availability" -> {
            val state = a.string("snapshot")?.let { name ->
                QueueSnapshot.pageState(read(name, a.long("age") ?: 10_000), now, a.flag("loading"), a.flag("loadError"))
            } ?: QueuePageState(
                hasSnapshot = false, loading = a.flag("loading"), loadError = false, snapshotStale = false,
                terminalOnline = false, capabilities = SnapshotCapabilities(), businessHours = BusinessHours(),
                closingGrace = false, outsideBusinessHours = false, registrationOpen = true, machines = emptyList()
            )
            QueueSnapshot.availability(state)?.let { json("label" to it.label, "tone" to it.tone) }
        }
        "snapshot.venueHeading" -> QueueSnapshot.venueHeading(
            a.obj("venue")?.let { QueueVenue(it.getString("name"), it.getString("code")) }
        )?.let { json("name" to it.name, "code" to it.code) }
        else -> throw AssertionError("unknown case $fn")
    }

    // ----------------------------------------------------------------------------------------
    // The Kotlin objects as the website writes its own, under the same names.

    private fun registrationTexts(
        registration: QueueRegistration,
        machine: QueueMachine,
        machines: List<QueueMachine>,
        namesById: Map<String, String>,
        locations: List<RegistrationLocation>
    ) = json(
        "id" to registration.registrationId,
        "label" to QueueSnapshot.registrationLabel(registration, machine, machines, namesById),
        "labelWithoutMachine" to QueueSnapshot.registrationLabel(registration, null, machines, namesById),
        "tone" to QueueSnapshot.registrationTone(registration),
        "absence" to QueueSnapshot.absenceLabel(registration),
        "absenceShort" to QueueSnapshot.absenceLabel(registration, false),
        "preference" to QueueSnapshot.preferenceLabel(registration),
        "pill" to QueueSnapshot.preferencePillLabel(registration),
        "type" to QueueSnapshot.registrationTypeLabel(registration),
        "noShow" to QueueSnapshot.noShowResultLabel(registration),
        "created" to QueueSnapshot.registrationTimeText(registration.createdAt, "尚无记录", now, zone),
        "played" to QueueSnapshot.registrationTimeText(registration.lastPlayedAt, "尚未游玩", now, zone),
        "announced" to QueueSnapshot.registrationIsAnnounced(registration, machine),
        "passing" to QueueSnapshot.registrationPassingText(registration, machine, namesById),
        "previewPosition" to QueueSnapshot.pairedPreviewPosition(machines, registration.registrationId),
        "partnerName" to QueueSnapshot.fixedPartnerName(locations, registration),
        "restarted" to QueueSnapshot.hasRestartedOnlineCheckInWindow(registration),
        "tileState" to QueueSnapshot.pairedPreviewTileState(registration),
        "paused" to QueueSnapshot.previewIsPaused(registration)
    )

    private fun selfJson(case: JSONObject, state: SelfState): JSONObject = JSONObject(case.toString()).apply {
        put("title", QueueSnapshot.selfStatusTitle(state))
        put("detail", QueueSnapshot.selfStatusDetail(state) ?: JSONObject.NULL)
        put("highlight", QueueSnapshot.selfStatusHighlight(state))
        put("tone", QueueSnapshot.selfTone(state))
    }

    private fun registrationJson(r: QueueRegistration) = json(
        "displayId" to r.displayId,
        "registrationId" to r.registrationId,
        "preference" to r.preference,
        "deferredOnce" to r.deferredOnce,
        "skipsOneTurn" to r.skipsOneTurn,
        "temporarilyAway" to r.temporarilyAway,
        "temporaryAwaySkippedTurns" to r.temporaryAwaySkippedTurns,
        "fixedPair" to r.fixedPair,
        "fixedPairId" to r.fixedPairId,
        "noShowCount" to r.noShowCount,
        "lastNoShowActionWasDefer" to r.lastNoShowActionWasDefer,
        "onlineRegistrationPendingCheckIn" to r.onlineRegistrationPendingCheckIn,
        "onlineRegistrationCheckedIn" to r.onlineRegistrationCheckedIn,
        "alsoQueuesAtPairedMachine" to r.alsoQueuesAtPairedMachine,
        "skipsPairedMachineThisRound" to r.skipsPairedMachineThisRound,
        "pairedArrangementAnnounced" to r.pairedArrangementAnnounced,
        "pairedArrangementNotBefore" to r.pairedArrangementNotBefore,
        "registrationType" to r.registrationType,
        "qqNumber" to r.qqNumber,
        "createdAt" to r.createdAt,
        "onlineCheckInStartedAt" to r.onlineCheckInStartedAt,
        "lastPlayedAt" to r.lastPlayedAt,
        "waitMinutesIfOnlineMissing" to r.waitMinutesIfOnlineMissing,
        "ownEstimatedWaitMinutes" to r.ownEstimatedWaitMinutes,
        "ownEstimatedWaitUncertain" to r.ownEstimatedWaitUncertain,
        "ownEstimatedWaitUpperMinutes" to r.ownEstimatedWaitUpperMinutes,
        "estimatedWaitHereMinutes" to r.estimatedWaitHereMinutes,
        "estimatedWaitHereUncertain" to r.estimatedWaitHereUncertain,
        "allowsPassing" to r.allowsPassing,
        "passingOver" to JSONArray(r.passingOver),
        "homeMachineId" to r.homeMachineId
    )

    private fun positionJson(p: QueuePosition) = json(
        "registrations" to JSONArray(p.registrations.map(::registrationJson)),
        "pairedPreviews" to p.pairedPreviews?.let { JSONArray(it.map(::registrationJson)) },
        "fixedPair" to p.fixedPair,
        "estimatedWaitMinutes" to p.estimatedWaitMinutes,
        "estimatedWaitUncertain" to p.estimatedWaitUncertain,
        "estimatedWaitUpperMinutes" to p.estimatedWaitUpperMinutes,
        "capacity" to p.capacity,
        "positionId" to p.positionId,
        "commonPlayPreview" to p.commonPlayPreview?.let(::previewJson),
        "index" to p.index
    )

    private fun previewJson(preview: CommonPlayPreview) =
        json("registrationId" to preview.registrationId, "displayId" to preview.displayId)

    private fun configurationJson(c: MachineConfiguration) = json(
        "remark" to c.remark,
        "gameType" to c.gameType,
        "customGameType" to c.customGameType,
        "server" to c.server,
        "customServer" to c.customServer,
        "gameVersion" to c.gameVersion,
        "gameVersionVisible" to c.gameVersionVisible,
        "capacity" to c.capacity,
        "soloRoundMinutes" to c.soloRoundMinutes,
        "sharedRoundMinutes" to c.sharedRoundMinutes
    )

    private fun machineJson(m: QueueMachine) = json(
        "id" to m.id,
        "name" to m.name,
        "stableId" to m.stableId,
        "groupId" to m.groupId,
        "remark" to m.remark,
        "configuration" to configurationJson(m.configuration),
        "capacity" to m.capacity,
        "synced" to m.synced,
        "operational" to m.operational,
        "stopReason" to m.stopReason,
        "stopReasonDetail" to m.stopReasonDetail,
        "playingStartedAt" to m.playingStartedAt,
        "playing" to JSONArray(m.playing.map(::registrationJson)),
        "waitingPositions" to JSONArray(m.waitingPositions.map(::positionJson)),
        "registrationCount" to m.registrationCount,
        "pairedMachineId" to m.pairedMachineId,
        "newRegistrationWaitMinutes" to m.newRegistrationWaitMinutes,
        "ownWaitingPositions" to m.ownWaitingPositions?.let { JSONArray(it.map(::positionJson)) }
    )

    private fun layoutJson(layout: MachineLayout) = json(
        "definitions" to JSONArray(layout.definitions.map {
            json("id" to it.id, "name" to it.name, "stableId" to it.stableId, "groupId" to it.groupId)
        }),
        "groups" to JSONArray(layout.groups.map { json("id" to it.id, "name" to it.name) }),
        "defaultGroupId" to layout.defaultGroupId
    )

    private fun businessHoursJson(hours: BusinessHours) = json(
        "enabled" to hours.enabled,
        "outside" to hours.outside,
        "closingSoon" to hours.closingSoon,
        "closingGrace" to hours.closingGrace,
        "closesAt" to hours.closesAt,
        "registrationClosesAt" to hours.registrationClosesAt
    )

    private fun fieldsJson(fields: SnapshotFields) = json(
        "queueId" to fields.queueId,
        "machineConfigurationRevision" to fields.machineConfigurationRevision,
        "registrationOpen" to fields.registrationOpen,
        "onlineCheckIn" to json("minutes" to fields.onlineCheckIn.minutes, "skippedTurns" to fields.onlineCheckIn.skippedTurns, "scan" to fields.onlineCheckIn.scan),
        "businessHours" to businessHoursJson(fields.businessHours),
        "terminalReportsOffline" to fields.terminalReportsOffline,
        "venue" to fields.venue?.let { json("name" to it.name, "code" to it.code) },
        "onlineRegistration" to fields.capabilities.onlineRegistration,
        "queueOperations" to fields.capabilities.queueOperations?.let(::JSONArray),
        "testData" to fields.testData,
        "capturedAt" to fields.capturedAt
    )

    private fun logEventJson(event: LogEvent) = json(
        "cursor" to event.cursor,
        "eventId" to event.eventId,
        "occurredAt" to event.occurredAt,
        "machineId" to event.machineId,
        "machineStableId" to event.machineStableId,
        "machineName" to event.machineName,
        "type" to event.type,
        "title" to event.title,
        "detail" to event.detail,
        "operationSource" to event.operationSource,
        "registrationIds" to JSONArray(event.registrationIds)
    )

    private fun waitJson(wait: WaitEstimate) =
        json("minutes" to wait.minutes, "uncertain" to wait.uncertain, "upper" to wait.upper)

    private fun locationJson(location: RegistrationLocation) = json(
        "id" to location.registration.registrationId,
        "machine" to location.machine.id,
        "kind" to location.kind.name,
        "label" to location.label,
        "estimate" to location.estimate,
        "estimateUncertain" to location.estimateUncertain,
        "estimateUpper" to location.estimateUpper,
        "together" to JSONArray(location.registrations.map { it.registrationId ?: JSONObject.NULL }),
        "preview" to location.commonPlayPreview?.let(::previewJson),
        "partnerText" to QueueSnapshot.registrationPartnerText(
            location.registration, location.registrations, location.commonPlayPreview,
            location.kind == RegistrationPlace.PLAYING
        ),
        "selfPartnerText" to QueueSnapshot.selfPartnerText(location)
    )

    private fun pageRegistrationJson(registration: PageRegistration) = json(
        "registrationId" to registration.registrationId,
        "displayId" to registration.displayId,
        "machineId" to registration.machineId,
        "waiting" to registration.waiting,
        "positionLabel" to registration.positionLabel,
        "preference" to registration.preference?.name,
        "fixedPair" to registration.fixedPair,
        "pendingCheckIn" to registration.pendingCheckIn,
        "deferredOnce" to registration.deferredOnce,
        "skipsOneTurn" to registration.skipsOneTurn,
        "temporarilyAway" to registration.temporarilyAway
    )

    private fun placeJson(place: PagePlace) = json(
        "machineId" to place.machineId,
        "playing" to place.playing,
        "label" to place.label,
        "estimate" to place.estimate,
        "estimateUncertain" to place.estimateUncertain,
        "estimateUpper" to place.estimateUpper,
        "previewPosition" to place.previewPosition,
        "fixedPartnerName" to place.fixedPartnerName,
        "checkInRestarted" to place.checkInRestarted
    )

    private fun json(vararg fields: Pair<String, Any?>): JSONObject = JSONObject().apply {
        fields.forEach { (key, value) -> put(key, value ?: JSONObject.NULL) }
    }

    // ----------------------------------------------------------------------------------------
    // Comparing

    /** Equal JSON gives equal text: keys sorted, numbers plain, and null or false fields left out. */
    private fun canonical(value: Any?): String = when (value) {
        null, JSONObject.NULL -> "null"
        is JSONObject -> value.keys().asSequence().sorted()
            .filter { key -> value.opt(key).let { it != null && it != JSONObject.NULL && it != false } }
            .joinToString(",", "{", "}") { "${JSONObject.quote(it)}:${canonical(value.get(it))}" }
        is JSONArray -> (0 until value.length()).joinToString(",", "[", "]") { canonical(value.opt(it)) }
        is Number -> BigDecimal(value.toString()).stripTrailingZeros().toPlainString()
        is String -> JSONObject.quote(value)
        is Boolean -> value.toString()
        else -> throw IllegalArgumentException("not a JSON value: ${value::class}")
    }

    /** Where [actual] differs from [expected], as deep as the two still have the same shape. */
    private fun diff(path: String, expected: Any?, actual: Any?, out: MutableList<String>) {
        if (canonical(expected) == canonical(actual)) return
        if (expected is JSONObject && actual is JSONObject) {
            val keys = (expected.keys().asSequence() + actual.keys().asSequence()).toSortedSet()
            for (key in keys) {
                val a = expected.opt(key)
                val b = actual.opt(key)
                val falsy = { value: Any? -> value == null || value == JSONObject.NULL || value == false }
                if (falsy(a) && falsy(b)) continue
                diff("$path.$key", a, b, out)
            }
            return
        }
        if (expected is JSONArray && actual is JSONArray && expected.length() == actual.length()) {
            for (index in 0 until expected.length()) diff("$path[$index]", expected.opt(index), actual.opt(index), out)
            return
        }
        out += "$path\n  网页端: ${canonical(expected).take(400)}\n  移动端: ${canonical(actual).take(400)}"
    }

    private fun report(what: String, mismatches: List<String>) {
        if (mismatches.isNotEmpty()) {
            fail("$what：${mismatches.size} 处与网页端不同，前几处：\n" + mismatches.take(12).joinToString("\n"))
        }
    }
}
