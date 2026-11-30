package com.abcccc.maimaiqueue.player

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.io.File
import java.math.BigDecimal
import java.security.MessageDigest
import java.time.ZoneId

/**
 * Holds this module to the website: the same inputs give the same words and the same decisions.
 * The expected answers were written by the website's own code
 * (public-site/scripts/export-player-client-fixtures.mjs). When one of the website's modules
 * changes, the first test fails until the Kotlin port is changed with it and the script has
 * been run again.
 */
class WebParityTest {
    private val fixtures = JSONObject(
        checkNotNull(javaClass.getResource("/web-parity-fixtures.json")) { "fixtures missing" }.readText()
    )
    private val zone = ZoneId.of(fixtures.getString("time_zone"))
    private val registrations = fixtures.getJSONObject("registrations")
    private val machines = fixtures.getJSONObject("machines")
    private val pages = fixtures.getJSONObject("pages")
    private val operationSets = fixtures.getJSONObject("operation_sets")

    // ----------------------------------------------------------------------------------------
    // The fixtures belong to the website's current code.

    @Test
    fun fixturesWereWrittenFromTheWebsitesCurrentModules() {
        val directory = File("../../public-site/src/queue")
        // A checkout without the website cannot tell; the other tests still run.
        if (!directory.isDirectory) return
        val sources = fixtures.getJSONObject("sources")
        val stale = sources.keys().asSequence().filter { name ->
            val digest = MessageDigest.getInstance("SHA-256").digest(File(directory, name).readBytes())
            digest.joinToString("") { "%02x".format(it) } != sources.getString(name)
        }.toList()
        assertTrue(
            "网页端的 $stale 已经修改。请同步修改 player-client 中对应的 Kotlin 代码，" +
                "再运行 node public-site/scripts/export-player-client-fixtures.mjs。",
            stale.isEmpty()
        )
    }

    // ----------------------------------------------------------------------------------------
    // Every recorded answer.

    @Test
    fun everyAnswerIsTheWebsites() {
        val cases = fixtures.getJSONArray("cases")
        val mismatches = mutableListOf<String>()
        for (index in 0 until cases.length()) {
            val case = cases.getJSONObject(index)
            val fn = case.getString("fn")
            val args = case.getJSONObject("args")
            val expected = canonical(case.opt("result"))
            val actual = try {
                canonical(answer(fn, args))
            } catch (error: Exception) {
                "threw $error"
            }
            if (expected != actual) mismatches += "$fn $args\n  网页端: $expected\n  移动端: $actual"
        }
        if (mismatches.isNotEmpty()) {
            fail("${mismatches.size} / ${cases.length()} 条与网页端不同，前几条：\n" + mismatches.take(8).joinToString("\n"))
        }
    }

    private fun answer(fn: String, a: JSONObject): Any? = when (fn) {
        "wait.formatWaitAmount" -> WaitEstimateCopy.formatWaitAmount(a.getInt("minutes"), a.getBoolean("earliest"))
        "wait.onlineMissingWaitNote" -> WaitEstimateCopy.onlineMissingWaitNote(a.getString("subject"), a.int("minutes"))
        "wait.noArrangementWaitNote" -> WaitEstimateCopy.noArrangementWaitNote(a.getString("subject"), a.int("minutes"))
        "wait.newRegistrationWaitText" -> WaitEstimateCopy.newRegistrationWaitText(a.int("minutes"))
        "wait.newRegistrationWaitTextWithPaired" ->
            WaitEstimateCopy.newRegistrationWaitTextWithPaired(a.int("minutes"), a.int("paired"))
        "wait.machineQueueSummary" -> WaitEstimateCopy.machineQueueSummary(
            a.getInt("registrationCount"), a.int("waitingPositionCount"), a.getString("emptyText")
        )
        "wait.waitExtendsPastClosing" ->
            WaitEstimateCopy.waitExtendsPastClosing(a.int("minutes"), a.long("closesAt"), a.getLong("now"))
        "wait.closingWarningText" -> WaitEstimateCopy.closingWarningText(
            a.getString("machineName"), a.int("minutes"), a.string("closingTime"), a.getJSONArray("alternatives").strings()
        )

        "paired.tickBoxLabel" -> PairedQueueCopy.tickBoxLabel(a.getString("name"))
        "paired.detailsCountdown" -> PairedQueueCopy.detailsCountdown(a.getInt("seconds"))
        "paired.detailsBlocks" -> JSONArray(
            PairedQueueCopy.detailsBlocks(a.getString("name")).map { block ->
                if (block.items.isEmpty()) block.text else json("lead" to block.text, "items" to JSONArray(block.items))
            }
        )
        "paired.clockTime" -> PairedQueueCopy.clockTime(a.getLong("millis"), zone)
        "paired.previewStartLabel" -> PairedQueueCopy.previewStartLabel(a.long("start"), zone)
        "paired.announcementSentence" -> PairedQueueCopy.announcementSentence(
            a.getString("name"), a.long("notBefore"), a.getLong("now"), a.string("previewPosition"), zone
        )
        "paired.statusParts" -> parts(
            PairedQueueCopy.statusParts(
                pairedMachineName = a.getString("name"),
                skipsThisRound = a.getBoolean("skipsThisRound"),
                announced = a.getBoolean("announced"),
                notBeforeMillis = a.long("notBefore"),
                nowMillis = a.getLong("now"),
                previewPosition = a.string("previewPosition"),
                zone = zone
            )
        )
        "paired.previewMoveSentence" -> PairedQueueCopy.previewMoveSentence(
            a.getString("previewPosition"), a.long("notBefore"), a.getLong("now"), a.getBoolean("paused"), zone
        )
        "paired.entryNotice" -> PairedQueueCopy.entryNotice(a.getString("target"))
        "paired.transferNotice" -> PairedQueueCopy.transferNotice(
            a.getString("displayId"), a.getString("source"), a.getString("paired"),
            a.getBoolean("destinationIsPaired"), a.getString("destination")
        )
        "paired.previewIntro" -> PairedQueueCopy.previewIntro(a.getString("home"), a.getString("preview"))
        "paired.previewPartnerLine" -> PairedQueueCopy.previewPartnerLine(a.getString("displayId"))
        "paired.previewProgress" ->
            PairedQueueCopy.previewProgress(a.getLong("start"), a.getLong("notBefore"), a.getLong("now"))
        "paired.previewFootnote" -> PairedQueueCopy.previewFootnote(a.getString("name"))
        "paired.previewWaits" -> {
            fun shown(key: String) = a.obj(key)?.let { ShownWait(it.int("minutes"), it.flag("uncertain")) }
            val (home, destination) = PairedQueueCopy.previewWaits(shown("home"), shown("destination"))
            json("home" to home, "destination" to destination)
        }
        "paired.uncertainEstimateText" -> PairedQueueCopy.uncertainEstimateText(a.getInt("minutes"))

        "solo.detailsBlocks" -> JSONArray(SoloPassCopy.detailsBlocks(a.getBoolean("fixedPair")))
        "solo.tileText" -> SoloPassCopy.tileText(a.string("name"), a.getInt("count"))
        "solo.terminalSupportsQueueOperation" ->
            SoloPassCopy.terminalSupportsQueueOperation(a.array("ops")?.strings(), a.getString("operation"))
        "solo.statesByRegistrationId" -> {
            val states = SoloPassCopy.statesByRegistrationId(a.getJSONArray("machines").objects().map(::passingMachine))
            json(
                "order" to JSONArray(states.keys),
                "states" to JSONObject().apply { states.forEach { (id, state) -> put(id, passingStateJson(state)) } }
            )
        }
        "solo.statusParts" -> SoloPassCopy.statusParts(
            a.obj("state")?.let(::passingState), a.getBoolean("tellsHowToCancel"), a.getBoolean("fixedPair")
        )?.let(::parts)

        "actions.skipOneTurnLimitNotice" -> a.string("subject")
            ?.let { QueueActions.skipOneTurnLimitNotice(a.getInt("turns"), it) }
            ?: QueueActions.skipOneTurnLimitNotice(a.getInt("turns"))
        "actions.temporaryLeaveRetainedTurnsNotice" -> a.string("subject")
            ?.let { QueueActions.temporaryLeaveRetainedTurnsNotice(a.getInt("turns"), it) }
            ?: QueueActions.temporaryLeaveRetainedTurnsNotice(a.getInt("turns"))
        "actions.onlineCheckInLimitText" ->
            OnlineCheckInCopy.limitText(
                a.getBoolean("restarted"), a.getBoolean("tellsHowToCheckIn"),
                OnlineCheckInRule.fromJson(a.obj("rule")), a.getInt("skippedTurns"), a.getBoolean("signedIn")
            )
        "actions.onlineCheckInTexts" -> OnlineCheckInRule.fromJson(a.obj("rule")).let { rule ->
            JSONArray(
                listOf(
                    OnlineCheckInCopy.noticeTitle(rule), OnlineCheckInCopy.expiryText(rule), OnlineCheckInCopy.existingText(rule),
                    OnlineCheckInCopy.how(rule), OnlineCheckInCopy.how(rule, signedIn = false), OnlineCheckInCopy.forOther(rule),
                    OnlineCheckInCopy.stateText(0), OnlineCheckInCopy.stateText(1)
                )
            )
        }
        "actions.modeOfOperation" -> QueueActionMode.of(QueueOperation.valueOf(a.getString("operation"))).wire
        "actions.unavailableReason" -> QueueActions.unavailableReason(
            a.getBoolean("terminalOnline"), a.getBoolean("remoteActions"), registration(a), mode(a), operations(a)
        )
        "actions.postponeChooserHeading" ->
            QueueActions.postponeChooserHeading(registration(a)).let { json("title" to it.title, "intro" to it.intro) }
        "actions.postponeChoiceCards" -> JSONArray(
            QueueActions.postponeChoiceCards(a.obj("rules")?.let(QueueRules::fromJson)) { cardMode ->
                QueueActions.unavailableReason(
                    a.getBoolean("terminalOnline"), a.getBoolean("remoteActions"), registration(a), cardMode, operations(a)
                )
            }.map { card ->
                json(
                    "mode" to card.mode.wire,
                    "title" to card.title,
                    "summary" to card.summary,
                    "facts" to JSONArray(card.facts.map { JSONArray(listOf(it.first, it.second)) }),
                    "reason" to card.reason
                )
            }
        )
        "actions.postponeConfirmation" -> QueueActions.postponeConfirmation(registration(a), mode(a))?.let {
            JSONObject().apply {
                put("title", it.title)
                put("detail", it.detail)
                // The website's 暂缓一次 confirmation has no such field at all.
                if (it.operation != QueueOperation.DEFER_ONE_ROUND) put("limitNotice", it.limitNotice)
                put("note", it.note)
                put("confirm", it.confirm)
                put("operation", it.operation.name)
            }
        }
        "actions.preferenceChooserText" -> QueueActions.preferenceChooserText(registration(a)).let {
            json(
                "title" to it.title, "intro" to it.intro,
                "fixedPairNote" to it.fixedPairNote, "singleMachineNote" to it.singleMachineNote
            )
        }
        "actions.initialPreferenceChoice" -> QueueActions.initialPreferenceChoice(registration(a))?.name ?: ""
        "actions.initialPassingChoices" -> QueueActions.initialPassingChoices(registration(a)).let {
            json("passing" to it.passing, "pairPassing" to it.pairPassing)
        }
        "actions.leaveConfirmation" -> QueueActions.leaveConfirmation(registration(a))?.let {
            json(
                "title" to it.title, "detail" to it.detail, "note" to it.note, "confirm" to it.confirm,
                "operation" to it.operation.name, "danger" to it.danger
            )
        }
        "actions.preferenceChangeReleasesFixedPair" ->
            QueueActions.preferenceChangeReleasesFixedPair(registration(a), preference(a))
        "actions.releaseFixedPairConfirmation" ->
            QueueActions.releaseFixedPairConfirmation(registration(a), preference(a), a.string("partnerName"))?.let {
                json("title" to it.title, "detail" to it.detail, "confirm" to it.confirm)
            }
        "actions.fixedPairPassingChanged" ->
            QueueActions.fixedPairPassingChanged(registration(a), preference(a), a.value("pairPassing") as Boolean?)
        "actions.friendPairOffered" -> QueueActions.friendPairOffered(registration(a), operations(a))
        "actions.registrationRenameOffered" -> QueueActions.registrationRenameOffered(registration(a), operations(a))
        "actions.friendPairCandidateRows" -> JSONArray(
            QueueActions.friendPairCandidateRows(registration(a), page(a)).map {
                json("id" to it.id, "name" to it.name, "reason" to it.reason, "description" to it.description)
            }
        )
        "actions.friendPairEntry" -> QueueActions.friendPairEntry(registration(a), page(a)).let {
            json("title" to it.title, "description" to it.description, "reason" to it.reason)
        }
        "actions.transferTargetUnavailableReason" ->
            QueueActions.transferTargetUnavailableReason(registration(a), a.string("machine")?.let(::machine))
        "actions.transferConfirmation" -> QueueActions.transferConfirmation(
            registration(a), a.string("machine")?.let(::machine), a.getString("pairedNotice")
        )?.let {
            json("title" to it.title, "details" to JSONArray(it.details), "warning" to it.warning, "confirm" to it.confirm)
        }
        "actions.transferEntryLabel" -> QueueActions.transferEntryLabel(machineList(a))
        "actions.transferEntryUnavailableReason" ->
            QueueActions.transferEntryUnavailableReason(registration(a), machineList(a))
        "actions.transferChooserRows" -> {
            val counts = a.getJSONObject("counts").let { source -> source.keys().asSequence().associateWith { source.getInt(it) } }
            JSONArray(
                QueueActions.transferChooserRows(registration(a), machineList(a), counts).map {
                    json(
                        "id" to it.id, "name" to it.name, "reason" to it.reason,
                        "description" to it.description, "wait" to it.wait
                    )
                }
            )
        }
        "actions.fixedPairStateText" -> QueueActions.fixedPairStateText(a.string("partnerName"))
        "actions.preferenceChangeCommands" -> JSONArray(
            QueueActions.preferenceChangeCommands(
                registration(a), preference(a),
                pairedTick = a.value("pairedTick") as Boolean?,
                passing = a.value("passing") as Boolean?,
                pairPassing = a.value("pairPassing") as Boolean?
            ).map(::commandJson)
        )
        "actions.limitRegistrationName" -> QueueActions.limitRegistrationName(a.string("value"))
        "actions.registrationNameTaken" ->
            QueueActions.registrationNameTaken(a.string("name"), registration(a), page(a))
        "actions.rememberPreferenceOffered" -> QueueActions.rememberPreferenceOffered(a.getBoolean("asks"), operations(a))
        else -> throw IllegalArgumentException("no Kotlin answer for $fn")
    }

    // ----------------------------------------------------------------------------------------
    // Constants.

    @Test
    fun constantsAreTheWebsites() {
        val renameText = json(
            "title" to QueueActions.RENAME_TITLE, "intro" to QueueActions.RENAME_INTRO,
            "label" to QueueActions.RENAME_LABEL, "placeholder" to QueueActions.RENAME_PLACEHOLDER,
            "hint" to QueueActions.RENAME_HINT, "takenHint" to QueueActions.RENAME_TAKEN_HINT,
            "missing" to QueueActions.RENAME_MISSING, "taken" to QueueActions.RENAME_TAKEN,
            "save" to QueueActions.RENAME_SAVE
        )
        val friendPairText = json(
            "selectTitle" to QueueActions.FRIEND_PAIR_SELECT_TITLE, "selectIntro" to QueueActions.FRIEND_PAIR_SELECT_INTRO,
            "confirmTitle" to QueueActions.FRIEND_PAIR_ENTRY_TITLE, "rule" to QueueActions.FRIEND_PAIR_RULE,
            "note" to QueueActions.FRIEND_PAIR_NOTE, "consent" to QueueActions.FRIEND_PAIR_CONSENT,
            "consentMissing" to QueueActions.FRIEND_PAIR_CONSENT_MISSING, "confirm" to QueueActions.FRIEND_PAIR_CONFIRM,
            "changed" to QueueActions.FRIEND_PAIR_CHANGED
        )
        val ours: Map<String, Any?> = mapOf(
            "wait.LONG_WAIT_MINUTES" to WaitEstimateCopy.LONG_WAIT_MINUTES,
            "wait.LONG_WAIT_TEXT" to WaitEstimateCopy.LONG_WAIT_TEXT,
            "wait.NEW_REGISTRATION_WAIT_LABEL" to WaitEstimateCopy.NEW_REGISTRATION_WAIT_LABEL,
            "wait.NEW_REGISTRATION_WAIT_NOTE" to WaitEstimateCopy.NEW_REGISTRATION_WAIT_NOTE,
            "wait.CLOSING_WARNING_TITLE" to WaitEstimateCopy.CLOSING_WARNING_TITLE,
            "wait.CLOSING_WARNING_CONFIRM" to WaitEstimateCopy.CLOSING_WARNING_CONFIRM,
            "paired.TICK_BOX_NOTE" to PairedQueueCopy.TICK_BOX_NOTE,
            "paired.LATER_NOTE" to PairedQueueCopy.LATER_NOTE,
            "paired.FIXED_PAIR_REASON" to PairedQueueCopy.FIXED_PAIR_REASON,
            "paired.DETAILS_BUTTON_LABEL" to PairedQueueCopy.DETAILS_BUTTON_LABEL,
            "paired.DETAILS_TITLE" to PairedQueueCopy.DETAILS_TITLE,
            "paired.DETAILS_CLOSE" to PairedQueueCopy.DETAILS_CLOSE,
            "paired.CANCEL_SENTENCE" to PairedQueueCopy.CANCEL_SENTENCE,
            "paired.LEAD_MINUTES" to PairedQueueCopy.LEAD_MINUTES,
            "paired.PAUSED_REASON" to PairedQueueCopy.PAUSED_REASON,
            "paired.PREVIEW_PAUSED_TILE_STATE" to PairedQueueCopy.PREVIEW_PAUSED_TILE_STATE,
            "paired.PREVIEW_HOME_LABEL" to PairedQueueCopy.PREVIEW_HOME_LABEL,
            "paired.PREVIEW_DESTINATION_LABEL" to PairedQueueCopy.PREVIEW_DESTINATION_LABEL,
            "paired.PREVIEW_MOVE_SECTION" to PairedQueueCopy.PREVIEW_MOVE_SECTION,
            "paired.PREVIEW_OPEN_REGISTRATION" to PairedQueueCopy.PREVIEW_OPEN_REGISTRATION,
            "paired.PILL" to PairedQueueCopy.PILL,
            "paired.UNCERTAIN_ESTIMATE_NOTE" to PairedQueueCopy.UNCERTAIN_ESTIMATE_NOTE,
            "solo.SOLO_TICK_BOX_LABEL" to SoloPassCopy.SOLO_TICK_BOX_LABEL,
            "solo.SOLO_TICK_BOX_NOTE" to SoloPassCopy.SOLO_TICK_BOX_NOTE,
            "solo.FIXED_PAIR_TICK_BOX_LABEL" to SoloPassCopy.FIXED_PAIR_TICK_BOX_LABEL,
            "solo.FIXED_PAIR_TICK_BOX_NOTE" to SoloPassCopy.FIXED_PAIR_TICK_BOX_NOTE,
            "solo.DETAILS_TITLE" to SoloPassCopy.DETAILS_TITLE,
            "actions.STOPPED_MACHINE_ACTION_NOTICE" to QueueActions.STOPPED_MACHINE_ACTION_NOTICE,
            "actions.SKIP_ONE_TURN_EXPLANATION" to QueueActions.SKIP_ONE_TURN_EXPLANATION,
            "actions.TRANSFER_CHOOSER_TITLE" to QueueActions.TRANSFER_CHOOSER_TITLE,
            "actions.TRANSFER_WAIT_LABEL" to QueueActions.TRANSFER_WAIT_LABEL,
            "actions.TRANSFER_FIXED_PAIR_NOTE" to QueueActions.TRANSFER_FIXED_PAIR_NOTE,
            "actions.PREFERENCE_RECOMMENDED_BADGE" to QueueActions.PREFERENCE_RECOMMENDED_BADGE,
            "actions.PREFERENCE_OPTIONS" to JSONArray(
                PlayPreference.entries.map {
                    json("value" to it.name, "title" to it.label, "description" to QueueActions.preferenceDescription(it))
                }
            ),
            "actions.POSTPONEMENT_CANCEL_OPERATIONS" to JSONObject().apply {
                QueueActions.POSTPONEMENT_CANCEL_OPERATIONS.forEach { (mode, operation) -> put(mode.wire, operation.name) }
            },
            "actions.FRIEND_PAIR_SECTION_LABEL" to QueueActions.FRIEND_PAIR_SECTION_LABEL,
            "actions.FRIEND_PAIR_ENTRY_TITLE" to QueueActions.FRIEND_PAIR_ENTRY_TITLE,
            "actions.FRIEND_PAIR_TEXT" to friendPairText,
            "actions.RENAME_ENTRY_LABEL" to QueueActions.RENAME_ENTRY_LABEL,
            "actions.RENAME_MAX_LENGTH" to QueueActions.RENAME_MAX_LENGTH,
            "actions.RENAME_TEXT" to renameText,
            "actions.REMEMBER_PREFERENCE_LABEL" to QueueActions.REMEMBER_PREFERENCE_LABEL,
            "actions.ONLINE_REGISTRATION_CHECKED_IN_FACT" to QueueActions.ONLINE_REGISTRATION_CHECKED_IN_FACT,
            "chain.QUEUE_COMMAND_SUBMITTED_NOTICE" to QueueCommandRunner.QUEUE_COMMAND_SUBMITTED_NOTICE,
            "delivery.CONFIRMING_OPERATION_NOTICE" to CommandDelivery.CONFIRMING_OPERATION_NOTICE,
            "delivery.CONFIRMING_RESULT_TITLE" to CommandDelivery.CONFIRMING_RESULT_TITLE,
            "delivery.UNKNOWN_OPERATION_TITLE" to CommandDelivery.UNKNOWN_OPERATION_TITLE,
            "delivery.UNKNOWN_OPERATION_CHECK" to QueueCommandRunner.UNKNOWN_OPERATION_CHECK,
            "delivery.UNKNOWN_OPERATION_DETAIL" to QueueCommandRunner.UNKNOWN_OPERATION_DETAIL,
            "delivery.RETRY_DELAYS_MS" to JSONArray(CommandDelivery.RETRY_DELAYS_MS),
            "delivery.retryDelay" to JSONArray(listOf(0, 1, 2, 3, 6, 7, 20).map(CommandDelivery::retryDelay))
        )
        val theirs = fixtures.getJSONObject("constants")
        assertEquals("the same constants are compared on both sides", theirs.keys().asSequence().toSet(), ours.keys)
        val different = ours.keys.filter { canonical(ours[it]) != canonical(theirs.opt(it)) }
        assertTrue(
            "与网页端不同的常量：" + different.joinToString { "$it\n  网页端: ${canonical(theirs.opt(it))}\n  移动端: ${canonical(ours[it])}" },
            different.isEmpty()
        )
    }

    // ----------------------------------------------------------------------------------------
    // Whole runs of commands against the same scripted server.

    @Test
    fun commandRunsEndAsOnTheWebsite() {
        val scenarios = fixtures.getJSONArray("chain")
        val queueContext = fixtures.getJSONObject("queue_context")
        fun accountQueue(keys: List<String>, fields: JSONObject? = null): JSONObject {
            val queue = JSONObject(queueContext.toString())
            fields?.keys()?.forEach { queue.put(it, fields.get(it)) }
            return JSONObject().put("ok", true).put("queue", queue)
                .put("registrations", JSONArray(keys.map { registrations.getJSONObject(it) }))
        }
        val mismatches = mutableListOf<String>()
        for (index in 0 until scenarios.length()) {
            val scenario = scenarios.getJSONObject(index)
            val steps = ArrayDeque(
                scenario.getJSONArray("script").objects().flatMap { step -> List(step.int("times") ?: 1) { step } }
            )
            val requests = JSONArray()
            val http = PlayerHttp { request ->
                val path = request.url.removePrefix("https://venue.example/api")
                val kind = when {
                    request.method == "POST" && path == "/player-account/queue-commands" -> "submit"
                    path == "/player-account/queue" -> "queue"
                    else -> "command"
                }
                val step = steps.removeFirstOrNull()
                check(step != null && step.getString("kind") == kind) { "unexpected $kind request" }
                when (kind) {
                    "submit" -> {
                        val body = JSONObject(String(request.body!!, Charsets.UTF_8))
                        assertEquals("request-${requests.length()}", "Bearer app-token", request.headers["Authorization"])
                        body.remove("request_id")
                        requests.put(json("kind" to kind, "body" to body))
                    }
                    "command" -> {
                        val id = path.removePrefix("/queue-online/commands/")
                        requests.put(json("kind" to kind, "id" to if (Regex("c\\d+").matches(id)) id else "<request_id>"))
                    }
                    else -> requests.put(json("kind" to kind))
                }
                if (step.flag("lost")) throw ConnectionLostException()
                val body = step.array("queue_of")?.let { accountQueue(it.strings(), step.obj("queue_fields")) }
                    ?: step.opt("body")
                PlayerHttpResponse(step.getInt("status"), body.toString())
            }
            val runner = QueueCommandRunner(
                transport = PlayerApi("https://venue.example", http) { "app-token" },
                waiter = object : DeliveryWaiter {
                    override fun sleep(milliseconds: Long) = Unit
                }
            )
            val registrationKey = scenario.getString("reg")
            val outcome = runner.run(
                source = "fixture",
                registration = AccountRegistration.fromJson(registrations.getJSONObject(registrationKey)),
                state = AccountQueue.fromJson(accountQueue(listOf(registrationKey))),
                commands = scenario.getJSONArray("commands").objects().map(::command),
                pairedMachineName = scenario.string("pairedMachineName"),
                queueOperations = operationSets.getJSONArray("full").strings()
            )
            val actualOutcome = outcome?.let {
                json(
                    "source" to it.source, "registrationId" to it.registrationId, "kind" to it.kind.name.lowercase(),
                    "title" to it.title, "notice" to it.notice, "error" to it.error, "loginRequired" to it.loginRequired
                )
            }
            val name = scenario.getString("name")
            if (steps.isNotEmpty()) mismatches += "$name: ${steps.size} scripted answers were not asked for"
            if (canonical(actualOutcome) != canonical(scenario.opt("outcome"))) {
                mismatches += "$name\n  网页端: ${canonical(scenario.opt("outcome"))}\n  移动端: ${canonical(actualOutcome)}"
            }
            if (canonical(requests) != canonical(scenario.opt("requests"))) {
                mismatches += "$name (requests)\n  网页端: ${canonical(scenario.opt("requests"))}\n  移动端: ${canonical(requests)}"
            }
            assertTrue("$name: the runner is free again", !runner.isRunning)
        }
        if (mismatches.isNotEmpty()) fail("与网页端不同的命令提交场景：\n" + mismatches.joinToString("\n"))
    }

    // ----------------------------------------------------------------------------------------
    // Reading the fixtures.

    private fun registration(args: JSONObject): AccountRegistration? =
        args.string("reg")?.let { AccountRegistration.fromJson(registrations.getJSONObject(it)) }

    private fun machine(key: String): RemoteMachine = RemoteMachine.fromJson(machines.getJSONObject(key))

    private fun machineList(args: JSONObject): List<RemoteMachine> = args.getJSONArray("machines").strings().map(::machine)

    private fun operations(args: JSONObject): List<String>? = operationSets.array(args.getString("ops"))?.strings()

    private fun mode(args: JSONObject): QueueActionMode? = QueueActionMode.fromWire(args.string("mode"))

    private fun preference(args: JSONObject): PlayPreference? = PlayPreference.fromWire(args.string("preference"))

    private fun page(args: JSONObject): List<PageRegistration> =
        pages.getJSONArray(args.getString("page")).objects().map { source ->
            PageRegistration(
                registrationId = source.string("registrationId"),
                displayId = source.string("displayId").orEmpty(),
                machineId = source.string("machineId").orEmpty(),
                waiting = source.flag("waiting"),
                positionLabel = source.string("positionLabel"),
                preference = PlayPreference.fromWire(source.string("preference")),
                fixedPair = source.flag("fixedPair"),
                pendingCheckIn = source.flag("pendingCheckIn"),
                deferredOnce = source.flag("deferredOnce"),
                skipsOneTurn = source.flag("skipsOneTurn"),
                temporarilyAway = source.flag("temporarilyAway")
            )
        }

    private fun passingRegistration(source: JSONObject) = PassingRegistration(
        registrationId = source.string("registrationId"),
        displayId = source.string("displayId").orEmpty(),
        allowsPassing = source.flag("allowsPassing"),
        passingOver = source.array("passingOver")?.strings().orEmpty()
    )

    private fun passingPositions(source: JSONArray?): List<List<PassingRegistration>>? =
        source?.objects()?.map { position -> position.getJSONArray("registrations").objects().map(::passingRegistration) }

    private fun passingMachine(source: JSONObject) = PassingMachine(
        playing = source.getJSONArray("playing").objects().map(::passingRegistration),
        waitingPositions = passingPositions(source.array("waitingPositions")).orEmpty(),
        ownWaitingPositions = passingPositions(source.array("ownWaitingPositions"))
    )

    private fun passingState(source: JSONObject) = PassingState(
        kind = PassingState.Kind.valueOf(source.getString("kind").uppercase()),
        passerName = source.string("passerName"),
        frontName = source.string("frontName")
    )

    private fun passingStateJson(state: PassingState): JSONObject = JSONObject().apply {
        put("kind", state.kind.name.lowercase())
        state.passerName?.let { put("passerName", it) }
        state.frontName?.let { put("frontName", it) }
    }

    private fun command(source: JSONObject) = QueueCommand(
        operation = QueueOperation.valueOf(source.getString("operation")),
        extra = source.obj("extra")?.let { extra -> extra.keys().asSequence().associateWith { extra.value(it) } }.orEmpty(),
        fixedPair = source.flag("fixedPair")
    )

    private fun commandJson(command: QueueCommand): JSONObject = JSONObject().apply {
        put("operation", command.operation.name)
        put("extra", JSONObject().apply { command.extra.forEach { (key, value) -> put(key, value ?: JSONObject.NULL) } })
        if (command.fixedPair) put("fixedPair", true)
    }

    private fun parts(parts: StatusParts): JSONObject =
        json("before" to parts.before, "highlighted" to parts.highlighted, "after" to parts.after)

    private fun json(vararg fields: Pair<String, Any?>): JSONObject = JSONObject().apply {
        fields.forEach { (key, value) -> put(key, value ?: JSONObject.NULL) }
    }

    /** A value as text that is the same for equal JSON: keys sorted, numbers without a trailing .0. */
    private fun canonical(value: Any?): String = when (value) {
        null, JSONObject.NULL -> "null"
        is JSONObject -> value.keys().asSequence().sorted()
            .joinToString(",", "{", "}") { "${JSONObject.quote(it)}:${canonical(value.get(it))}" }
        is JSONArray -> (0 until value.length()).joinToString(",", "[", "]") { canonical(value.get(it)) }
        is Number -> BigDecimal(value.toString()).stripTrailingZeros().toPlainString()
        is String -> JSONObject.quote(value)
        is Boolean -> value.toString()
        else -> throw IllegalArgumentException("not a JSON value: ${value::class}")
    }
}
